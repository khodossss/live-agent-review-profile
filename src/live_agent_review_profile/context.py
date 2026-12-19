"""The `Affected code` section of a review request, built from the code graph.

The section is selective: a review in the middle of a turn pays for every
character, so the section names only the changed symbols that can break code
outside the diff. A changed symbol is risky when the diff touches its
declaration (`declaration_lines`: the signature, an `export`, decorators on the
first line) and at least one caller that is not a test calls it from outside
the diff. With no risky symbol the section is empty and the request goes
without it.

For each risky symbol, within `budget` characters:
1. its callers outside the diff that are not tests: the call line with `RADIUS`
   lines around it, under the first line of the function that calls (callers
   outside the changed files first);
2. the tests that call it, on one line: path, line and test name, no code;
3. the files that import a file with a risky symbol: paths only.
Callers are taken round-robin across the risky symbols, so that one widely used
symbol does not take the whole budget; what does not fit is counted.

A changed symbol is the innermost function, class or test whose lines overlap a
changed range of the diff (a method, not its whole class, when only the method
changed). Only edges the graph resolved to one definition are used (`graph`).
A change inside a body only (the signature kept) gets no section: callers see
the same contract.

Never quoted: files whose name looks like a secrets file (the same patterns as
live-agent-review's `capture.is_secret_file`) and files git ignores. Code is read from
the working copy at this moment; nothing is written anywhere.
"""

from __future__ import annotations

import fnmatch
import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from live_agent_review_profile.graph import Edge, GraphDB, Node, norm
from live_agent_review_profile.hunks import FileChange

DEFAULT_BUDGET = 24_000
MAX_BUDGET = 60_000
RADIUS = 3
MAX_CALLERS_PER_SYMBOL = 8
MAX_TESTS_PER_SYMBOL = 6
MAX_LINE_CHARS = 200
HEADER = "## Affected code (code graph)"
INTRO = (
    "The diff changes the declaration (signature or export) of the symbols below, "
    "and code outside the diff calls them: here are those callers, the tests that "
    "call them and the files that import them. It comes from a code graph of the "
    "working copy and is read from disk now. Use it to judge whether the change "
    "breaks a caller; do not review this code for its own sake."
)
MAX_DECLARATION_LINES = 12

_SECRET_PATTERNS = (
    ".env",
    ".env.*",
    "*.env",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
    "id_rsa*",
    "id_dsa*",
    "id_ecdsa*",
    "id_ed25519*",
    "credentials*",
    "secrets*",
    ".netrc",
)
_NOT_SECRET = frozenset({".env.example", ".env.sample", ".env.template"})
_SECRET_RE = re.compile("|".join(fnmatch.translate(p) for p in _SECRET_PATTERNS))


def is_secret_file(name: str) -> bool:
    name = name.lower()
    if not name or name in _NOT_SECRET:
        return False
    return _SECRET_RE.match(name) is not None


@dataclass
class Stats:
    changed: int = 0  # changed symbols found in the graph
    symbols: int = 0  # risky ones, shown in the section
    callers: int = 0
    tests: int = 0
    importers: int = 0
    omitted: int = 0
    unknown_files: int = 0


@dataclass
class _Symbol:
    node: Node
    rel: str
    callers: list[Edge] = field(default_factory=list)
    tests: list[Edge] = field(default_factory=list)


def _innermost(nodes: list[Node], start: int, end: int) -> list[Node]:
    hit = [n for n in nodes if n.start <= end and start <= n.end]
    return [
        n
        for n in hit
        if not any(
            o is not n
            and n.start <= o.start
            and o.end <= n.end
            and (o.start, o.end) != (n.start, n.end)
            for o in hit
        )
    ]


def changed_symbols(
    db: GraphDB, top: Path, files: dict[str, FileChange]
) -> list[tuple[Node, str]]:
    """(node, path relative to `top`) of each changed symbol, in diff order."""
    seen: set[str] = set()
    found: list[tuple[Node, str]] = []
    for rel, change in files.items():
        graph_file = db.graph_path(top / rel)
        if graph_file is None:
            continue
        nodes = db.nodes_in(graph_file)
        for start, end in change.ranges:
            for node in _innermost(nodes, start, end):
                if node.qualified not in seen:
                    seen.add(node.qualified)
                    found.append((node, rel))
    return found


