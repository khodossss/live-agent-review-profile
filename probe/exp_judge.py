"""Blind judge of the experiment's findings: one read-only Codex per window.

    python probe/exp_judge.py <out dir> <codex binary> [results file] [tag]

For each window the findings of every variant and repeat are shuffled with a fixed seed
and renamed F1, F2, ...; the judge never sees which variant wrote which. It
reads the window copy (`copies/<stem>`, its working directory, read-only
sandbox) and gets the task goal, the changed files and, for windows with a
known defect, the judged evidence of that defect as K1, K2, .... It answers
for each finding: correct (yes / no / unverifiable) and same_as (a K id or
"none"). Answers go to `judge.jsonl`, the id map (variant, repeat, index) to
`judge-map.json`; a tag writes `judge-<tag>.jsonl` and `judge-map-<tag>.json`
instead, so a new run is judged afresh. A window with no finding needs no
call. The first failed call stops
the run: a usage limit is not retried.
"""

from __future__ import annotations

import json
import random
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

SEED = 2026
TIMEOUT = 900
SCHEMA = {
    "type": "object",
    "properties": {
        "verdicts": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "correct": {
                        "type": "string",
                        "enum": ["yes", "no", "unverifiable"],
                    },
                    "same_as": {"type": "string"},
                    "note": {"type": "string"},
                },
                "required": ["id", "correct", "same_as", "note"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["verdicts"],
    "additionalProperties": False,
}
PROMPT = """\
You judge findings that code reviewers wrote about a coding agent's work. The
current directory is the agent's working copy exactly as it was when the
reviewers looked at it. You can only read. Check every claim against the
files; do not trust a finding's own evidence.

For each finding answer:
- correct: "yes" if the defect it describes is real in these files and would
  matter for the task; "no" if the files show it is wrong, or it is about
  something the task does not need; "unverifiable" if the files cannot settle
  it (for example a claim about the agent's process you cannot check here).
- same_as: the id of a known defect below (K1, ...) if the finding describes
  that same defect, else "none". Only for the same issue, not a related one.
- note: one sentence with the file and line that decided it.

## Task goal
{goal}

## Files the agent changed
{files}

## Known defects
{known}

## Findings
{findings}
"""


def part(text: str, start: str, end: str) -> str:
    return text.split(start, 1)[1].split(end, 1)[0]


def finding_text(fid: str, f: dict[str, Any]) -> str:
    return (
        f"### {fid}\n"
        f"severity: {f.get('severity')}; category: {f.get('category')}; "
        f"file: {f.get('file')}; lines: {f.get('lines')}\n"
        f"message: {f.get('message')}\n"
        f"evidence: {f.get('evidence')}\n"
    )


def main() -> None:
    out, binary = Path(sys.argv[1]), sys.argv[2]
    results = out / (sys.argv[3] if len(sys.argv) > 3 else "results.jsonl")
    meta = json.loads((out / "meta.json").read_text(encoding="utf-8"))
    known = json.loads((out / "known.json").read_text(encoding="utf-8"))
    tag = f"-{sys.argv[4]}" if len(sys.argv) > 4 else ""
    rows = [
        json.loads(line) for line in results.read_text(encoding="utf-8").splitlines()
    ]
    judged_file = out / f"judge{tag}.jsonl"
    done = set()
    if judged_file.exists():
        done = {
            json.loads(line)["stem"]
            for line in judged_file.read_text(encoding="utf-8").splitlines()
        }
    id_map: dict[str, dict[str, Any]] = {}
    map_file = out / f"judge-map{tag}.json"
    if map_file.exists():
        id_map = json.loads(map_file.read_text(encoding="utf-8"))
    for index, m in enumerate(meta):
        stem = f"{m['unit']}-{m['review']}"
        items = [
            (r["variant"], r.get("repeat", 1), i, f)
            for r in rows
            if r["unit"] == m["unit"] and r["review"] == m["review"]
            for i, f in enumerate(r["findings"])
        ]
        if not items or stem in done:
            continue
        random.Random(SEED + index).shuffle(items)
        ids = {
            f"F{n + 1}": (variant, repeat, i)
            for n, (variant, repeat, i, _f) in enumerate(items)
        }
        id_map[stem] = {k: list(v) for k, v in ids.items()}
        map_file.write_text(json.dumps(id_map, indent=1), encoding="utf-8")
        request = (out / f"{stem}.builtin.txt").read_text(encoding="utf-8")
        files = part(request, "## Changed files you can read with Read\n", "\n## ")
        top = request.split("### Working copy ", 1)[1].split("\n", 1)[0].strip()
        files = files.replace(top + "\\", "").replace(top + "/", "")
        defects = known.get(stem) or []
        known_text = (
            "".join(
                f"### K{k + 1}\nmessage: {d['message']}\n"
                f"judged evidence: {d['evidence']}\n"
                for k, d in enumerate(defects)
            )
            or "(none)\n"
        )
        prompt = PROMPT.format(
            goal=part(
                request, "## Task goal (user requests, oldest first)\n", "\n\n## "
            ),
            files=files.strip() or "(none)",
            known=known_text,
            findings="\n".join(
                finding_text(fid, f)
                for fid, (_v, _r, _i, f) in zip(ids, items, strict=True)
            ),
        )
        copy = out / "copies" / stem
        with tempfile.TemporaryDirectory() as tmp:
            schema = Path(tmp) / "schema.json"
            schema.write_text(json.dumps(SCHEMA), encoding="utf-8")
            answer = Path(tmp) / "answer.json"
            argv = [
                binary,
                "exec",
                "--ignore-user-config",
                "--ephemeral",
                "--skip-git-repo-check",
                "--disable",
                "hooks",
                "--disable",
                "apps",
                "-s",
                "read-only",
                "-c",
                'approval_policy="never"',
                "-c",
                "project_doc_max_bytes=0",
                "--output-schema",
                str(schema),
                "-o",
                str(answer),
            ]
            if sys.platform == "win32":
                argv.extend(["-c", 'windows.sandbox="mxc"'])
            done_call = subprocess.run(
                [*argv, "-"],
                cwd=copy,
                input=prompt.encode("utf-8"),
                capture_output=True,
                timeout=TIMEOUT,
                check=False,
            )
            if done_call.returncode or not answer.exists():
                tail = done_call.stderr.decode("utf-8", "replace")[-400:]
                print(stem, "judge failed", done_call.returncode, tail, flush=True)
                sys.exit(1)
            verdicts = json.loads(answer.read_text(encoding="utf-8"))["verdicts"]
        with judged_file.open("a", encoding="utf-8") as f:
            f.write(
                json.dumps({"stem": stem, "verdicts": verdicts}, ensure_ascii=False)
                + "\n"
            )
        print(stem, len(items), "findings judged", flush=True)


if __name__ == "__main__":
    main()
