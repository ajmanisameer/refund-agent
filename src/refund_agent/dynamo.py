"""The shop, kept in DynamoDB.

One table holds everything but the audit trail, which has its own table, so the service can be
allowed to add to it and nothing else. Every key starts with the visit, so one visitor's shop is
out of reach from another's.

    pk                  sk                 what
    <visit>#C#maya      ORDER#A100         an order, and how much of it was refunded
    <visit>#C#maya      PAYOUT#<id>        money that left, "due" until the provider has it
    <visit>#APPROVALS   maya-A101          a refund waiting for a person
    <visit>#PROVIDER    <payout id>        what the pretend payment provider has received
    <visit>             VISIT              when the visit ends
    LIMITS              <day>#<name>       how much of a daily limit is used up

All rows of a visit carry the same `expires`, and DynamoDB deletes them after that.
"""

import time
from copy import copy
from dataclasses import asdict, fields
from datetime import UTC, date, datetime
from uuid import uuid4

import boto3
from boto3.dynamodb.conditions import Key

from .shop import Approval, Entry, Order, Payout, Policy, Shop, Stale, sample_shop
from .visits import VISIT_SECONDS, new_token, visit_id

# The customers of the sample shop.
CUSTOMERS = ("maya", "omar", "zara")


class DynamoStore:
    def __init__(self, table: str, audit_table: str, **options):
        # This client takes plain Python values and, unlike a Table, can be shared by threads.
        self.db = boto3.resource("dynamodb", **options).meta.client
        self.table, self.audit_table = table, audit_table
        self.visit, self.ends, self.policy = "", 0, Policy()

    def at(self, visit: str, ends: int, policy: Policy | None = None) -> "DynamoStore":
        """The same tables, seen from inside one visit."""
        inside = copy(self)
        inside.visit, inside.ends, inside.policy = visit, ends, policy or Policy()
        return inside

    def _pk(self, name: str) -> str:
        if not self.visit:
            raise RuntimeError("Say which visit first, with at().")
        return f"{self.visit}#{name}"

    def _get(self, pk: str, sk: str) -> dict | None:
        found = self.db.get_item(
            TableName=self.table, Key={"pk": pk, "sk": sk}, ConsistentRead=True
        )
        return found.get("Item")

    def _all(self, table: str, condition) -> list[dict]:
        rows, more = [], {}
        while True:
            page = self.db.query(
                TableName=table, KeyConditionExpression=condition, ConsistentRead=True, **more
            )
            rows += page["Items"]
            if "LastEvaluatedKey" not in page:
                return rows
            more = {"ExclusiveStartKey": page["LastEvaluatedKey"]}

    def look(self, customer: str, order_id: str | None = None) -> Shop:
        pk = self._pk(f"C#{customer}")
        if order_id is None:
            rows = self._all(self.table, Key("pk").eq(pk) & Key("sk").begins_with("ORDER#"))
        else:
            row = self._get(pk, f"ORDER#{order_id}")
            rows = [row] if row else []
        shop = Shop({}, policy=self.policy)
        for row in rows:
            delivered = date.fromisoformat(row["delivered"]) if row["delivered"] else None
            order = Order(
                row["id"],
                customer,
                row["item"],
                int(row["paid_cents"]),
                delivered,
                row["final_sale"],
            )
            shop.orders[order.id] = order
            shop.ledger.append(Payout(order.id, int(row["refunded_cents"]), "earlier"))
        return shop

    def payout(self, customer: str, payout_id: str) -> Payout | None:
        row = self._get(self._pk(f"C#{customer}"), f"PAYOUT#{payout_id}")
        return row and Payout(row["order_id"], int(row["cents"]), row["approved_by"], payout_id)

    def save(self, entry, seen_cents=0, pays=None, asks=None, closes=None) -> None:
        pk = self._pk(f"C#{entry.customer}")
        approvals = self._pk("APPROVALS")
        writes = [self._line(entry)]
        if pays:
            # The order must still be as the rules saw it, and can never go above what was paid.
            writes.append(
                {
                    "Update": {
                        "TableName": self.table,
                        "Key": {"pk": pk, "sk": f"ORDER#{pays.order_id}"},
                        "UpdateExpression": "SET refunded_cents = :new",
                        "ConditionExpression": "refunded_cents = :seen AND paid_cents >= :new",
                        "ExpressionAttributeValues": {
                            ":seen": seen_cents,
                            ":new": seen_cents + pays.cents,
                        },
                    }
                }
            )
            payout = asdict(pays) | {"state": "due", "created": int(time.time()), "notes": []}
            payout["customer"] = entry.customer
            writes.append(self._new(pk, f"PAYOUT#{pays.id}", payout))
        if asks and not self._get(approvals, asks.id):  # asking twice doesn't queue it twice
            writes.append(self._new(approvals, asks.id, asdict(asks)))
        if closes:
            writes.append(
                {
                    "Delete": {
                        "TableName": self.table,
                        "Key": {"pk": approvals, "sk": closes.id},
                        "ConditionExpression": "attribute_exists(pk) AND payout_id = :same",
                        "ExpressionAttributeValues": {":same": closes.payout_id},
                    }
                }
            )
        try:
            self.db.transact_write_items(TransactItems=writes)
        except self.db.exceptions.TransactionCanceledException as error:
            codes = {r.get("Code") for r in error.response.get("CancellationReasons", [])}
            if codes <= {"None", "ConditionalCheckFailed", "TransactionConflict"}:
                raise Stale from None
            raise

    def _line(self, entry: Entry) -> dict:
        return {
            "Put": {
                "TableName": self.audit_table,
                "Item": {
                    **asdict(entry),
                    "pk": self._pk(f"C#{entry.customer}"),
                    "at": f"{entry.at}#{uuid4().hex[:8]}",
                    "expires": self.ends,
                },
                "ConditionExpression": "attribute_not_exists(pk)",
            }
        }

    def _new(self, pk: str, sk: str, item: dict) -> dict:
        return {
            "Put": {
                "TableName": self.table,
                "Item": {"pk": pk, "sk": sk, "expires": self.ends, **item},
                "ConditionExpression": "attribute_not_exists(pk)",
            }
        }

    def approval(self, approval_id: str) -> Approval:
        row = self._get(self._pk("APPROVALS"), approval_id)
        if row is None:
            raise KeyError(approval_id)
        return _approval(row)

    def approvals(self) -> list[Approval]:
        waiting = self._all(self.table, Key("pk").eq(self._pk("APPROVALS")))
        return [_approval(row) for row in waiting]

    def trail(self, customer: str) -> list[Entry]:
        rows = self._all(self.audit_table, Key("pk").eq(self._pk(f"C#{customer}")))
        names = [f.name for f in fields(Entry)]
        return [Entry(**{n: row[n] for n in names} | {"cents": int(row["cents"])}) for row in rows]

    def change_policy(self, policy: Policy, entry: Entry) -> None:
        change = {
            "TableName": self.table,
            "Key": {"pk": self.visit, "sk": "VISIT"},
            "UpdateExpression": "SET return_days = :days, person_above_cents = :above",
            "ConditionExpression": "attribute_exists(pk)",
            "ExpressionAttributeValues": {
                ":days": policy.return_days,
                ":above": policy.person_above_cents,
            },
        }
        self.db.transact_write_items(TransactItems=[{"Update": change}, self._line(entry)])
        self.policy = policy

    # The rest is for the payment worker and the hourly check, not for the agent.

    def payments(self, customers: tuple[str, ...] = CUSTOMERS) -> list[dict]:
        rows = []
        for customer in customers:
            start = Key("sk").begins_with("PAYOUT#")
            rows += self._all(self.table, Key("pk").eq(self._pk(f"C#{customer}")) & start)
        provider = self._all(self.table, Key("pk").eq(self._pk("PROVIDER")))
        received = {row["sk"]: int(row["cents"]) for row in provider}
        names = ("id", "customer", "order_id", "state", "notes")
        return [
            {n: row[n] for n in names}
            | {"cents": int(row["cents"]), "provider_cents": received.get(row["id"], 0)}
            for row in sorted(rows, key=lambda row: row["created"])
        ]

    def note(self, customer: str, payout_id: str, what: str) -> None:
        self.db.update_item(
            TableName=self.table,
            Key={"pk": self._pk(f"C#{customer}"), "sk": f"PAYOUT#{payout_id}"},
            UpdateExpression="SET notes = list_append(notes, :what)",
            ConditionExpression="attribute_exists(pk)",
            ExpressionAttributeValues={":what": [what]},
        )

    def provider_pay(self, payout_id: str, cents: int) -> bool:
        new = self._new(self._pk("PROVIDER"), payout_id, {"cents": cents})
        try:
            self.db.put_item(**new["Put"])
        except self.db.exceptions.ConditionalCheckFailedException:
            return False
        return True

    def plan_break(self) -> None:
        self._set_break(True)

    def take_break(self) -> bool:
        try:
            self._set_break(False)
        except self.db.exceptions.ConditionalCheckFailedException:
            return False
        return True

    def _set_break(self, breaks: bool) -> None:
        # Switching it off only works if it was on, so only one payout breaks.
        self.db.update_item(
            TableName=self.table,
            Key={"pk": self.visit, "sk": "VISIT"},
            UpdateExpression="SET breaks = :new",
            ConditionExpression="attribute_exists(pk) AND breaks <> :new",
            ExpressionAttributeValues={":new": breaks},
        )

    def add_order(self, order: Order) -> None:
        item = asdict(order) | {
            "delivered": order.delivered.isoformat() if order.delivered else None,
            "refunded_cents": 0,
        }
        put = self._new(self._pk(f"C#{order.customer}"), f"ORDER#{order.id}", item)["Put"]
        self.db.put_item(**put)

    def mark_sent(self, customer: str, payout_id: str) -> None:
        self.db.update_item(
            TableName=self.table,
            Key={"pk": self._pk(f"C#{customer}"), "sk": f"PAYOUT#{payout_id}"},
            UpdateExpression="SET #state = :sent",
            ConditionExpression="attribute_exists(pk)",
            ExpressionAttributeNames={"#state": "state"},
            ExpressionAttributeValues={":sent": "sent"},
        )

    def problems(self, late_after_seconds: int = 3600) -> list[str]:
        """Add the books up again from scratch. An empty list means every cent is explained."""
        orders, payouts, provider, more = {}, [], {}, {}
        now = time.time()
        while True:
            page = self.db.scan(TableName=self.table, ConsistentRead=True, **more)
            for row in page["Items"]:
                # The rows of a finished visit are deleted one by one, so they needn't add up.
                if row["expires"] <= now:
                    continue
                visit = row["pk"].split("#")[0]
                if row["sk"].startswith("ORDER#"):
                    orders[row["pk"], row["id"]] = row
                elif row["sk"].startswith("PAYOUT#"):
                    payouts.append(row)
                elif row["pk"] == f"{visit}#PROVIDER":
                    provider[visit, row["sk"]] = row
            if "LastEvaluatedKey" not in page:
                break
            more = {"ExclusiveStartKey": page["LastEvaluatedKey"]}

        found, totals = [], {}
        for p in payouts:
            key = p["pk"], p["order_id"]
            totals[key] = totals.get(key, 0) + p["cents"]
            received = provider.pop((p["pk"].split("#")[0], p["id"]), None)
            if p["state"] == "sent" and (received is None or received["cents"] != p["cents"]):
                found.append(f"{p['id']}: marked sent, but the provider has a different record")
            if p["state"] == "due" and p["created"] < now - late_after_seconds:
                found.append(f"{p['id']}: still not sent")
        for key, order in orders.items():
            total = totals.pop(key, 0)
            if total != order["refunded_cents"]:
                found.append(f"{key[1]}: order says {order['refunded_cents']}, payouts say {total}")
            if total > order["paid_cents"]:
                found.append(f"{key[1]}: refunded more than was paid")
        found += [f"{order_id}: paid out on an order that doesn't exist" for _, order_id in totals]
        found += [
            f"{payout_id}: the provider paid something we never decided"
            for _, payout_id in provider
        ]
        return found


