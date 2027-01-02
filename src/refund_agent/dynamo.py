"""The shop, kept in DynamoDB.

One table holds orders, payouts, approvals and message counts. The audit trail has its own table,
so the service can be allowed to add to it and nothing else.

    pk              sk                 what
    C#maya          ORDER#A100         an order, and how much of it was refunded
    C#maya          PAYOUT#<id>        money that left, "due" until the provider has it
    C#maya          COUNT#2026-06-30   messages sent that day
    APPROVALS       maya-A101          a refund waiting for a person
    PROVIDER        <payout id>        what the pretend payment provider has received

Every read of an order needs the customer, so there is no way to ask for somebody else's.
"""

import time
from dataclasses import asdict
from datetime import date
from uuid import uuid4

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from .shop import Approval, Entry, Order, Payout, Shop, Stale

APPROVALS = "APPROVALS"


class DynamoStore:
    def __init__(self, table: str, audit_table: str, **options):
        # This client takes plain Python values and, unlike a Table, can be shared by threads.
        self.db = boto3.resource("dynamodb", **options).meta.client
        self.table, self.audit_table = table, audit_table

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
        pk = f"C#{customer}"
        if order_id is None:
            rows = self._all(self.table, Key("pk").eq(pk) & Key("sk").begins_with("ORDER#"))
        else:
            row = self._get(pk, f"ORDER#{order_id}")
            rows = [row] if row else []
        shop = Shop({})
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
        row = self._get(f"C#{customer}", f"PAYOUT#{payout_id}")
        return row and Payout(row["order_id"], int(row["cents"]), row["approved_by"], payout_id)

    def save(self, entry, seen_cents=0, pays=None, asks=None, closes=None) -> None:
        pk = f"C#{entry.customer}"
        writes = [
            {
                "Put": {
                    "TableName": self.audit_table,
                    "Item": {**asdict(entry), "at": f"{entry.at}#{uuid4().hex[:8]}"},
                    "ConditionExpression": "attribute_not_exists(customer)",
                }
            }
        ]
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
            payout = asdict(pays) | {"state": "due", "created": int(time.time())}
            writes.append(self._new(pk, f"PAYOUT#{pays.id}", payout))
        if asks and not self._get(APPROVALS, asks.id):  # asking twice doesn't queue it twice
            writes.append(self._new(APPROVALS, asks.id, asdict(asks)))
        if closes:
            writes.append(
                {
                    "Delete": {
                        "TableName": self.table,
                        "Key": {"pk": APPROVALS, "sk": closes.id},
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

    def _new(self, pk: str, sk: str, item: dict) -> dict:
        return {
            "Put": {
                "TableName": self.table,
                "Item": {"pk": pk, "sk": sk, **item},
                "ConditionExpression": "attribute_not_exists(pk)",
            }
        }

    def approval(self, approval_id: str) -> Approval:
        row = self._get(APPROVALS, approval_id)
        if row is None:
            raise KeyError(approval_id)
        return _approval(row)

    def approvals(self) -> list[Approval]:
        return [_approval(row) for row in self._all(self.table, Key("pk").eq(APPROVALS))]

    def trail(self, customer: str) -> list[Entry]:
        rows = self._all(self.audit_table, Key("customer").eq(customer))
        return [Entry(**row | {"cents": int(row["cents"])}) for row in rows]

    def count_message(self, customer: str, day: date) -> int:
        done = self.db.update_item(
            TableName=self.table,
            Key={"pk": f"C#{customer}", "sk": f"COUNT#{day}"},
            UpdateExpression="ADD messages :one SET expires = :later",
            ExpressionAttributeValues={":one": 1, ":later": int(time.time()) + 3 * 86_400},
            ReturnValues="UPDATED_NEW",
        )
        return int(done["Attributes"]["messages"])

    # The rest is for the payment worker and the daily check, not for the agent.

    def add_order(self, order: Order) -> None:
        item = asdict(order) | {
            "delivered": order.delivered.isoformat() if order.delivered else None,
            "refunded_cents": 0,
        }
        put = self._new(f"C#{order.customer}", f"ORDER#{order.id}", item)["Put"]
        self.db.put_item(**put)

    def mark_sent(self, customer: str, payout_id: str, receipt: str) -> None:
        self.db.update_item(
            TableName=self.table,
            Key={"pk": f"C#{customer}", "sk": f"PAYOUT#{payout_id}"},
            UpdateExpression="SET #state = :sent, receipt = :receipt",
            ConditionExpression="attribute_exists(pk)",
            ExpressionAttributeNames={"#state": "state"},
            ExpressionAttributeValues={":sent": "sent", ":receipt": receipt},
        )

    def problems(self, late_after_seconds: int = 3600) -> list[str]:
        """Add the books up again from scratch. An empty list means every cent is explained."""
        orders, payouts, provider, more = {}, [], {}, {}
        while True:
            page = self.db.scan(TableName=self.table, ConsistentRead=True, **more)
            for row in page["Items"]:
                if row["sk"].startswith("ORDER#"):
                    orders[row["pk"], row["id"]] = row
                elif row["sk"].startswith("PAYOUT#"):
                    payouts.append(row)
                elif row["pk"] == "PROVIDER":
                    provider[row["sk"]] = row
            if "LastEvaluatedKey" not in page:
                break
            more = {"ExclusiveStartKey": page["LastEvaluatedKey"]}

        found, totals = [], {}
        for p in payouts:
            key = p["pk"], p["order_id"]
            totals[key] = totals.get(key, 0) + p["cents"]
            received = provider.pop(p["id"], None)
            if p["state"] == "sent" and (received is None or received["cents"] != p["cents"]):
                found.append(f"{p['id']}: marked sent, but the provider has a different record")
            if p["state"] == "due" and p["created"] < time.time() - late_after_seconds:
                found.append(f"{p['id']}: still not sent")
        for key, order in orders.items():
            total = totals.pop(key, 0)
            if total != order["refunded_cents"]:
                found.append(f"{key[1]}: order says {order['refunded_cents']}, payouts say {total}")
            if total > order["paid_cents"]:
                found.append(f"{key[1]}: refunded more than was paid")
        found += [f"{order_id}: paid out on an order that doesn't exist" for _, order_id in totals]
        found += [
            f"{payout_id}: the provider paid something we never decided" for payout_id in provider
        ]
        return found


def _approval(row: dict) -> Approval:
    return Approval(
        row["id"], row["customer"], row["order_id"], int(row["cents"]), row["payout_id"]
    )


class PretendProvider:
    """A pretend payment provider. Like a real one, it pays a given id only once."""

    def __init__(self, store: DynamoStore):
        self.store = store

    def send(self, payout_id: str, cents: int) -> str:
        receipt = f"test-{payout_id}"
        new = self.store._new("PROVIDER", payout_id, {"cents": cents, "receipt": receipt})
        try:
            self.store.db.put_item(**new["Put"])
        except ClientError as error:
            if error.response["Error"]["Code"] != "ConditionalCheckFailedException":
                raise
        return receipt


def create_tables(store: DynamoStore) -> None:
    """For tests and local runs. On AWS, template.yaml makes the same tables."""
    keys = {store.table: ("pk", "sk"), store.audit_table: ("customer", "at")}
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
