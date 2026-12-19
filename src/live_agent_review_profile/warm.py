"""Background full build of one working copy's graph.

Usage: `python -m live_agent_review_profile.warm <top>`.

Started detached by `graph.refresh` when a copy has no ready graph; writes only
into the copy's cache folder (`graph.data_dir`)."""

from __future__ import annotations

import sys
from pathlib import Path

from live_agent_review_profile.graph import GraphUnavailableError, build_now


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        return 2
    try:
        build_now(Path(argv[0]))
    except GraphUnavailableError:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
