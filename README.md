<p align="center">
  <img src="docs/banner.svg" alt="Live Agent Review Profile" width="100%">
</p>

<h1 align="center">Live Agent Review Profile</h1>

<p align="center"><b>A ready reviewer for Live Agent Review: few findings, each with evidence, each pinned to its lines.</b></p>

<p align="center">
  <img src="https://img.shields.io/badge/works%20with-live--agent--review%200.1.0-6e40c9" alt="works with live-agent-review 0.1.0">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-green" alt="MIT license"></a>
</p>

| Part of Live Agent Review | |
|---|---|
| **[live-agent-review](https://github.com/khodossss/live-agent-review)**: the relay. It watches the agent's session, runs the reviewer and delivers findings mid-task | required |
| **[live-agent-review-profile](https://github.com/khodossss/live-agent-review-profile)**: a ready reviewer profile for the relay | ← you are here |

## Install

In a project where live-agent-review is installed:

```sh
curl -fsSL --create-dirs -o .claude/agents/live-agent-review.md https://raw.githubusercontent.com/khodossss/live-agent-review-profile/master/src/live_agent_review_profile/live-agent-review.md
live-agent-review reviewers   # should list "live-agent-review" from the project file
```

```powershell
New-Item -ItemType Directory -Force .claude\agents | Out-Null; Invoke-WebRequest https://raw.githubusercontent.com/khodossss/live-agent-review-profile/master/src/live_agent_review_profile/live-agent-review.md -OutFile .claude\agents\live-agent-review.md
live-agent-review reviewers
```

The profile replaces the built-in reviewer; to go back, delete the file. `live-agent-review reviewers` notes that `description` and `tools` are not applied: that is expected.

## What the profile does

- Reports only what it can show with evidence: a line, an event, a test result.
- Pins each finding to its lines, so the relay drops it as soon as that place is edited.
- Never repeats an earlier finding, even in other words.
- Also checks the task goal, and callers outside the diff that the change breaks.

It sets no model: that is `LIVE_AGENT_REVIEW_MODEL` or the relay's default. It works the same with the Codex reviewer (`LIVE_AGENT_REVIEW_REVIEWER_HARNESS=codex`).

The results in the live-agent-review README were measured with the built-in reviewer. Against it, on 15 real review windows with two runs each: on the 12 windows not used to revise the profile, the profile found 2 of 7 known defects in both runs and the built-in reviewer 1 of 7; each gave one other finding. At this volume the difference cannot be told from run-to-run variance. Details: [probe/README.md](probe/README.md).

## Compatibility

Checked with live-agent-review **0.1.0** by a test in the gate (`tests/test_compat.py`): the relay's own code parses the profile with no warning, and the fields it does not apply are the ones it prints.

<details>
<summary><b>How the profile fits the relay</b></summary>

What the profile uses from the relay's request, and what it gives back:

| Part | How the profile uses it |
|---|---|
| Task goal | A change that contradicts it is the second reason for a finding |
| Journal events | Evidence of process findings (event ids) |
| Diff | What is reviewed, including callers outside the diff it breaks |
| Already reported | Never repeated, also in other words |
| `lines` in the answer | One line, or the first and the last of one place; two distant places are two findings |

How the relay treats the answer, and how the profile writes for it:
- warning and above reach the worker at its next tool call; info waits for the end of the turn;
- a finding with lines is dropped once its place is edited; one without lines is dropped at any edit of its file;
- the reviewer only reads files.
</details>

## Experimental: Affected code

Off by default and not part of the release. It builds a section on the callers of changed declarations from a code graph. On seeded defects it did not help the Claude reviewer, which reads files itself, and helped the Codex reviewer in 2 windows of 3, with one call per window: a direction, not a result. Details: [probe/README.md](probe/README.md).

## Development

```sh
uv sync
uv run python tools/gate.py
```

## License

MIT
