"""Send a crowd at a running service, then count the money.

    python scripts/load.py                              # starts its own copy, in this process
    python scripts/load.py --url URL                    # one that is already running

Without --url it uses DynamoDB at DYNAMO_URL, the real web service and a stand-in model, so the
numbers say how fast our own code and storage are. They don't include a real model.
"""

import argparse
import os
import statistics
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import httpx

from refund_agent.dynamo import DynamoVisits


def start_local():
    import uvicorn
    from botocore.config import Config

    from refund_agent.api import create_app
    from refund_agent.dynamo import DynamoStore, DynamoVisits, create_tables
    from refund_agent.models import PushoverModel
    from refund_agent.visits import Limits

    name = f"load-{uuid4().hex[:8]}"
    store = DynamoStore(
        name,
        f"{name}-audit",
        endpoint_url=os.environ.get("DYNAMO_URL", "http://localhost:8001"),
        region_name="ap-south-1",
        aws_access_key_id="test",
        aws_secret_access_key="test",
        config=Config(max_pool_connections=100),
    )
    create_tables(store)
    no_limits = Limits(10**9, 10**9, 10**9, 10**9)
    # As on AWS, the web service doesn't send the payouts itself.
    app = create_app(PushoverModel(), DynamoVisits(store), no_limits, worker=lambda shop: None)
    server = uvicorn.Server(uvicorn.Config(app, port=8765, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)
    return store, "http://127.0.0.1:8765"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url")
    parser.add_argument("--requests", type=int, default=3_000)
    parser.add_argument("--at-once", type=int, default=25)
    parser.add_argument("--visitors", type=int, default=200)
    args = parser.parse_args()

    store = None
    url = args.url
    if not url:
        store, url = start_local()
    web = httpx.Client(base_url=url, timeout=35, limits=httpx.Limits(max_connections=args.at_once))

    tokens = [web.post("/visits").json()["visit"] for _ in range(args.visitors)]
    path = "/customers/maya/messages"

    def one(n: int) -> tuple[float, int]:
        # Each visitor asks for $10 back on a $45 order, again and again. Every message goes out
        # twice with the same key, the way a phone with a bad signal would send it.
        headers = {"Idempotency-Key": f"load-key-{n // 2:08}"}
        headers["X-Visit"] = tokens[(n // 2) % args.visitors]
        started = time.perf_counter()
        answer = web.post(path, json={"text": "Refund $10 on A100"}, headers=headers)
        return time.perf_counter() - started, answer.status_code

    started = time.perf_counter()
    with ThreadPoolExecutor(args.at_once) as pool:
        results = list(pool.map(one, range(args.requests)))
    took = time.perf_counter() - started

    times = [seconds * 1000 for seconds, _ in results]
    cuts = statistics.quantiles(times, n=100)
    print(f"{args.requests} requests, {args.at_once} at once, {args.requests / took:.0f} a second")
    print(f"half under {cuts[49]:.0f} ms, 95% under {cuts[94]:.0f} ms, 99% under {cuts[98]:.0f} ms")
    print(f"answers by status: {dict(Counter(status for _, status in results))}")
    bad = sum(status != 200 for _, status in results)

    if store is None:
        return 1 if bad else 0
    asked = Counter((n // 2) % args.visitors for n in range(0, args.requests, 2))
    visits = DynamoVisits(store)
    wrong = 0
    for n, token in enumerate(tokens):
        should_be = min(asked[n], 4) * 1_000  # four tens fit into $45
        wrong += visits.enter(token).look("maya", "A100").refunded_cents("A100") != should_be
    problems = [p for p in store.problems() if "still not sent" not in p]
    print(f"visitors with the wrong refund total: {wrong} of {args.visitors}")
    print(f"problems found in the books: {len(problems)}")
    return 1 if bad or wrong or problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