class _Reader:
    """File lines from disk, cached; refuses secret and ignored files."""

    def __init__(self, top: Path) -> None:
        self.top = top
        self._lines: dict[str, list[str] | None] = {}
        self._ignored: set[str] = set()
        self._checked: set[str] = set()

    def allowed(self, rel: str, all_rels: list[str]) -> bool:
        """Not a secrets file and not ignored by git; `all_rels` are checked
        with it in one git call."""
        if is_secret_file(rel.rsplit("/", 1)[-1]):
            return False
        if rel not in self._checked:
            batch = sorted({rel, *(r for r in all_rels if r not in self._checked)})
            self._ignored |= _ignored(self.top, batch)
            self._checked.update(batch)
        return rel not in self._ignored

    def lines(self, rel: str) -> list[str] | None:
        if rel not in self._lines:
            try:
                data = (self.top / rel).read_bytes()
            except OSError:
                data = None
            if data is None or b"\0" in data[:8000]:
                self._lines[rel] = None
            else:
                self._lines[rel] = data.decode("utf-8", "replace").splitlines()
        return self._lines[rel]


def _ignored(top: Path, rels: list[str]) -> set[str]:
    if not rels:
        return set()
    try:
        done = subprocess.run(
            ["git", "check-ignore", "-z", "--stdin"],
            cwd=top,
            input="".join(f"{r}\0" for r in rels).encode("utf-8"),
            capture_output=True,
            env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"},
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return set(rels)  # cannot tell: quote nothing of them
    if done.returncode not in (0, 1):
        return set(rels)
    return {p for p in done.stdout.decode("utf-8", "replace").split("\0") if p}


def _rel(top: Path, graph_file: str) -> str | None:
    try:
        return Path(graph_file).resolve().relative_to(top.resolve()).as_posix()
    except ValueError:
        return None


def _in_change(files: dict[str, FileChange], rel: str, line: int) -> bool:
    change = files.get(rel)
    return change is not None and any(a <= line <= b for a, b in change.ranges)


def _snippet(lines: list[str], line: int) -> str:
    first = max(1, line - RADIUS)
    last = min(len(lines), line + RADIUS)
    width = len(str(last))
    return "\n".join(
        f"{n:>{width}}| {lines[n - 1][:MAX_LINE_CHARS]}" for n in range(first, last + 1)
    )


def _short(qualified: str) -> str:
    return qualified.rsplit("::", 1)[-1]


def declaration_lines(lines: list[str] | None, node: Node) -> tuple[int, int]:
    """First and last line of `node`'s declaration: from its first line to the
    line that opens the body (`{`, a trailing `:` or `=>`), at most
    `MAX_DECLARATION_LINES`, never past the node."""
    last_allowed = min(node.end, node.start + MAX_DECLARATION_LINES - 1)
    if not lines:
        return node.start, node.start
    for n in range(node.start, min(last_allowed, len(lines)) + 1):
        text = lines[n - 1].rstrip()
        if "{" in text or text.endswith(":") or text.endswith("=>"):
            return node.start, n
    return node.start, node.start


def _declaration_changed(
    files: dict[str, FileChange], rel: str, span: tuple[int, int]
) -> bool:
    change = files.get(rel)
    if change is None:
        return False
    first, last = span
    return any(a <= last and first <= b for a, b in change.ranges)


def build_copy(
    db: GraphDB, top: Path, files: dict[str, FileChange], budget: int, stats: Stats
) -> str:
    """The part of the section for one working copy; '' when no changed symbol
    is risky (see the module docstring)."""
    reader = _Reader(top)
    changed_norm = {norm(top / rel) for rel in files}
    symbols: list[_Symbol] = []
    for node, rel in changed_symbols(db, top, files):
        stats.changed += 1
        if not _declaration_changed(
            files, rel, declaration_lines(reader.lines(rel), node)
        ):
            continue
        sym = _Symbol(node, rel)
        tests: list[Edge] = list(db.tests(node.qualified))
        outside: list[Edge] = []
        for edge in db.callers(node.qualified):
            caller_rel = _rel(top, edge.file)
            if caller_rel is None or _in_change(files, caller_rel, edge.line):
                continue
            if is_test_path(caller_rel):
                tests.append(edge)
            else:
                outside.append(edge)
        if not outside:
            continue
        # Calls before type references, callers outside the changed files first.
        sym.callers = sorted(
            outside,
            key=lambda e: (
                e.kind != "CALLS",
                norm(Path(e.file).resolve()) in changed_norm,
                e.file,
                e.line,
            ),
        )
        seen_tests: set[tuple[str, int]] = set()
        for edge in tests:
            if (edge.file, edge.line) not in seen_tests:
                seen_tests.add((edge.file, edge.line))
                sym.tests.append(edge)
        symbols.append(sym)
    stats.symbols += len(symbols)
    if not symbols:
        return ""
    candidate_rels = sorted(
        {r for s in symbols for e in s.callers if (r := _rel(top, e.file))}
        | {r for s in symbols for e in s.tests if (r := _rel(top, e.file))}
    )

    blocks: dict[int, list[str]] = {}
    used = 0

    def first_line(rel: str | None, node: Node) -> str:
        lines = (
            reader.lines(rel) if rel and reader.allowed(rel, candidate_rels) else None
        )
        if lines and 1 <= node.start <= len(lines):
            return lines[node.start - 1].strip()[:MAX_LINE_CHARS]
        return node.name

    def head(i: int) -> str:
        sym = symbols[i]
        node = sym.node
        return (
            f"### {sym.rel}:{node.start}-{node.end} `{node.name}` (changed)\n"
            f"`{first_line(sym.rel, node)}`\n"
        )

    def add(i: int, text: str) -> bool:
        """Charge `text` (and the symbol's head, the first time) to the budget."""
        nonlocal used
        cost = len(text) + (0 if i in blocks else len(head(i)))
        if used + cost > budget:
            stats.omitted += 1
            return False
        if i not in blocks:
            blocks[i] = [head(i)]
        blocks[i].append(text)
        used += cost
        return True

    # Round-robin over symbols: the k-th caller of every symbol before the k+1-th.
    for k in range(MAX_CALLERS_PER_SYMBOL):
        for i, sym in enumerate(symbols):
            if k >= len(sym.callers):
                continue
            edge = sym.callers[k]
            caller_rel = _rel(top, edge.file)
            if caller_rel is None or not reader.allowed(caller_rel, candidate_rels):
                continue
            lines = reader.lines(caller_rel)
            if not lines or edge.line < 1 or edge.line > len(lines):
                continue
            owner = db.node(edge.source)
            where = (
                f"`{first_line(caller_rel, owner)}`"
                if owner and owner.kind != "File"
                else "file scope"
            )
            code = _snippet(lines, edge.line)
            text = f"Caller {caller_rel}:{edge.line} in {where}\n```\n{code}\n```\n"
            if add(i, text):
                stats.callers += 1
    for i, sym in enumerate(symbols):
        stats.omitted += max(0, len(sym.callers) - MAX_CALLERS_PER_SYMBOL)
        stats.omitted += max(0, len(sym.tests) - MAX_TESTS_PER_SYMBOL)
        test_lines: list[str] = []
        for edge in sym.tests[:MAX_TESTS_PER_SYMBOL]:
            test_rel = _rel(top, edge.file)
            if test_rel is None or not reader.allowed(test_rel, candidate_rels):
                continue
            name = _short(edge.target if edge.kind == "TESTED_BY" else edge.source)
            test_lines.append(f"{test_rel}:{edge.line} `{name}`")
        if test_lines and add(i, "Tests that call it: " + "; ".join(test_lines) + "\n"):
            stats.tests += len(test_lines)
    parts = ["".join(blocks[i]) for i in sorted(blocks)]

    importer_lines: list[str] = []
    risky_files = {symbols[i].rel for i in blocks}
    for rel in files:
        if rel not in risky_files:
            continue
        graph_file = db.graph_path(top / rel)
        if graph_file is None:
            stats.unknown_files += 1
            continue
        for other in db.importers(graph_file):
            orel = _rel(top, other)
            if orel is None or orel in files or not reader.allowed(orel, []):
                continue
            mark = " (test)" if is_test_path(orel) else ""
            entry = f"- {orel}{mark} imports {rel}\n"
            if used + len(entry) > budget:
                stats.omitted += 1
                continue
            importer_lines.append(entry)
            used += len(entry)
            stats.importers += 1
    if importer_lines:
        importer_lines.sort(key=lambda e: " (test) " in e)  # code before tests
        parts.append(
            "### Files that import the changed files\n" + "".join(importer_lines)
        )
    return "\n".join(parts)


_TEST_NAME = re.compile(
    r"(^test_.*\.py$)|(_test\.(py|go)$)|(\.(test|spec)\.[cm]?[jt]sx?$)|(Tests?\.\w+$)"
)


def is_test_path(rel: str) -> bool:
    parts = rel.split("/")
    return bool(_TEST_NAME.search(parts[-1])) or any(
        p in ("test", "tests", "__tests__", "spec") for p in parts[:-1]
    )
