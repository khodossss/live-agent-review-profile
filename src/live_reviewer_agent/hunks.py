"""Changed line ranges of a unified diff, on the new side of each file.

Two sources give the same shape: the diff `git diff -U0` prints for the files of
one working copy, and the diff section of a live-reviewer request
(`review.build_request`: `### Working copy <top>` lines, each followed by
`diff --git` blocks). A pure deletion (`+c,0`) is the point `c`: the line after
which the lines went, so the symbol that held them is still found. A new file
is changed in full: its range is open-ended (`WHOLE`).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

WHOLE = 10**9  # end of an open-ended range: "to the end of the file"

_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")
_DIFF_GIT = re.compile(r"^diff --git a/(.+?) b/(.+)$")
_COPY = "### Working copy "
_DIFF_SECTION = "## Diff of the changed files (per working copy)"


@dataclass
class FileChange:
    """The changed ranges of one file, path relative to its working copy."""

    path: str
    ranges: list[tuple[int, int]] = field(default_factory=list)
    new: bool = False

    def whole(self) -> None:
        self.new = True
        self.ranges = [(1, WHOLE)]


def parse_diff(text: str) -> dict[str, FileChange]:
    """Changed files of a unified diff, by path (`b/` side, posix)."""
    files: dict[str, FileChange] = {}
    current: FileChange | None = None
    for line in text.splitlines():
        head = _DIFF_GIT.match(line)
        if head:
            current = files.setdefault(head.group(2), FileChange(head.group(2)))
            continue
        if current is None:
            continue
        if line.startswith("new file mode") or line == "--- /dev/null":
            current.whole()
            continue
        if line == "+++ /dev/null":
            # Deleted: nothing of it is left on the new side.
            files.pop(current.path, None)
            current = None
            continue
        hunk = _HUNK.match(line)
        if hunk and not current.new:
            start = int(hunk.group(1))
            count = int(hunk.group(2)) if hunk.group(2) is not None else 1
            end = start + count - 1 if count else start
            current.ranges.append((max(start, 1), max(end, start, 1)))
    return files


def parse_request(request: str) -> dict[str, dict[str, FileChange]]:
    """Working copy -> changed files, from the diff section of a live-reviewer request.

    Only the diff section is read: from its header to the next `## ` header.
    A request without one gives nothing."""
    start = request.find(_DIFF_SECTION)
    if start < 0:
        return {}
    body = request[start + len(_DIFF_SECTION) :]
    copies: dict[str, dict[str, FileChange]] = {}
    top: str | None = None
    chunk: list[str] = []

    def flush() -> None:
        if top is not None and chunk:
            found = parse_diff("\n".join(chunk))
            copies.setdefault(top, {}).update(found)

    for line in body.splitlines():
        if line.startswith("## "):
            break
        if line.startswith(_COPY):
            flush()
            top, chunk = line[len(_COPY) :].strip(), []
            continue
        chunk.append(line)
    flush()
    return {k: v for k, v in copies.items() if v}
