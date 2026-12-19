"""Built-in reviewer vs the profile: pick windows, rebuild full window copies,
write the requests of both variants.

Run with this repository's venv (live-agent-review is its dev dependency):

    python probe/exp_select.py <measure dir> <out dir>

Reads only: the measure's judged cases (`both/all/cases`, `both/all/labels`),
the unit status files (`<slice>1/units/*.json`) and, of each batch copy, its
git objects and the saved journal (`.agent-relay/sessions/<id>/`, the relay's
old directory name: read by path, no relay code reads the store). Writes only
under OUT: `copies/<stem>` (a clone of the batch copy at the window's state),
`<stem>.builtin.txt`, `<stem>.profile.txt`, `meta.json`, `known.json`.

A window copy is the full state of the working copy at the review: a checkout
of the window's HEAD, then, for each file any request of the session showed up
to this window, its state from the latest such request (that request's base
plus its diff block), when no commit came in between. The window's own files
are checked against the fingerprints the review took (sha256, in LF / CRLF /
final-newline forms); a window that fails is replaced by the next one.
"""

from __future__ import annotations

import glob
import hashlib
import json
import os
import random
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from live_agent_review import review, reviewers

from live_agent_review_profile.cli import profile_text

SEED = 2026
KNOWN_PER_SLICE = {"codex": 5, "claude": 5}
CLEAN_PER_SLICE = {"codex": 3, "claude": 2}
JOURNAL = ".agent-relay"
DIFF = "## Diff of the changed files (per working copy)\n"
CHANGED = "## Changed files you can read with Read\n"
HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def git(
    cwd: Path, *args: str, check: bool = True
) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        check=check,
        env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"},
    )


def read_rows(path: Path) -> list[dict[str, Any]]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows


def part(text: str, start: str, end: str) -> str:
    return text.split(start, 1)[1].split(end, 1)[0]


def remove(path: Path) -> None:
    def writable(fn, target, _exc):  # type: ignore[no-untyped-def]
        os.chmod(target, stat.S_IWRITE)
        fn(target)

    shutil.rmtree(path, onexc=writable)


# -- diff blocks ---------------------------------------------------------------


@dataclass
class Block:
    rel: str
    text: str
    new: bool = False
    deleted: bool = False
    binary: bool = False
    hunks: list[tuple[int, int, list[str]]] = field(default_factory=list)


def blocks_of(request: str, top: str) -> dict[str, Block]:
    """The diff blocks of one working copy in a request, by relative path."""
    if DIFF not in request:
        return {}
    body = part(request, DIFF, "\n" + CHANGED)
    marker = f"### Working copy {top}\n"
    if marker not in body:
        return {}
    section = body.split(marker, 1)[1].split("\n### Working copy ", 1)[0]
    found: dict[str, Block] = {}
    for raw in re.split(r"(?m)^(?=diff --git )", section):
        if not raw.startswith("diff --git "):
            continue
        rel = raw.split("\n", 1)[0].split(" b/", 1)[-1].strip()
        block = Block(rel, raw)
        head = raw.split("\n@@", 1)[0]
        block.new = "\nnew file mode" in head
        block.deleted = "\ndeleted file mode" in head
        block.binary = "Binary files" in head or "GIT binary patch" in raw
        current: list[str] | None = None
        for line in raw.split("\n")[1:]:
            match = HUNK.match(line)
            if match:
                old_start = int(match.group(1))
                old_len = int(match.group(2) or "1")
                current = []
                block.hunks.append((old_start, old_len, current))
            elif current is not None and line[:1] in (" ", "-", "+", "\\"):
                current.append(line)
        found[rel] = block
    return found


def apply(block: Block, base: bytes) -> bytes | None:
    """The new side of `block` applied to `base`; None when it cannot be.
    The final newline is not tracked: the check tolerates both forms."""
    if block.binary:
        return None
    lines = base.decode("utf-8", "replace").replace("\r\n", "\n").split("\n")
    if lines and lines[-1] == "":
        lines = lines[:-1]
    out: list[str] = []
    pos = 0
    for old_start, old_len, body in block.hunks:
        start = old_start - 1 if old_len > 0 else old_start
        if start < pos or start > len(lines):
            return None
        out.extend(lines[pos:start])
        pos = start
        for line in body:
            tag, rest = line[:1], line[1:]
            if tag == " ":
                if pos >= len(lines):
                    return None
                out.append(lines[pos])
                pos += 1
            elif tag == "-":
                pos += 1
            elif tag == "+":
                out.append(rest)
    out.extend(lines[pos:])
    return ("\n".join(out) + "\n").encode("utf-8") if out else b""


