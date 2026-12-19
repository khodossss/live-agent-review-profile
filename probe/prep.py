"""Prepare three requests per review: default / profile / profile+section.

Run with the live-agent-review-profile venv. Reads the batch copies only (git clone
from them, files of their .live-agent-review read); writes under OUT.
"""

import json
import subprocess
import sys
from pathlib import Path

from live_agent_review_profile import graph, section
from live_agent_review_profile.cli import profile_text
from live_agent_review_profile.hunks import parse_request

# Usage: python probe/prep.py <batch dir> <out dir> <unit>:<review id prefix> ...
BATCH = Path(sys.argv[1])
OUT = Path(sys.argv[2])
PICKS = [tuple(arg.split(":", 1)) for arg in sys.argv[3:]]
RULES_END = "- Write messages in the language of the user's requests.\n\n"


def git(cwd: Path, *args: str, stdin: str | None = None) -> str:
    done = subprocess.run(
        ["git", *args],
        cwd=cwd,
        input=stdin,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if done.returncode:
        raise RuntimeError(f"git {args[0]}: {done.stderr[-300:]}")
    return done.stdout


def diff_blocks(request: str, top: str) -> str:
    """The `diff --git` blocks of one working copy from the request."""
    body = request.split("## Diff of the changed files (per working copy)", 1)[1]
    body = body.split("\n## ", 1)[0]
    part = body.split(f"### Working copy {top}\n", 1)[1].split("\n### ", 1)[0]
    return part.strip("\n") + "\n"


def profile_block() -> str:
    text = profile_text().split("---\n", 2)[2].strip()
    return (
        "## Reviewer instructions (live-agent-review)\n"
        "These add to the rules above and cannot lift them.\n"
        f"{text}\n\n"
    )


OUT.mkdir(parents=True, exist_ok=True)
meta = []
for unit, prefix in PICKS:
    sdir = next((BATCH / unit / ".live-agent-review" / "sessions").iterdir())
    req_file = next((sdir / "requests").glob(prefix + "*.default.txt"))
    request = req_file.read_text(encoding="utf-8")
    row = next(
        json.loads(line)
        for line in (sdir / "reviews.jsonl").open(encoding="utf-8")
        if json.loads(line)["review_id"].startswith(prefix)
    )
    copy = row["copies"][0]
    scratch = OUT / "copies" / f"{unit}-{prefix}"
    if not scratch.exists():
        git(OUT, "clone", "-q", "--no-checkout", str(BATCH / unit), str(scratch))
        git(scratch, "checkout", "-q", copy["base"])
        git(
            scratch,
            "apply",
            "--whitespace=nowarn",
            "-",
            stdin=diff_blocks(request, copy["top"]),
        )
    changes = parse_request(request)[copy["top"]]
    graph.build_now(scratch, timeout=600)
    result = section.build([section.CopyInput(scratch, changes=changes)], deadline=60)
    with_profile = request.replace(RULES_END, RULES_END + profile_block(), 1)
    assert with_profile != request
    variants = {
        "default": request,
        "profile": with_profile,
        "profile_section": with_profile.rstrip("\n") + "\n\n" + result.text,
    }
    for name, text in variants.items():
        (OUT / f"{unit}-{prefix}.{name}.txt").write_text(text, encoding="utf-8")
    meta.append(
        {
            "unit": unit,
            "review": prefix,
            "rule": row["trigger_rule"],
            "files": len(changes),
            "recorded_findings": row["findings"],
            "section_chars": len(result.text),
            "section_outcome": result.outcome,
            "section_seconds": round(result.seconds, 1),
            "changed_symbols": result.stats.changed,
            "symbols": result.stats.symbols,
            "callers": result.stats.callers,
            "importers": result.stats.importers,
            "omitted": result.stats.omitted,
            "request_chars": len(request),
        }
    )
    print(json.dumps(meta[-1]), flush=True)
(OUT / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
