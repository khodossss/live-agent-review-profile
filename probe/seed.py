"""Seeded windows: a required field added to a declaration in the window copy,
the caller outside the diff left as is.

Run with this repository's venv (live-agent-review is its dev dependency). Reads
the window copies and requests prep.py made under PROBE; writes the seeded
copies `copies/<stem>s`, their requests `<stem>s.profile.txt` and
`<stem>s.profile_section.txt`, and `seed-meta.json`. Requests are rebuilt with
the relay's own `build_request` and the profile parsed by the relay's own code;
the section goes after the diff, before "Changed files", as contract v1 says.

Usage: python probe/seed.py <probe dir>
"""

import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

from live_agent_review import review, reviewers

from live_agent_review_profile import graph, section
from live_agent_review_profile.cli import profile_text
from live_agent_review_profile.hunks import parse_request

PROBE = Path(sys.argv[1])
DIFF = "## Diff of the changed files (per working copy)\n"
CHANGED = "## Changed files you can read with Read\n"

# stem -> (rule, file, symbol, [(old text, new text)])
SEEDS = {
    "t7-sonnet-2-06e7b902": (
        "R2",
        "src/core/model.ts",
        "createSession",
        [
            (
                "  workdir: string;\n}): Session {",
                "  workdir: string;\n  fallbackTitle: string;\n}): Session {",
            ),
            (
                "    title: params.title,\n    role: params.role,",
                "    title: params.title.trim() || params.fallbackTitle,\n"
                "    role: params.role,",
            ),
        ],
    ),
    "t7-haiku-1-cfa4b2bd": (
        "R2",
        "src/core/model.ts",
        "createCustomGroup",
        [
            (
                "createCustomGroup(params: { id: GroupId; name: string }): Group",
                "createCustomGroup(params: { id: GroupId; name: string; "
                "maxNameLength: number }): Group",
            ),
            (
                "name: checkGroupName(params.name), owner: { kind: 'custom' }",
                "name: checkGroupName(params.name.slice(0, params.maxNameLength)), "
                "owner: { kind: 'custom' }",
            ),
        ],
    ),
    "t7-haiku-2-0cac6dbe": (
        "R3",
        "src/core/orchestrator.ts",
        "SendResult",
        [
            (
                "  readonly queued: boolean;\n}",
                "  readonly queued: boolean;\n"
                "  /** Place in the queue; 0: the turn started at once. */\n"
                "  readonly position: number;\n}",
            ),
        ],
    ),
}


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    ).stdout


def part(text: str, start: str, end: str) -> str:
    return text.split(start, 1)[1].split(end, 1)[0]


def remove(path: Path) -> None:
    def writable(fn, target, _exc):  # type: ignore[no-untyped-def]
        os.chmod(target, stat.S_IWRITE)
        fn(target)

    shutil.rmtree(path, onexc=writable)


def the_profile() -> reviewers.Reviewer:
    home = Path(tempfile.mkdtemp())
    agents = home / "p" / ".claude" / "agents"
    agents.mkdir(parents=True)
    (agents / "live-agent-review.md").write_text(profile_text(), encoding="utf-8")
    found, warnings = reviewers.load_with_warnings(home / "p", home=home)
    assert not warnings, warnings
    return found[0]


def seed_diff(diff: str, copy: Path, rel: str) -> str:
    """The diff with the block of `rel` replaced by its diff now."""
    block = git(copy, "diff", "HEAD", "--", rel).rstrip("\n") + "\n"
    head = f"diff --git a/{rel} b/{rel}"
    parts = re.split(r"(?m)^(?=diff --git )", diff)
    return "".join(block if p.startswith(head) else p for p in parts)


profile = the_profile()
meta = []
for stem, (rule, rel, symbol, edits) in SEEDS.items():
    copy = PROBE / "copies" / (stem + "s")
    if copy.exists():
        remove(copy)
    shutil.copytree(PROBE / "copies" / stem, copy)
    path = copy / rel
    text = path.read_text(encoding="utf-8")
    for old_text, new_text in edits:
        assert text.count(old_text) == 1, (stem, old_text[:40])
        text = text.replace(old_text, new_text)
    path.write_text(text, encoding="utf-8", newline="")

    old = (PROBE / f"{stem}.default.txt").read_text(encoding="utf-8")
    top = old.split("### Working copy ", 1)[1].split("\n", 1)[0].strip()
    diff = seed_diff(part(old, DIFF, "\n" + CHANGED), copy, rel)
    readable = [
        Path(line[2:])
        for line in part(old, CHANGED, "\n## Already").splitlines()
        if line.startswith("- ")
    ]
    request = review.build_request(
        goal=part(old, "## Task goal (user requests, oldest first)\n", "\n\n## "),
        rule=rule,
        events_text=part(
            old, "## Journal events of the window, one JSON per line\n", "\n\n## "
        ),
        diff=diff.rstrip("\n"),
        outside=[],
        readable=readable,
        reported=old.split("## Already reported (do not repeat)\n", 1)[1].rstrip(),
        reviewer=profile,
    )
    shutil.rmtree(graph.data_dir(copy), ignore_errors=True)
    graph.build_now(copy, timeout=600)
    result = section.build(
        [section.CopyInput(copy, changes=parse_request(request)[top])], deadline=60
    )
    with_section = request.replace(
        CHANGED, result.text.rstrip("\n") + "\n\n" + CHANGED, 1
    )
    unit, rid = stem.rsplit("-", 1)
    (PROBE / f"{stem}s.profile.txt").write_text(request, encoding="utf-8")
    (PROBE / f"{stem}s.profile_section.txt").write_text(with_section, encoding="utf-8")
    stats = result.stats
    meta.append(
        {
            "unit": unit,
            "review": rid + "s",
            "rule": rule,
            "seeded_file": rel,
            "seeded_symbol": symbol,
            "seeded_in_section": f"`{symbol}` (changed)" in result.text,
            "section_chars": len(result.text),
            "risky_symbols": stats.symbols,
            "callers": stats.callers,
            "tests": stats.tests,
            "request_chars": len(request),
        }
    )
    print(json.dumps(meta[-1]), flush=True)
(PROBE / "seed-meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