def fingerprints_match(data: bytes, fingerprint: str) -> bool:
    forms = {data, data.replace(b"\r\n", b"\n"), data.replace(b"\n", b"\r\n")}
    more = set()
    for form in forms:
        more.add(form.rstrip(b"\r\n"))
        more.add(form.rstrip(b"\r\n") + b"\n")
        more.add(form.rstrip(b"\r\n") + b"\r\n")
    forms |= more
    return any("sha256:" + hashlib.sha256(f).hexdigest() == fingerprint for f in forms)


# -- windows ---------------------------------------------------------------


@dataclass
class Window:
    slice: str
    copy: Path  # the batch copy
    sdir: Path  # its session journal
    review_id: str
    known: list[dict[str, Any]]

    @property
    def stem(self) -> str:
        return f"{self.copy.name}-{self.review_id[:8]}"


def slice_of(path: str) -> str | None:
    low = path.replace("\\", "/").lower()
    if "/codex1/" in low:
        return "codex"
    if "/claude1/" in low:
        return "claude"
    return None


def known_windows(measure: Path) -> list[Window]:
    labels: dict[str, dict[str, Any]] = {}
    for f in glob.glob(str(measure / "both" / "all" / "labels" / "*.jsonl")):
        for row in read_rows(Path(f)):
            labels[row["case"]] = row
    by_review: dict[str, Window] = {}
    for cf in sorted(
        glob.glob(str(measure / "both" / "all" / "cases" / "*" / "*" / "case.json"))
    ):
        case = json.loads(Path(cf).read_text(encoding="utf-8"))
        label = labels.get(case["case"])
        if case.get("approach") != "relay" or not label or label["correct"] != "yes":
            continue
        request = Path(case["request_path"])
        sl = slice_of(str(request))
        if sl is None:
            continue
        rid = case["finding"]["review_id"]
        window = by_review.setdefault(
            rid,
            Window(sl, request.parents[4], request.parents[1], rid, []),
        )
        window.known.append(
            {
                "file": case["finding"].get("file"),
                "message": case["finding"]["message"],
                "evidence": label["evidence"],
            }
        )
    return list(by_review.values())


def clean_windows(measure: Path, taken: set[str]) -> list[Window]:
    found = []
    for sl in ("codex", "claude"):
        for unit_file in sorted(
            glob.glob(str(measure / f"{sl}1" / "units" / "*.json"))
        ):
            unit = json.loads(Path(unit_file).read_text(encoding="utf-8"))
            if unit.get("status") != "done" or not unit.get("copy"):
                continue
            copy = Path(unit["copy"])
            sessions = copy / JOURNAL / "sessions"
            if not sessions.is_dir():
                continue
            for sdir in sorted(sessions.iterdir()):
                if sdir.name in taken:
                    continue
                rows = read_rows(sdir / "reviews.jsonl")
                by_id: dict[str, list[dict[str, Any]]] = {}
                for row in rows:
                    by_id.setdefault(row["review_id"], []).append(row)
                for rid, group in by_id.items():
                    if all(
                        r.get("outcome") == "ok"
                        and r.get("model_called")
                        and r.get("request_saved")
                        and r.get("findings") == 0
                        for r in group
                    ):
                        found.append(Window(sl, copy, sdir, rid, []))
    return found


# -- full copy ---------------------------------------------------------------


def request_file(sdir: Path, rid: str) -> Path | None:
    files = sorted((sdir / "requests").glob(rid + ".*.txt"))
    return files[0] if files else None


