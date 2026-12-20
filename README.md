<p align="center">
  <img src="docs/banner.svg" alt="Live Agent Review Profile" width="100%">
</p>

<h1 align="center">Catch the caller your diff missed</h1>

When your agent changes a shared function, the bug can be in a file it never touched. This optional [reviewer profile](src/live_agent_review_profile/live-agent-review.md) asks [Live Agent Review](https://github.com/khodossss/live-agent-review) to check callers first and report **up to three findings per review**, most severe first.

## What a finding looks like

Imagine your agent updates the payment API to require an idempotency key. Checkout passes the new argument, and its tests pass. A background job still calls the old API.

> **High** · `renewals.py:87` — `charge(invoice)` now requires a `key` argument. The nightly renewal job will raise `TypeError` before it submits the payment.

That gives the agent a specific call to fix and a failure case to test while it still has the task in context.

## When to use it

Start with the built-in reviewer for general code review. Try this profile when you want the reviewer to:

- **Follow a change across files.** Check callers and tests for assumptions about arguments, return values and error handling.
- **Check the original request.** Flag a change that contradicts a requirement, even if the tests pass.
- **Keep feedback focused.** Cite the exact lines or test result. Skip style preferences, work still in progress and issues already reported.

The reviewer can only check code it can see. Claude Code can read project files. With the default Codex review setup, callers outside the supplied diff are out of view.

## Install

Already have [Live Agent Review](https://github.com/khodossss/live-agent-review#quick-start) installed? Run the commands below from the root of your Git project. If you already have a custom `.claude/agents/live-agent-review.md`, [compare the instructions](src/live_agent_review_profile/live-agent-review.md) before replacing it.

**macOS or Linux**

```sh
curl -fsSL --create-dirs -o .claude/agents/live-agent-review.md https://raw.githubusercontent.com/khodossss/live-agent-review-profile/master/src/live_agent_review_profile/live-agent-review.md
live-agent-review reviewers
```

<details>
<summary><b>PowerShell</b></summary>

```powershell
New-Item -ItemType Directory -Force .claude/agents | Out-Null
Invoke-WebRequest https://raw.githubusercontent.com/khodossss/live-agent-review-profile/master/src/live_agent_review_profile/live-agent-review.md -OutFile .claude/agents/live-agent-review.md
live-agent-review reviewers
```

</details>

Look for `live-agent-review` loaded from the project. A note about unused `description` and `tools` fields is expected. The profile replaces the built-in instructions. It uses the default model unless you set `LIVE_AGENT_REVIEW_MODEL`.

**To switch back**, move the file out of `.claude/agents/` or restore your previous copy.

Tested with Live Agent Review **0.1.0**. See the [evaluation notes](probe/README.md) for the comparison with the built-in reviewer.

## License

[MIT](LICENSE)
