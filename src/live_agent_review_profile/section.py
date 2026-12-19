"""From the changed files of a review to the text of the `Affected code` section.

Input (`CopyInput`): per working copy its top folder, the changed files and the
base commit of the review's diff (None: every file counts as new), or the
changed ranges already parsed from a diff. Output (`Result`): the section text
('' when no changed symbol is in the graph), an outcome and counts.

Outcomes: `ok` (section built, maybe empty); `degraded` (the graph of at least
one copy was not ready in time or failed: the section says so in one line, and
holds what the other copies gave). Time: one deadline for the whole call; the
refresh of a copy's graph gets what is left minus `QUERY_RESERVE` seconds.
"""

from __future__ import annotations

import os
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

from live_agent_review_profile import graph
from live_agent_review_profile.context import (
    DEFAULT_BUDGET,
    HEADER,
    INTRO,
    MAX_BUDGET,
    Stats,
    build_copy,
)
from live_agent_review_profile.hunks import FileChange, parse_diff

DEFAULT_DEADLINE = 20.0
QUERY_RESERVE = 2.0


@dataclass
class CopyInput:
    top: Path
    files: list[Path] = field(default_factory=list)
    base: str | None = None
    # Already parsed (e.g. from a relay request); when set, `files` and `base`
    # are not used.
    changes: dict[str, FileChange] | None = None


@dataclass
class Result:
    text: str
    outcome: str  # ok | degraded
    stats: Stats
    seconds: float
    notes: list[str] = field(default_factory=list)


def _git(args: list[str], top: Path, timeout: float) -> str | None:
    try:
        done = subprocess.run(
            ["git", "--literal-pathspecs", "-c", "core.quotepath=off", *args],
            cwd=top,
            capture_output=True,
            env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"},
            stdin=subprocess.DEVNULL,
            timeout=max(1.0, timeout),
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    return done.stdout.decode("utf-8", "replace")


def changes_of(copy: CopyInput, timeout: float) -> dict[str, FileChange]:
    """Changed ranges of the copy's files against its base (read-only git)."""
    if copy.changes is not None:
        return copy.changes
    top = copy.top.resolve()
    rels: list[str] = []
    for file in copy.files:
        try:
            rels.append(file.resolve().relative_to(top).as_posix())
        except ValueError:
            continue
    if not rels:
        return {}
    found: dict[str, FileChange] = {}
    if copy.base:
        diff = _git(
            [
                "diff",
                "-U0",
                "--no-color",
                "--no-ext-diff",
                "--no-textconv",
                copy.base,
                "--",
                *rels,
            ],
            top,
            timeout,
        )
        found = parse_diff(diff or "")
    for rel in rels:
        if rel not in found and (top / rel).is_file():
            # Untracked, or no base: the whole file is new to the review.
            if (
                copy.base
                and _git(["cat-file", "-e", f"{copy.base}:{rel}"], top, timeout)
                is not None
            ):
                continue  # known at the base and unchanged
            change = FileChange(rel)
            change.whole()
            found[rel] = change
    return found


def build(
    copies: list[CopyInput],
    *,
    budget: int = DEFAULT_BUDGET,
    deadline: float = DEFAULT_DEADLINE,
) -> Result:
    started = time.monotonic()
    end = started + deadline
    budget = max(0, min(budget, MAX_BUDGET))
    stats = Stats()
    parts: list[str] = []
    notes: list[str] = []
    multi = len(copies) > 1
    for copy in copies:
        top = copy.top
        try:
            files = changes_of(copy, end - time.monotonic())
            if not files:
                continue
            graph.refresh(top, end - time.monotonic() - QUERY_RESERVE)
            db = graph.GraphDB(top)
        except graph.GraphUnavailableError as exc:
            notes.append(f"{top.name}: {exc}")
            continue
        try:
            left = budget - sum(len(p) for p in parts)
            text = build_copy(db, top, files, left, stats)
        finally:
            db.close()
        if text:
            parts.append((f"#### Working copy {top}\n" if multi else "") + text)
    body = "".join(parts)
    outcome = "degraded" if notes else "ok"
    if not body and not notes:
        return Result("", outcome, stats, time.monotonic() - started, notes)
    tail = ""
    if stats.omitted:
        tail += f"\n[{stats.omitted} more items left out to keep this section short]\n"
    if notes:
        tail += "\n[code graph not available for: " + "; ".join(notes) + "]\n"
    text = f"{HEADER}\n{INTRO}\n\n{body}{tail}"
    return Result(text, outcome, stats, time.monotonic() - started, notes)
