import io
import json
import sys

import pytest

from live_agent_review_profile import cli
from live_agent_review_profile.context import is_secret_file, is_test_path


@pytest.mark.parametrize(
    "raw",
    [
        "not json",
        json.dumps({"version": 2, "copies": []}),
        json.dumps({"version": 1, "copies": [{"files": []}]}),
        json.dumps({"version": 1, "copies": [{"top": "rel", "files": []}]}),
        json.dumps(
            {"version": 1, "copies": [], "budget_chars": 0},
        ),
    ],
)
def test_bad_input_exits_2_with_empty_stdout(
    raw: str,
    monkeypatch: pytest.MonkeyPatch,
    capsysbinary: pytest.CaptureFixture[bytes],
) -> None:
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(raw.encode())))
    assert cli.main([]) == cli.EXIT_BAD_INPUT
    assert capsysbinary.readouterr().out == b""


def test_no_copies_is_ok_and_empty(
    monkeypatch: pytest.MonkeyPatch, capsysbinary: pytest.CaptureFixture[bytes]
) -> None:
    raw = json.dumps({"version": 1, "copies": []})
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(raw.encode())))
    assert cli.main([]) == cli.EXIT_OK
    assert capsysbinary.readouterr().out == b""


def test_profile_is_shipped() -> None:
    text = cli.profile_text()
    assert text.startswith("---\nname: live-agent-review\n")
    assert (
        "model:" not in text
    )  # both harnesses: the model stays the live-agent-review's choice


def test_secret_and_test_names() -> None:
    assert is_secret_file(".env") and is_secret_file("secrets.py")
    assert not is_secret_file(".env.example") and not is_secret_file("app.py")
    assert is_test_path("tests/a.py") and is_test_path("src/x.test.ts")
    assert is_test_path("pkg/test_a.py") and not is_test_path("src/attest.py")
