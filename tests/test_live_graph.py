"""Against the real code-review-graph: a small git repo, a change in it, the section."""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

import pytest

from live_agent_review_profile import graph, section


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=repo, capture_output=True, text=True, check=True
    ).stdout


def _state(repo: Path) -> tuple[str, list[tuple[str, int]]]:
    files = sorted(
        (str(p.relative_to(repo)), p.stat().st_mtime_ns)
        for p in repo.rglob("*")
        if ".git" not in p.parts
    )
    return _git(repo, "status", "--porcelain", "--ignored"), files


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv(graph.CACHE_ENV, str(tmp_path / "cache"))
    root = tmp_path / "work"
    (root / "tests").mkdir(parents=True)
    (root / "build").mkdir()
    (root / "lib.py").write_text(
        "def add(a, b):\n    return a + b\n\n\ndef unused():\n    return 1\n"
    )
    (root / "app.py").write_text(
        "from lib import add\n\n\ndef total(xs):\n    s = 0\n    for x in xs:\n"
        "        s = add(s, x)\n    return s\n"
    )
    (root / "secrets.py").write_text(
        "from lib import add\n\nTOKEN = add(1, 2)  # secret-looking file\n"
    )
    (root / "build" / "gen.py").write_text("from lib import add\n\nX = add(3, 4)\n")
    (root / ".gitignore").write_text("build/\n")
    (root / "tests" / "test_lib.py").write_text(
        "from lib import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n"
    )
    _git(root, "init", "-q", "-b", "master")
    _git(root, "add", "-A")
    _git(root, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "s")
    return root


def _wait_ready(top: Path, seconds: float = 180) -> None:
    end = time.time() + seconds
    while time.time() < end:
        if (graph.data_dir(top) / graph.READY).is_file():
            return
        time.sleep(1)
    raise AssertionError("graph not ready")


def test_section_names_callers_and_tests_and_writes_nothing(repo: Path) -> None:
    base = _git(repo, "rev-parse", "HEAD").strip()
    (repo / "lib.py").write_text(
        "def add(a, b, c=0):\n    return a + b + c\n\n\ndef unused():\n    return 1\n"
    )
    before = _state(repo)
    copy = section.CopyInput(repo, [repo / "lib.py"], base)

    first = section.build([copy], deadline=30)
    assert first.outcome == "degraded"
    assert "graph build started" in first.text
    _wait_ready(repo)

    second = section.build([copy], deadline=60)
    assert second.outcome == "ok", second.notes
    text = second.text
    assert "### lib.py:1-2 `add` (changed)" in text
    assert "Caller app.py:7" in text and "s = add(s, x)" in text
    assert "Tests that call it: tests/test_lib.py" in text
    assert "assert add(1, 2)" not in text  # tests are named, not quoted
    # Never quoted: a secrets-looking file and a file git ignores.
    assert "secrets.py" not in text and "TOKEN" not in text
    assert "gen.py" not in text
    # `unused` did not change and is not named as changed.
    assert "`unused` (changed)" not in text
    # Nothing written into the working copy (status, files and their times).
    assert _state(repo) == before
    assert not any(p.name.startswith(".code-review-graph") for p in repo.iterdir())


def test_untracked_new_file_counts_whole(repo: Path) -> None:
    base = _git(repo, "rev-parse", "HEAD").strip()
    (repo / "extra.py").write_text(
        "from lib import add\n\n\ndef twice(x):\n    return add(x, x)\n"
    )
    (repo / "user.py").write_text("from extra import twice\n\nY = twice(2)\n")
    graph.build_now(repo, timeout=180)
    out = section.build(
        [section.CopyInput(repo, [repo / "extra.py"], base)], deadline=60
    )
    assert out.outcome == "ok", out.notes
    assert "### extra.py:4-5 `twice` (changed)" in out.text
    assert "Caller user.py:3" in out.text


def test_budget_is_kept(repo: Path) -> None:
    base = _git(repo, "rev-parse", "HEAD").strip()
    (repo / "lib.py").write_text("def add(a, b, c=0):\n    return b + a + c\n")
    graph.build_now(repo, timeout=180)
    out = section.build(
        [section.CopyInput(repo, [repo / "lib.py"], base)], budget=200, deadline=60
    )
    body = out.text.split("\n\n", 1)[1] if out.text else ""
    assert len(body) <= 200 + 120  # the tail line about left-out items
    assert out.stats.omitted > 0


@pytest.mark.skipif(os.name != "nt", reason="path case only matters on Windows")
def test_path_case_does_not_matter(repo: Path) -> None:
    base = _git(repo, "rev-parse", "HEAD").strip()
    (repo / "lib.py").write_text("def add(a, b, c=0):\n    return b + a + c\n")
    graph.build_now(repo, timeout=180)
    upper = Path(str(repo).upper())
    out = section.build(
        [section.CopyInput(upper, [upper / "LIB.PY"], base)], deadline=60
    )
    assert "Caller app.py:7" in out.text


def test_body_change_gets_no_section(repo: Path) -> None:
    """The signature kept: callers see the same contract, no section."""
    base = _git(repo, "rev-parse", "HEAD").strip()
    (repo / "lib.py").write_text(
        "def add(a, b):\n    return b + a\n\n\ndef unused():\n    return 1\n"
    )
    graph.build_now(repo, timeout=180)
    out = section.build([section.CopyInput(repo, [repo / "lib.py"], base)], deadline=60)
    assert out.outcome == "ok", out.notes
    assert out.text == ""
    assert out.stats.changed >= 1 and out.stats.symbols == 0


def test_only_test_callers_get_no_section(repo: Path) -> None:
    """A changed signature whose only callers outside the diff are tests."""
    base = _git(repo, "rev-parse", "HEAD").strip()
    (repo / "lib.py").write_text(
        "def add(a, b):\n    return a + b\n\n\ndef unused(k=1):\n    return k\n"
    )
    (repo / "tests" / "test_unused.py").write_text(
        "from lib import unused\n\n\ndef test_unused():\n    assert unused() == 1\n"
    )
    graph.build_now(repo, timeout=180)
    out = section.build([section.CopyInput(repo, [repo / "lib.py"], base)], deadline=60)
    assert out.text == ""
