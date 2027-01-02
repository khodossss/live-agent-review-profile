<h1 align="center"><picture>
  <source media="(prefers-reduced-motion: reduce) and (prefers-color-scheme:dark)" srcset="https://raw.githubusercontent.com/khodossss/live-agent-review-profile/master/docs/img/banner-dark.svg">
  <source media="(prefers-reduced-motion: reduce)" srcset="https://raw.githubusercontent.com/khodossss/live-agent-review-profile/master/docs/img/banner-light.svg">
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/khodossss/live-agent-review-profile/master/docs/img/banner-animated-dark.svg">
  <img src="https://raw.githubusercontent.com/khodossss/live-agent-review-profile/master/docs/img/banner-animated-light.svg" width="100%" alt="Live Agent Review Profile: give your reviewer a checklist">
</picture></h1>

<p align="center"><a href="https://github.com/khodossss/live-agent-review"><img src="https://img.shields.io/badge/add--on_for-Live_Agent_Review-B84000" alt="add-on for: Live Agent Review"></a>
<a href="#claude-code-or-codex-as-the-reviewer"><img src="https://img.shields.io/badge/reviewer-Claude_Code_%7C_Codex-B84000" alt="reviewer: Claude Code | Codex"></a>
<a href="https://github.com/khodossss/live-agent-review-profile/blob/master/LICENSE"><img src="https://img.shields.io/badge/license-MIT-555555" alt="license: MIT"></a></p>

**Your agent changed a function. Who checks the code that calls it?**

