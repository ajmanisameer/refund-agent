"""`scripts/aws.sh up` must stop before it makes anything unless the account can't be billed."""

import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parent.parent / "scripts" / "aws.sh"


@pytest.mark.parametrize(
    ("aws_says", "goes_on"),
    [
        ("printf 'FREE\\tACTIVE\\n'", True),
        ("printf 'PAID\\tACTIVE\\n'", False),
        ("printf 'FREE\\tEXPIRED\\n'", False),
        ("printf 'None\\tNone\\n'", False),
        ("exit 1", False),  # AWS didn't answer, so we don't know
    ],
)
def test_only_an_active_free_plan_may_deploy(tmp_path, aws_says, goes_on):
    assert deployed(tmp_path, aws_says) == goes_on


def test_a_failed_check_stops_the_deploy(tmp_path):
    assert not deployed(tmp_path, "printf 'FREE\\tACTIVE\\n'", checks="exit 1")


def deployed(folder: Path, aws_says: str, checks: str = "exit 0") -> bool:
    """Run `up` with pretend tools, and say whether it got as far as building."""
    log = folder / "log"
    tools = {
        "aws": aws_says,
        "make": checks,
        "pip": "exit 0",
        "python3": "mkdir -p .venv/bin && touch .venv/bin/activate",
        "sam": f"echo $1 >> {log}; exit 9",  # always fails, so `up` never gets further
    }
    for name, body in tools.items():
        (folder / name).write_text(f"#!/bin/sh\n{body}\n")
        (folder / name).chmod(0o755)
    env = {"PATH": f"{folder}:/usr/bin:/bin"}
    done = subprocess.run([SCRIPT, "up"], env=env, cwd=folder, capture_output=True)
    assert done.returncode != 0
    return log.exists()
