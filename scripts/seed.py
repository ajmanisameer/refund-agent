"""Put the sample orders into the tables on AWS, dated from today.

TABLE=... AUDIT_TABLE=... python scripts/seed.py
"""

import os
from datetime import UTC, datetime

from refund_agent.dynamo import DynamoStore
from refund_agent.shop import sample_shop

store = DynamoStore(os.environ["TABLE"], os.environ["AUDIT_TABLE"])
for order in sample_shop(datetime.now(UTC).date()).orders.values():
    try:
        store.add_order(order)
        print("added", order.id, "for", order.customer)
    except store.db.exceptions.ConditionalCheckFailedException:
        print(order.id, "is there already")
