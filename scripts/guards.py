"""Take out one safety check at a time and see whether the tests notice.

    python scripts/guards.py

Tests that pass say little unless they also fail when the code is wrong. Each row below breaks a
copy of the code in one place. If the tests still pass on any of them, this fails.
"""

import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).parent.parent

GUARDS = [  # what is taken out, where, the code, and what is left in its place
    (
        "only your own orders",
        "rules",
        "order is None or order.customer != customer",
        "order is None",
    ),
    ("no final sale items", "rules", "if order.final_sale:", "if False:"),
    (
        "only in time",
        "rules",
        "if (today - order.delivered).days > policy.return_days:",
        "if False:",
    ),
    ("never more than was paid", "rules", "if cents > left:", "if False:"),
    (
        "big refunds need a person",
        "rules",
        "if shop.refunded_cents(order_id) + cents > policy.person_above_cents:",
        "if False:",
    ),
    ("one payout per message", "desk", "if earlier := ", "if False and "),
    ("no approving your own refund", "desk", "if person == customer:", "if False:"),
    ("rules run again on a yes", "desk", 'elif decision.outcome != "refuse":', "else:"),
    ("the order hasn't changed", "dynamo", "refunded_cents = :seen AND ", ""),
    ("the provider pays an id once", "shop", "if payout_id in self.provider:", "if False:"),
    ("one shop per visitor", "dynamo", 'return f"{self.visit}#{name}"', 'return f"all#{name}"'),
    ("a visit ends", "dynamo", 'row is None or row["expires"] <= time.time()', "row is None"),
    ("limits", "dynamo", "attribute_not_exists(used) OR used < :limit", ":limit = :limit"),
    (
        "a fake desk result",
        "agent",
        'return re.sub(r"RESULT", "result", text, flags=re.I)',
        "return text",
    ),
    ("no false 'it is paid'", "agent", "if paid or not CLAIMS_PAID.search(reply):", "if True:"),
]


def noticed(guard: tuple[str, str, str, str]) -> bool:
    name, module, code, instead = guard
    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder) / "copy"
        for part in ("src", "tests", "evals", "scripts"):
            shutil.copytree(ROOT / part, copy / part)
        for part in ("pyproject.toml", "template.yaml"):
            shutil.copy(ROOT / part, copy / part)
        target = copy / "src" / "refund_agent" / f"{module}.py"
        text = target.read_text()
        if text.count(code) != 1:
            raise SystemExit(f"{name}: expected this exactly once in {module}.py: {code}")
        target.write_text(text.replace(code, instead))
        run = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider"],
            cwd=copy,
            env=os.environ | {"PYTHONPATH": str(copy / "src")},
            capture_output=True,
            text=True,
        )
        if run.returncode not in (0, 1):  # anything else means the tests didn't run
            raise SystemExit(f"{name}: {run.stdout[-500:]}")
        failed = [line for line in run.stdout.splitlines() if line.startswith(("FAILED", "ERROR"))]
        print(f"{'noticed' if failed else 'MISSED ':<8} {name:<30} {' '.join(failed)[:110]}")
        return bool(failed)


def main() -> int:
    with ThreadPoolExecutor(os.cpu_count()) as pool:
        found = list(pool.map(noticed, GUARDS))
    print(f"{sum(found)} of {len(found)} noticed")
    return 0 if all(found) else 1


if __name__ == "__main__":
    raise SystemExit(main())
