"""The code graph of one working copy: kept fresh, read without the library.

Source: code-review-graph (Tree-sitter, SQLite), pinned in `pyproject.toml`.
Invariants:
- nothing is written into the working copy or its `.live-agent-review/`: the graph
  lives in the user's cache (`cache_root()`, one folder per working copy, named
  by a hash of its path) and the library is always run with `CRG_DATA_DIR`
  pointing there; `code-review-graph install` (which writes `.gitignore`,
  `.mcp.json`, `CLAUDE.md` and git hooks) is never called;
- the graph holds structure only (names, paths, line ranges, signatures,
  docstrings), never function bodies: code is read from the working copy when
  the context is built, at that moment;
- freshness: `refresh` runs `build` when the copy has no graph yet, else
  `update` (the library re-parses what differs from the last build: commits,
  staged, unstaged and untracked files). A refresh past its time limit is killed
  with its process tree and the graph counts as unavailable for this call;
- the database is read through `sqlite3` in read-only mode with the schema this
  version writes (`SCHEMA_VERSION`); another schema is `GraphUnavailableError`, not a
  guess.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import time
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

CACHE_ENV = "LIVE_AGENT_REVIEW_AGENT_CACHE"
CRG_ENV = (
    "LIVE_AGENT_REVIEW_AGENT_CRG"  # the code-review-graph executable, if not next to us
)
SCHEMA_VERSION = "15"
# Edges whose target the library resolved to one definition. Name-only matches
# (`UNRESOLVED`, `AMBIGUOUS`) are left out: they are the false edges of a graph
# built from syntax alone.
TRUSTED_TIERS = ("EXTRACTED", "INFERRED")
CODE_KINDS = ("Function", "Class", "Test")


class GraphUnavailableError(Exception):
    """No usable graph for this call; the message says why (no code in it)."""


def cache_root() -> Path:
    explicit = os.environ.get(CACHE_ENV)
    if explicit:
        return Path(explicit)
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "live-agent-review-profile"
    xdg = os.environ.get("XDG_CACHE_HOME")
    return (Path(xdg) if xdg else Path.home() / ".cache") / "live-agent-review-profile"


def copy_key(top: Path) -> str:
    norm = os.path.normcase(str(top.resolve()))
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:16]


def data_dir(top: Path) -> Path:
    return cache_root() / "graphs" / copy_key(top)


def _crg_binary() -> str:
    explicit = os.environ.get(CRG_ENV)
    if explicit:
        return explicit
    here = Path(sys.executable).parent
    for name in ("code-review-graph.exe", "code-review-graph"):
        if (here / name).is_file():
            return str(here / name)
    return "code-review-graph"


def _kill_tree(proc: subprocess.Popen[bytes]) -> None:
    if sys.platform == "win32":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
            capture_output=True,
            check=False,
        )
    else:
        import signal

        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            pass
    try:
        proc.kill()
    except OSError:
        pass


READY = "ready.json"
BUILDING = "building.json"
FAILED = "failed.json"
# A build marker older than this is taken for a dead build and started again.
BUILD_STALE_SECONDS = 30 * 60
# After a failed build, no new one starts for this long.
FAILED_PAUSE_SECONDS = 10 * 60
BUILD_TIMEOUT_SECONDS = 30 * 60


def _flags() -> dict[str, object]:
    if sys.platform == "win32":
        # CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP; not DETACHED_PROCESS: the
        # venv launcher would then open a console window.
        return {"creationflags": 0x08000000 | 0x00000200}
    return {"start_new_session": True}


def _run_crg(command: str, top: Path, timeout: float) -> None:
    folder = data_dir(top)
    argv = [_crg_binary(), command, "--repo", str(top), "-q", "--skip-flows"]
    env = {**os.environ, "CRG_DATA_DIR": str(folder), "GIT_OPTIONAL_LOCKS": "0"}
    try:
        proc = subprocess.Popen(
            argv,
            cwd=top,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            **_flags(),  # type: ignore[call-overload]
        )
    except OSError as exc:
        raise GraphUnavailableError(f"code-review-graph did not start: {exc}") from None
    try:
        proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_tree(proc)
        proc.communicate()
        reason = f"graph {command} ran past {timeout:.0f} s"
        raise GraphUnavailableError(reason) from None
    if proc.returncode != 0:
        # The library's stderr may name code; only the exit code goes on.
        raise GraphUnavailableError(f"graph {command} exit {proc.returncode}")


def _age(path: Path) -> float | None:
    try:
        return time.time() - path.stat().st_mtime
    except OSError:
        return None


def build_now(top: Path, timeout: float = BUILD_TIMEOUT_SECONDS) -> None:
    """Full build in the foreground; marks the graph ready on success."""
    folder = data_dir(top)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "copy.json").write_text(
        json.dumps({"top": str(top.resolve())}), encoding="utf-8"
    )
    (folder / READY).unlink(missing_ok=True)
    (folder / BUILDING).write_text(json.dumps({"pid": os.getpid()}), encoding="utf-8")
    try:
        _run_crg("build", top, timeout)
    except GraphUnavailableError:
        (folder / FAILED).write_text("{}", encoding="utf-8")
        raise
    finally:
        (folder / BUILDING).unlink(missing_ok=True)
    (folder / FAILED).unlink(missing_ok=True)
    (folder / READY).write_text("{}", encoding="utf-8")


def _start_build(top: Path) -> None:
    folder = data_dir(top)
    folder.mkdir(parents=True, exist_ok=True)
    # Written before the start, so a second review in the meantime waits.
    (folder / BUILDING).write_text("{}", encoding="utf-8")
    try:
        subprocess.Popen(
            [sys.executable, "-m", "live_agent_review_profile.warm", str(top)],
            cwd=folder,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            **_flags(),  # type: ignore[call-overload]
        )
    except OSError as exc:
        (folder / BUILDING).unlink(missing_ok=True)
        raise GraphUnavailableError(f"graph build did not start: {exc}") from None


def refresh(top: Path, timeout: float) -> str:
    """Make the graph of `top` current; returns `update`.

    A copy without a ready graph gets a full build started in the background
    (it outlives this call) and this call raises `GraphUnavailableError`: the
    first review of a copy goes without the section, the next ones have it."""
    folder = data_dir(top)
    if not (folder / READY).is_file():
        building = _age(folder / BUILDING)
        if building is not None and building < BUILD_STALE_SECONDS:
            raise GraphUnavailableError("graph is being built")
        failed = _age(folder / FAILED)
        if failed is not None and failed < FAILED_PAUSE_SECONDS:
            raise GraphUnavailableError("graph build failed recently")
        _start_build(top)
        raise GraphUnavailableError("graph build started")
    if timeout <= 0:
        raise GraphUnavailableError("no time left for the graph")
    _run_crg("update", top, timeout)
    return "update"


@dataclass(frozen=True)
class Node:
    kind: str
    name: str
    qualified: str
    file: str  # the path as the graph stores it
    start: int
    end: int
    signature: str
    is_test: bool


@dataclass(frozen=True)
class Edge:
    kind: str
    source: str
    target: str
    file: str
    line: int


_NODE_COLUMNS = (
    "kind, name, qualified_name, file_path, line_start, line_end, "
    "coalesce(signature, ''), coalesce(is_test, 0)"
)


def _node(row: tuple[object, ...]) -> Node:
    return Node(
        kind=str(row[0]),
        name=str(row[1]),
        qualified=str(row[2]),
        file=str(row[3]),
        start=int(row[4] or 0),  # type: ignore[call-overload]
        end=int(row[5] or 0),  # type: ignore[call-overload]
        signature=str(row[6]),
        is_test=bool(row[7]),
    )


def norm(path: str | Path) -> str:
    return os.path.normcase(os.path.normpath(str(path)))


class GraphDB:
    """Read-only queries over one graph.db."""

    def __init__(self, top: Path) -> None:
        path = data_dir(top) / "graph.db"
        if not path.is_file():
            raise GraphUnavailableError("no graph for this working copy")
        try:
            self._db = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)
            version = self._db.execute(
                "select value from metadata where key = 'schema_version'"
            ).fetchone()
        except sqlite3.Error as exc:
            reason = f"graph unreadable: {type(exc).__name__}"
            raise GraphUnavailableError(reason) from None
        if not version or str(version[0]) != SCHEMA_VERSION:
            self._db.close()
            found = version[0] if version else None
            raise GraphUnavailableError(f"graph schema {found} unknown")
        self._files = {
            norm(str(row[0])): str(row[0])
            for row in self._db.execute(
                "select distinct file_path from nodes where kind = 'File'"
            )
        }

    def close(self) -> None:
        self._db.close()

    def graph_path(self, path: Path) -> str | None:
        """The graph's own spelling of a file path, or None if not in the graph."""
        return self._files.get(norm(path.resolve()))

    def nodes_in(self, graph_file: str) -> list[Node]:
        rows = self._db.execute(
            f"select {_NODE_COLUMNS} from nodes where file_path = ? "
            f"and kind in ({','.join('?' * len(CODE_KINDS))}) order by line_start",
            (graph_file, *CODE_KINDS),
        )
        return [_node(r) for r in rows]

    def node(self, qualified: str) -> Node | None:
        row = self._db.execute(
            f"select {_NODE_COLUMNS} from nodes where qualified_name = ?",
            (qualified,),
        ).fetchone()
        return _node(row) if row else None

    def _edges(self, sql: str, args: Iterable[object]) -> list[Edge]:
        return [
            Edge(str(r[0]), str(r[1]), str(r[2]), str(r[3]), int(r[4] or 0))
            for r in self._db.execute(sql, tuple(args))
        ]

    def callers(self, qualified: str) -> list[Edge]:
        """Resolved calls and references to `qualified`, by file and line."""
        return self._edges(
            "select kind, source_qualified, target_qualified, file_path, line "
            "from edges where target_qualified = ? and kind in ('CALLS', "
            f"'REFERENCES') and confidence_tier in {TRUSTED_TIERS!r} "
            "order by file_path, line",
            (qualified,),
        )

    def tests(self, qualified: str) -> list[Edge]:
        """Tests that call `qualified` (resolved), by file and line."""
        return self._edges(
            "select kind, source_qualified, target_qualified, file_path, line "
            "from edges where source_qualified = ? and kind = 'TESTED_BY' "
            f"and confidence_tier in {TRUSTED_TIERS!r} order by file_path, line",
            (qualified,),
        )

    def importers(self, graph_file: str) -> list[str]:
        """Files whose imports resolve to `graph_file` (the graph's spelling)."""
        stem = graph_file.rsplit(".", 1)[0]
        rows = self._db.execute(
            "select distinct file_path from edges where kind = 'IMPORTS_FROM' "
            "and (target_qualified = ? or target_qualified = ?) and file_path != ? "
            "order by file_path",
            (graph_file, stem, graph_file),
        )
        return [str(r[0]) for r in rows]
