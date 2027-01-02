"""`scripts/aws.sh up` must stop before it makes anything unless the account can't be billed."""

import os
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
    log = tmp_path / "log"
    for name, body in (("aws", aws_says), ("sam", f"echo $1 >> {log}; exit 9")):
        (tmp_path / name).write_text(f"#!/bin/sh\n{body}\n")
        (tmp_path / name).chmod(0o755)
    path = f"{tmp_path}:{os.environ['PATH']}"
    done = subprocess.run([SCRIPT, "up"], env={"PATH": path}, capture_output=True)
    assert done.returncode != 0  # our pretend `sam` always fails, so `up` never gets further
    assert log.exists() == goes_on
