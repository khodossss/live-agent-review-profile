"""The profile against the relay it is written for (live-agent-review, a dev
dependency pinned in pyproject.toml): parsed by the relay's own code, with
no warning and no field the user is not told about."""

import importlib.metadata
import os
import shutil
import subprocess
import sys
from pathlib import Path

from live_agent_review import reviewers

from live_agent_review_profile.cli import profile_text

TESTED_WITH = "0.1.0"  # README names it; change both together


def _project(tmp_path: Path) -> Path:
    agents = tmp_path / "work" / ".claude" / "agents"
    agents.mkdir(parents=True)
    (agents / "live-agent-review.md").write_text(profile_text(), encoding="utf-8")
    return tmp_path / "work"


def test_relay_version_is_the_tested_one() -> None:
    assert importlib.metadata.version("live-agent-review") == TESTED_WITH


def test_relay_parses_the_profile(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    found, warnings = reviewers.load_with_warnings(_project(tmp_path), home=home)
    assert warnings == []
    assert [r.name for r in found] == ["live-agent-review"]
    reviewer = found[0]
    assert reviewer.source == "project"
    assert reviewer.model is None  # the user's or the relay's choice
    assert reviewer.skills == ()
    # Not applied by the relay and printed by `live-agent-review reviewers`.
    assert set(reviewer.ignored) == {"description", "tools"}
    printed = "\n".join(reviewers.describe(found))
    assert "not applied by the relay: description, tools" in printed
    assert reviewer.instructions.startswith("You review a coding agent's work")
    assert len(reviewer.instructions) <= reviewers.MAX_INSTRUCTIONS_CHARS


def test_reviewers_command_shows_it(tmp_path: Path) -> None:
    work = _project(tmp_path)
    git = shutil.which("git")
    assert git
    subprocess.run([git, "init", "-q"], cwd=work, check=True)
    home = tmp_path / "home"
    home.mkdir()
    env = {**os.environ, "HOME": str(home), "USERPROFILE": str(home)}
    done = subprocess.run(
        [sys.executable, "-m", "live_agent_review.cli", "reviewers"],
        cwd=work,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert "live-agent-review" in done.stdout
    assert "warning" not in done.stderr.lower()