This is a ready-made checklist for [Live Agent Review](https://github.com/khodossss/live-agent-review), the second AI agent that reviews your code while the first one writes it. It tells the reviewer what to check first, what evidence to bring and what to leave alone.

**One Markdown file. You can read it in a few minutes and change any line.**

<p align="center"><a href="#quick-start">Quick start</a> · <a href="#what-is-on-the-list">What is on the list</a> · <a href="#what-we-measured">What we measured</a> · <a href="https://github.com/khodossss/live-agent-review-profile/blob/master/src/live_agent_review_profile/live-agent-review.md">Read the file</a></p>

**One system, two parts:**

<table>
<tr>
<td align="center" width="80"><a href="https://github.com/khodossss/live-agent-review"><img src="https://raw.githubusercontent.com/khodossss/live-agent-review-profile/master/docs/img/projects/live-agent-review.svg" width="48" height="48" alt=""></a></td>
<td><b><a href="https://github.com/khodossss/live-agent-review">Live Agent Review</a></b> (required)<br><b>When and how to review.</b><br>Works out of the box with a built-in reviewer.</td>
</tr>
<tr>
<td align="center" width="80"><a href="https://github.com/khodossss/live-agent-review-profile"><img src="https://raw.githubusercontent.com/khodossss/live-agent-review-profile/master/docs/img/projects/live-agent-review-profile.svg" width="48" height="48" alt=""></a></td>
<td><b><a href="https://github.com/khodossss/live-agent-review-profile">Live Agent Review Profile</a></b> <img src="https://raw.githubusercontent.com/khodossss/live-agent-review-profile/master/docs/img/you-are-here.svg" width="106" height="24" align="absmiddle" alt="You are here"><br><b>What to look for.</b><br>Optional: a ready-made set of instructions. Use it as is, change it or write your own.</td>
</tr>
</table>

## Why look outside the diff?

A change can be right in every file it touches and still break one it never touched. So this checklist starts there.

<picture>
  <source media="(max-width: 600px) and (prefers-color-scheme:dark)" srcset="https://raw.githubusercontent.com/khodossss/live-agent-review-profile/master/docs/img/reach-narrow-dark.svg">
  <source media="(max-width: 600px)" srcset="https://raw.githubusercontent.com/khodossss/live-agent-review-profile/master/docs/img/reach-narrow-light.svg">
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/khodossss/live-agent-review-profile/master/docs/img/reach-wide-dark.svg">
  <img src="https://raw.githubusercontent.com/khodossss/live-agent-review-profile/master/docs/img/reach-wide-light.svg" width="100%" alt="Example. The agent changes charge(invoice) to charge(invoice, key) in payments.py and updates checkout.py. Both files are in the diff. renewals.py is not in the diff and still makes the old call. The checklist asks the reviewer to check callers like this one first.">
</picture>

This is the kind of finding it asks for, in the same invented example:

> **High** · `renewals.py:87`
>
> `charge(invoice)` now requires a `key` argument. The nightly renewal job will raise `TypeError` before it submits the payment.

## What is on the list

| | The reviewer checks | For example |
|---|---|---|
| **1** | **Code outside the change** | A caller with the old arguments, a test that expects the old behavior |
| **2** | **Your request** | The change contradicts what you asked for, even if the tests pass |
| **3** | **Defects in the change** | A wrong condition, lost data, an error nobody handles, a security problem |
| **4** | **How the agent works** | The same failing command again and again |

**Not on the list:** style, work that is still in progress, guesses about code it has not read, and anything already reported.

**The limit:** at most three findings per review, the most severe first. Each one has to name its lines or the event that proves it.

## Quick start

You need [Live Agent Review](https://github.com/khodossss/live-agent-review#quick-start) in your project. The profile does nothing without it.

> **Good to know:** the profile replaces the built-in instructions, so it adds no extra reviews. Each review is still a call to your model provider, and [you pay for it](https://github.com/khodossss/live-agent-review#cost).
> It also asks the reviewer to open other files of your project. With Claude Code as the reviewer, what it opens goes to your model provider and [is not masked](https://github.com/khodossss/live-agent-review#privacy-and-limitations).

**1. Add the file.** Run this in the root of your project. It overwrites `.claude/agents/live-agent-review.md`, so save your own version first if you have one.

macOS, Linux or Git Bash:

```sh
curl -fsSL --create-dirs -o .claude/agents/live-agent-review.md https://raw.githubusercontent.com/khodossss/live-agent-review-profile/master/src/live_agent_review_profile/live-agent-review.md
```

PowerShell:

```powershell
New-Item -ItemType Directory -Force .claude\agents | Out-Null
Invoke-WebRequest -UseBasicParsing -OutFile .claude\agents\live-agent-review.md https://raw.githubusercontent.com/khodossss/live-agent-review-profile/master/src/live_agent_review_profile/live-agent-review.md
```

**2. Check that it is in use.** With the Claude Code plugin, type `/live-agent-review:configure`. Otherwise run:

```sh
uvx live-agent-review@latest reviewers
```

You should see `live-agent-review` with the path of the new file. A note that `description` and `tools` are not applied is expected. Checked with Live Agent Review 0.2.1.

The next review uses it. **To go back** to the built-in reviewer, delete the file.

## Claude Code or Codex as the reviewer?

The file works with both, but they do not see the same code:

| Reviewer | What it can read | Callers outside the change |
|---|---|---|
| **Claude Code** | Your prompts, recent activity, the change, and other files of your project | Can find them |
| **Codex** | Your prompts, recent activity and the change | Cannot open them |

With the Codex plugin, the reviewer is Codex. To let Claude Code review instead, install and sign in to `claude`, then set `LIVE_AGENT_REVIEW_REVIEWER_HARNESS=claude` before you start Codex. If you installed the hooks without the plugin, the reviewer is already Claude Code. [All reviewer settings](https://github.com/khodossss/live-agent-review/blob/master/docs/guide.md#4-set-up-the-reviewer)

## Make it yours

It is your file now. Add the rules of your project at the end:

```markdown
In this project:
- `src/domain` must not import from `src/web`.
- Every new endpoint checks permissions.
```

**Where should a rule go?**

- How to write code in this project: `CLAUDE.md` for Claude Code, `AGENTS.md` for Codex. A Claude Code reviewer gets `CLAUDE.md` too.
- What the reviewer checks first, or never reports: this file.
- Project rules when Codex is the reviewer: this file. That reviewer does not see your project's `CLAUDE.md` or `AGENTS.md`. If you have a personal `~/.codex/AGENTS.md` or `AGENTS.override.md`, it gets that too.

## What we measured

We have not shown that this checklist finds more than the built-in reviewer. Use it because you want this order of checks, not for a better score.

| Test | Result |
|---|---|
| **Broken callers we planted outside the change**, an earlier version of the file | Claude Code found them in 5 of 6 reviews, Codex in 0 of 3 |
| **Real recorded reviews with 7 known problems**, this version | The checklist found 2, the built-in reviewer 1. Both the same in two runs |

One problem of difference can be chance. All reviews come from one TypeScript project and Live Agent Review 0.1.0. An AI judge compared the findings. Version 0.2.1 loads the file; its reviews with this checklist were not measured. [Method and all numbers](https://github.com/khodossss/live-agent-review-profile/blob/master/probe/README.md)

## Part of Live Agent Review

[Live Agent Review](https://github.com/khodossss/live-agent-review) starts the reviews, brings the findings into your session and keeps the records.

<a href="https://github.com/khodossss/live-agent-review/blob/master/docs/demo.md">Demo</a> · <a href="https://github.com/khodossss/live-agent-review/blob/master/docs/guide.md">Guide</a> · <a href="https://github.com/khodossss/live-agent-review#cost">Cost</a> · <a href="https://github.com/khodossss/live-agent-review#privacy-and-limitations">Privacy</a>

[MIT license](https://github.com/khodossss/live-agent-review-profile/blob/master/LICENSE). Not affiliated with Anthropic or OpenAI.

## More from the author

Made by [Alexander Khodos](https://github.com/khodossss). Other open-source tools for AI agents:

<table>
<tr>
<td align="center" valign="top" width="33%"><a href="https://github.com/khodossss/open-ui-mcp"><img src="https://raw.githubusercontent.com/khodossss/live-agent-review-profile/master/docs/img/projects/open-ui-mcp.svg" width="64" height="64" alt=""><br><b>Open UI MCP</b></a><br>Give your AI agent better design taste. Unofficial.</td>
<td align="center" valign="top" width="33%"><a href="https://github.com/khodossss/incognito-sql"><img src="https://raw.githubusercontent.com/khodossss/live-agent-review-profile/master/docs/img/projects/incognito-sql.svg" width="64" height="64" alt=""><br><b>Incognito SQL</b></a><br>Give AI access to your database. Choose what it can see.</td>
<td align="center" valign="top" width="33%"><a href="https://github.com/khodossss/ps5-remoteplay-mcp"><img src="https://raw.githubusercontent.com/khodossss/live-agent-review-profile/master/docs/img/projects/ps5-remoteplay-mcp.svg" width="64" height="64" alt=""><br><b>PS5 Remote Play MCP</b></a><br>Give your AI agent a controller. Unofficial.</td>
</tr>
</table>