def build_copy(w: Window, out: Path) -> dict[str, Any]:
    """Clone, check out the window's HEAD, restore files; verify the window."""
    rows = read_rows(w.sdir / "reviews.jsonl")
    target = next(r for r in rows if r["review_id"] == w.review_id)
    copy_row = target["copies"][0]
    top = copy_row["top"]
    head = copy_row.get("head") or copy_row["base"]
    dst = out / "copies" / w.stem
    if dst.exists():
        remove(dst)
    git(out, "clone", "-q", "--no-checkout", str(w.copy), str(dst))
    if git(dst, "checkout", "-q", head, check=False).returncode:
        return {"ok": False, "why": "head missing"}

    seen: set[str] = set()
    earlier = []
    for row in sorted(rows, key=lambda r: r.get("trigger_ts") or 0):
        if (
            row["review_id"] in seen
            or (row.get("trigger_ts") or 0) > target["trigger_ts"]
        ):
            continue
        seen.add(row["review_id"])
        path = request_file(w.sdir, row["review_id"])
        cps = row.get("copies") or []
        if path is None or not cps:
            continue
        earlier.append((row, cps[0], path))
    latest: dict[str, tuple[dict[str, Any], Block]] = {}
    for _row, cp, path in earlier:
        text = path.read_text(encoding="utf-8")
        for rel, block in blocks_of(text, top).items():
            latest[rel] = (cp, block)

    window_text = request_file(w.sdir, w.review_id)
    assert window_text is not None
    own = set(blocks_of(window_text.read_text(encoding="utf-8"), top))
    restored = skipped = failed = 0
    for rel, (cp, block) in latest.items():
        if (cp.get("head") or cp["base"]) != head:
            skipped += 1  # a commit came in between: HEAD's version stands
            continue
        target_path = dst / rel
        if block.deleted:
            if target_path.exists():
                target_path.unlink()
            restored += rel not in own
            continue
        base = b""
        if not block.new:
            shown = git(dst, "show", f"{cp['base']}:{rel}", check=False)
            if shown.returncode:
                failed += 1
                continue
            base = shown.stdout
        data = apply(block, base)
        if data is None or b"[redacted" in data:
            # The saved request's redaction changed code: the state is lost.
            failed += 1
            continue
        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_bytes(data)
        restored += rel not in own

    checked = verified = 0
    for path, fp in (target.get("fingerprints") or {}).items():
        try:
            rel = Path(path).relative_to(Path(top)).as_posix()
        except ValueError:
            continue
        checked += 1
        local = dst / rel
        if fp is None:
            verified += not local.exists()
        elif local.is_file() and fingerprints_match(local.read_bytes(), fp):
            verified += 1
    return {
        "ok": checked > 0 and verified == checked and failed == 0,
        "why": "" if verified == checked else f"verified {verified} of {checked}",
        "rule": target.get("trigger_rule"),
        "top": top,
        "window_files": checked,
        "restored_from_earlier": restored,
        "kept_from_head": skipped,
        "restore_failed": failed,
    }


def the_profile() -> reviewers.Reviewer:
    home = Path(tempfile.mkdtemp())
    agents = home / "p" / ".claude" / "agents"
    agents.mkdir(parents=True)
    (agents / "live-agent-review.md").write_text(profile_text(), encoding="utf-8")
    found, warnings = reviewers.load_with_warnings(home / "p", home=home)
    assert not warnings, warnings
    return found[0]


def requests_for(w: Window, rule: str, profile: reviewers.Reviewer) -> dict[str, str]:
    path = request_file(w.sdir, w.review_id)
    assert path is not None
    old = path.read_text(encoding="utf-8")
    readable = [
        Path(line[2:])
        for line in part(old, CHANGED, "\n## Already").splitlines()
        if line.startswith("- ")
    ]
    pieces = {
        "goal": part(old, "## Task goal (user requests, oldest first)\n", "\n\n## "),
        "rule": rule,
        "events_text": part(
            old, "## Journal events of the window, one JSON per line\n", "\n\n## "
        ),
        "diff": part(old, DIFF, "\n" + CHANGED).rstrip("\n"),
        "outside": [],
        "readable": readable,
        "reported": old.split("## Already reported (do not repeat)\n", 1)[1].rstrip(),
    }
    return {
        "builtin": review.build_request(**pieces, reviewer=None),
        "profile": review.build_request(**pieces, reviewer=profile),
    }


def main() -> None:
    measure, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(SEED)
    profile = the_profile()
    known = known_windows(measure)
    rng.shuffle(known)
    picked: list[tuple[Window, dict[str, Any]]] = []
    sessions: set[str] = set()
    replaced = 0

    def take(pool: list[Window], quota: dict[str, int]) -> None:
        nonlocal replaced
        left = dict(quota)
        for w in pool:
            if left.get(w.slice, 0) <= 0 or w.sdir.name in sessions:
                continue
            if request_file(w.sdir, w.review_id) is None:
                continue
            info = build_copy(w, out)
            print(w.slice, w.stem, json.dumps(info), flush=True)
            if not info["ok"]:
                replaced += 1
                remove(out / "copies" / w.stem)
                continue
            picked.append((w, info))
            sessions.add(w.sdir.name)
            left[w.slice] -= 1

    take(known, KNOWN_PER_SLICE)
    clean = clean_windows(measure, sessions)
    rng.shuffle(clean)
    take(clean, CLEAN_PER_SLICE)

    meta, known_out = [], {}
    for w, info in picked:
        for name, text in requests_for(w, info["rule"], profile).items():
            (out / f"{w.stem}.{name}.txt").write_text(text, encoding="utf-8")
        meta.append(
            {
                "unit": w.copy.name,
                "review": w.review_id[:8],
                "slice": w.slice,
                "kind": "known" if w.known else "clean",
                "known_defects": len(w.known),
                **info,
            }
        )
        known_out[w.stem] = w.known
    (out / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    (out / "known.json").write_text(
        json.dumps(known_out, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    print(json.dumps({"picked": len(picked), "replaced": replaced}))


if __name__ == "__main__":
    main()
