# live-reviewer-agent

A ready reviewer for [live-reviewer](https://github.com/khodossss/live-reviewer):
a review profile tuned for reviewing a coding agent's work in the middle of
its turn — few remarks, each with evidence, none repeated, each pointing at
the lines it is about.

## Install the profile

The profile is an ordinary Claude Code agent file. Put it into a project where
live-reviewer is installed. From a clone of this repository:

```sh
mkdir -p .claude/agents
cp path/to/live-reviewer-agent/src/live_reviewer_agent/live-reviewer.md .claude/agents/
live-reviewer reviewers
```

```powershell
New-Item -ItemType Directory -Force .claude\agents
Copy-Item path\to\live-reviewer-agent\src\live_reviewer_agent\live-reviewer.md .claude\agents\
live-reviewer reviewers
```

`live-reviewer reviewers` should list the reviewer `live-reviewer` from the
project file. It also says that `description` and `tools` are not applied:
those fields are for Claude Code only, so that the working agent does not call
the file as a subagent.

The profile replaces the built-in reviewer. It sets no model: that is
`LIVE_REVIEWER_MODEL` or the relay's default (sonnet). It works the same with
the Codex reviewer (`LIVE_REVIEWER_REVIEWER_HARNESS=codex`).

## Compatibility

Checked with live-reviewer **0.1.0**. The check is part of the gate
(`tests/test_compat.py`): the relay's own code parses the profile with no
warning, and the fields it does not apply are the ones it prints.

What the profile uses from the relay's request, and what it gives back:

| Part | How the profile uses it |
|---|---|
| Task goal | A change that contradicts it is the second reason for a finding |
| Journal events | Evidence of process findings (event ids) |
| Diff | What is reviewed, including callers outside the diff it breaks |
| Already reported | Never repeated, also in other words |
| `lines` in the answer | One line, or the first and the last of one place; two distant places are two findings |

How the relay treats the answer, and how the profile writes for it:
- warning and above reach the worker at its next tool call; info waits for
  the end of the turn;
- a finding with lines is dropped once its place is edited; one without lines
  is dropped at any edit of its file;
- the reviewer only reads files.

## Experimental: the Affected code section

Not part of the release and off by default. `live-reviewer-context` builds,
from a code graph, a section on the callers of changed declarations;
`live-reviewer-exec` is a wrapper the probe uses to add it to a request. The
relay does not call either.

Probe results (`probe/README.md`): the section did not help the Claude
reviewer, which reads files itself. On seeded breaks it helped the Codex
reviewer in 2 windows of 3, with one call per window: a direction, not a
result.

## Development

```sh
uv sync
uv run python tools/gate.py
```

## License

MIT