def _approval(row: dict) -> Approval:
    return Approval(
        row["id"], row["customer"], row["order_id"], int(row["cents"]), row["payout_id"]
    )


class DynamoVisits:
    def __init__(self, store: DynamoStore):
        self.store = store

    def open(self, today: date) -> str:
        token = new_token()
        shop = self.store.at(visit_id(token), int(time.time()) + VISIT_SECONDS)
        for order in sample_shop(today).orders.values():
            shop.add_order(order)
        # Written last, so a visit never opens on a half-filled shop.
        shop.db.put_item(
            **shop._new(shop.visit, "VISIT", asdict(Policy()) | {"breaks": False})["Put"]
        )
        return token

    def enter(self, token: str) -> DynamoStore | None:
        visit = visit_id(token)
        row = self.store._get(visit, "VISIT")
        if row is None or row["expires"] <= time.time():
            return None
        policy = Policy(int(row["return_days"]), int(row["person_above_cents"]))
        return self.store.at(visit, int(row["expires"]), policy)

    def take(self, name: str, limit: int) -> bool:
        try:
            self.store.db.update_item(
                TableName=self.store.table,
                Key={"pk": "LIMITS", "sk": f"{datetime.now(UTC).date()}#{name}"},
                UpdateExpression="ADD used :one SET expires = :later",
                # Checked and counted in one step, so a crowd can't slip past the limit.
                ConditionExpression="attribute_not_exists(used) OR used < :limit",
                ExpressionAttributeValues={
                    ":one": 1,
                    ":limit": limit,
                    ":later": int(time.time()) + 2 * VISIT_SECONDS,
                },
            )
        except self.store.db.exceptions.ConditionalCheckFailedException:
            return False
        return True


def create_tables(store: DynamoStore) -> None:
    """For tests and local runs. On AWS, template.yaml makes the same tables."""
    keys = {store.table: ("pk", "sk"), store.audit_table: ("pk", "at")}
    for name, (pk, sk) in keys.items():
        store.db.create_table(
            TableName=name,
            BillingMode="PAY_PER_REQUEST",
            AttributeDefinitions=[{"AttributeName": k, "AttributeType": "S"} for k in (pk, sk)],
            KeySchema=[
                {"AttributeName": pk, "KeyType": "HASH"},
                {"AttributeName": sk, "KeyType": "RANGE"},
            ],
        )
