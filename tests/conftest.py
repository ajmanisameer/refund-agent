"""Every store test runs against the shop in memory and the one in DynamoDB.

DynamoDB is faked by default. Set DYNAMO_URL to use a real copy:
    docker run -p 8001:8000 amazon/dynamodb-local
    DYNAMO_URL=http://localhost:8001 pytest
"""

import os
import time
from uuid import uuid4

import pytest
from moto import mock_aws

from refund_agent.dynamo import DynamoStore, create_tables
from refund_agent.shop import sample_shop

FAKE_LOGIN = {
    "region_name": "ap-south-1",
    "aws_access_key_id": "test",
    "aws_secret_access_key": "test",
}


def filled(**options) -> DynamoStore:
    name = f"test-{uuid4().hex[:8]}"
    store = DynamoStore(name, f"{name}-audit", **FAKE_LOGIN, **options)
    create_tables(store)
    store = store.at("visit", int(time.time()) + 3600)
    store.db.put_item(**store._new("visit", "VISIT", {"breaks": False})["Put"])
    for order in sample_shop().orders.values():
        store.add_order(order)
    return store


@pytest.fixture
def dynamo():
    if url := os.environ.get("DYNAMO_URL"):
        yield filled(endpoint_url=url)
    else:
        with mock_aws():
            yield filled()


@pytest.fixture(params=["memory", "dynamo"])
def store(request):
    return sample_shop() if request.param == "memory" else request.getfixturevalue("dynamo")
