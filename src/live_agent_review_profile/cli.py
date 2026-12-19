"""Command lines: `live-agent-review-context` (the contract with live-agent-review) and
`live-agent-review-exec` (a stand-in reviewer binary for live probes only).

`live-agent-review-context` reads one JSON object on stdin:

    {"version": 1, "rule": "R2" | null,
     "copies": [{"top": "<abs path>", "base": "<commit>" | null,
                 "files": ["<abs path>", ...]}, ...],
     "budget_chars": 24000, "deadline_seconds": 20}

(`rule`, `budget_chars`, `deadline_seconds` optional) and writes the section,
UTF-8, to stdout. Exit codes: 0 built (stdout may be empty: nothing affected),
3 degraded (stdout holds what was built and a line saying which graph was not
available), 2 bad input (stdout empty). stderr: one line of counts and time, or
the reason of a failure; never code. `--from-request` reads a live-agent-review request
instead and takes the copies and changed ranges from its diff section.

`live-agent-review-exec` goes in `LIVE_AGENT_REVIEW_CLAUDE` or
`LIVE_AGENT_REVIEW_CODEX`
for a live probe without a live-agent-review change; it is a probe tool, not for
users. The real binary is `LIVE_AGENT_REVIEW_AGENT_REAL`.
Started as a reviewer (`LIVE_AGENT_REVIEW_REVIEWER=1`) it reads the request from
stdin, appends the section and runs the real binary with the same arguments;
otherwise it only runs the real binary. Not for measurement: a request the
live-agent-review saves in debug mode does not hold the section.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from importlib import resources
from pathlib import Path
from typing import Any

from live_agent_review_profile import graph, section
from live_agent_review_profile.context import DEFAULT_BUDGET
from live_agent_review_profile.hunks import parse_request
from live_agent_review_profile.section import DEFAULT_DEADLINE

EXIT_OK, EXIT_BAD_INPUT, EXIT_DEGRADED = 0, 2, 3
REAL_ENV = "LIVE_AGENT_REVIEW_AGENT_REAL"
REVIEWER_ENV = "LIVE_AGENT_REVIEW_REVIEWER"
DEADLINE_ENV = "LIVE_AGENT_REVIEW_CONTEXT_DEADLINE"


class BadInputError(Exception):
    pass


def parse_input(raw: str) -> tuple[list[section.CopyInput], int, float]:
    try:
        data = json.loads(raw)
    except ValueError:
        raise BadInputError("input is not JSON") from None
    if not isinstance(data, dict) or data.get("version") != 1:
        raise BadInputError("version must be 1")
    copies_raw = data.get("copies")
    if not isinstance(copies_raw, list):
        raise BadInputError("copies must be a list")
    copies: list[section.CopyInput] = []
    for item in copies_raw:
        if not isinstance(item, dict) or not isinstance(item.get("top"), str):
            raise BadInputError("each copy needs top")
        files = item.get("files", [])
        base = item.get("base")
        if not isinstance(files, list) or not all(isinstance(f, str) for f in files):
            raise BadInputError("files must be a list of paths")
        if base is not None and not isinstance(base, str):
            raise BadInputError("base must be a string or null")
        top = Path(item["top"])
        if not top.is_absolute() or not all(Path(f).is_absolute() for f in files):
            raise BadInputError("paths must be absolute")
        copies.append(section.CopyInput(top, [Path(f) for f in files], base))
    budget = data.get("budget_chars", DEFAULT_BUDGET)
    deadline = data.get("deadline_seconds", DEFAULT_DEADLINE)
    numbers_ok = all(
        isinstance(v, int | float) and not isinstance(v, bool) and v > 0
        for v in (budget, deadline)
    )
    if not numbers_ok:
        raise BadInputError(
            "budget_chars and deadline_seconds must be positive numbers"
        )
    return copies, int(budget), float(deadline)


def copies_from_request(request: str) -> list[section.CopyInput]:
    return [
        section.CopyInput(Path(top), changes=files)
        for top, files in parse_request(request).items()
    ]


def _report(result: section.Result) -> None:
    s = result.stats
    print(
        f"live-agent-review-context {result.outcome} {result.seconds:.1f}s "
        f"changed={s.changed} symbols={s.symbols} "
        f"callers={s.callers} tests={s.tests} importers={s.importers} "
        f"omitted={s.omitted} chars={len(result.text)}",
        file=sys.stderr,
    )


def _write(text: str) -> None:
    sys.stdout.buffer.write(text.encode("utf-8"))
    sys.stdout.flush()


def _forget(target: str | None) -> int:
    root = graph.cache_root() / "graphs"
    if target is None:
        shutil.rmtree(root, ignore_errors=True)
        print(f"removed {root}", file=sys.stderr)
        return 0
    folder = graph.data_dir(Path(target))
    shutil.rmtree(folder, ignore_errors=True)
    print(f"removed {folder}", file=sys.stderr)
    return 0


def profile_text() -> str:
    return (
        resources.files("live_agent_review_profile")
        .joinpath("live-agent-review.md")
        .read_text(encoding="utf-8")
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="live-agent-review-context", description=__doc__.split("\n", 1)[0]
    )
    parser.add_argument(
        "--from-request",
        action="store_true",
        help="stdin is a live-agent-review request",
    )
    parser.add_argument("--budget", type=int, default=None)
    parser.add_argument("--deadline", type=float, default=None)
    sub = parser.add_subparsers(dest="command")
    forget = sub.add_parser(
        "forget", help="delete cached graphs (all, or of one working copy)"
    )
    forget.add_argument("top", nargs="?")
    sub.add_parser("profile", help="print the reviewer profile live-agent-review.md")
    warm = sub.add_parser("warm", help="build the graph of a working copy now")
    warm.add_argument("top")
    args = parser.parse_args(argv)
    if args.command == "forget":
        return _forget(args.top)
    if args.command == "warm":
        try:
            graph.build_now(Path(args.top))
        except graph.GraphUnavailableError as exc:
            print(f"live-agent-review-context warm failed: {exc}", file=sys.stderr)
            return 1
        return EXIT_OK
    if args.command == "profile":
        _write(profile_text())
        return EXIT_OK
    raw = sys.stdin.buffer.read().decode("utf-8", "replace")
    try:
        if args.from_request:
            copies = copies_from_request(raw)
            budget, deadline = DEFAULT_BUDGET, DEFAULT_DEADLINE
        else:
            copies, budget, deadline = parse_input(raw)
    except BadInputError as exc:
        print(f"live-agent-review-context bad input: {exc}", file=sys.stderr)
        return EXIT_BAD_INPUT
    result = section.build(
        copies,
        budget=args.budget or budget,
        deadline=args.deadline or deadline,
    )
    _write(result.text)
    _report(result)
    return EXIT_DEGRADED if result.outcome == "degraded" else EXIT_OK


def _real_binary() -> str:
    real = os.environ.get(REAL_ENV)
    if not real:
        print(f"live-agent-review-exec: {REAL_ENV} is not set", file=sys.stderr)
        raise SystemExit(127)
    return real


def exec_main() -> int:
    real = _real_binary()
    argv = [real, *sys.argv[1:]]
    if os.environ.get(REVIEWER_ENV) != "1":
        return subprocess.run(argv, check=False).returncode
    request = sys.stdin.buffer.read().decode("utf-8", "replace")
    deadline = float(os.environ.get(DEADLINE_ENV) or DEFAULT_DEADLINE)
    extra = ""
    try:
        result = section.build(copies_from_request(request), deadline=deadline)
        extra = result.text
        _report(result)
    except Exception as exc:  # a probe must still reach the reviewer
        print(
            f"live-agent-review-exec: context failed: {type(exc).__name__}",
            file=sys.stderr,
        )
    if extra:
        request = request.rstrip("\n") + "\n\n" + extra
    kwargs: dict[str, Any] = {}
    done = subprocess.run(argv, input=request.encode("utf-8"), check=False, **kwargs)
    return done.returncode


if __name__ == "__main__":
    sys.exit(main())
