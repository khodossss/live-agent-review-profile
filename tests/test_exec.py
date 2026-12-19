"""live-agent-review-exec: passes through for the worker, appends for the reviewer."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

ECHO = "import sys; data = sys.stdin.buffer.read(); sys.stdout.buffer.write(data)"


def _run(env_extra: dict[str, str], stdin: bytes, tmp_path: Path) -> bytes:
    env = {k: v for k, v in os.environ.items() if k != "LIVE_AGENT_REVIEW_REVIEWER"}
    env.update(env_extra)
    env["LIVE_AGENT_REVIEW_AGENT_REAL"] = sys.executable
    env["LIVE_AGENT_REVIEW_AGENT_CACHE"] = str(tmp_path / "cache")
    starter = (
        "from live_agent_review_profile.cli import exec_main;"
        " raise SystemExit(exec_main())"
    )
    done = subprocess.run(
        [sys.executable, "-c", starter, "-c", ECHO],
        input=stdin,
        capture_output=True,
        env=env,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return done.stdout


def test_worker_call_passes_through(tmp_path: Path) -> None:
    assert _run({}, b"hello", tmp_path) == b"hello"


def test_reviewer_call_without_diff_keeps_request(tmp_path: Path) -> None:
    request = b"rules\n\n## Task goal\n[1] x\n"
    out = _run({"LIVE_AGENT_REVIEW_REVIEWER": "1"}, request, tmp_path)
    assert out == request


@pytest.mark.parametrize("value", ["", "0"])
def test_not_a_reviewer_when_flag_is_not_one(value: str, tmp_path: Path) -> None:
    assert _run({"LIVE_AGENT_REVIEW_REVIEWER": value}, b"abc", tmp_path) == b"abc"
