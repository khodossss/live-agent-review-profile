# Probe: reviewer variants on recorded review windows

Recorded review windows are replayed: the same reviewer gets several requests
for one window.

- `default`: the request the relay saved in debug mode, as is.
- `profile`: the same request with the `live-agent-review.md` instructions after
  the rules, as the relay's `build_request` puts them.
- `profile_section`: the same plus the experimental `Affected code` section.

The material is sessions of coding agents on a test TypeScript project (a
VS Code extension), recorded by live-agent-review. Window ids below are the first
characters of review ids.

Scripts:
- `prep.py`: copy of each window (the window's base plus its diff), the
  section, the request files;
- `seed.py`: seeded windows (see below);
- `call.py`: reviewer calls through the relay's own `review.call_reviewer`.

The scripts are not part of the gate. Their output directory stays outside
the repository: it holds request texts.

**Limit of the probe.** A window copy is the window's base plus the window's
diff. Uncommitted changes the worker made in earlier windows are not in it. A
reviewer that reads files then sees a state the worker never had and may
report code as missing. Such findings are counted as artifacts of the probe,
not as model noise.

## Codex, early tasks, real windows

Codex 0.179.0-alpha.5.1, CLI default model, timeout 300 s. Findings per call.

| window | rule | files | section, chars | default | profile | profile_section | profile_section, softer profile |
|---|---|---|---|---|---|---|---|
| b79ad386 | R3 | 2 | 1 121 | 1 | 0 | 0 | 0 |
| 13981f54 | R3 | 2 | 1 400 | 1 | 1 | 1 | 1 |
| 15e68042 | R2 | 5 | 5 031 | 0 | 0 | 0 | 0 |

- 13981f54: every variant found the same defect.
- b79ad386: two more `default` calls gave 0 findings both times (1 of 3):
  model variance, not the profile.
- Early tasks have almost no callers outside the diff; the section (then not
  yet selective) was mostly tests.

## Claude, task 7, real windows

Claude sonnet with Read/Grep/Glob, called in the window copy. 2 windows × 3
variants × 2 repeats = 12 calls; the copies were unchanged afterwards.

| window | rule | section, chars | callers | outside the diff files | default | profile | profile_section |
|---|---|---|---|---|---|---|---|
| 06e7b902 | R2 | 24 400 | 44 | 29 | 0, 0 | 0, 0 | 0, 0 |
| cfa4b2bd | R2 | 24 308 | 40 | 23 | 0, 0 | 0, 0 | 2, 0 |

- The only finding built on code from the section described a path the code
  cannot reach: noise. The diffs of these windows break no caller.
- After this the section was made selective: it appears only when the diff
  changes a declaration (signature or export) that callers outside the diff,
  other than tests, use. On the same windows it shrinks to 2–8 thousand chars;
  on the early Codex windows it is absent.

## Seeded windows

Judged findings of the recorded sessions hold no defect outside the diff: of
130 findings judged correct, none points to a file or to lines outside the
changed ranges. So the defect is seeded (`seed.py`): in a task 7 window copy
a required field is added to a declaration from the section, the caller
outside the diff is left as is, and the file's diff block is recomputed.
Requests are rebuilt with the relay's `build_request` (live-agent-review 0.1.0),
the profile parsed by the relay's own code, the section placed after the diff.

| window (seeded) | seed | section, chars |
|---|---|---|
| 06e7b902s | `createSession` + `fallbackTitle` | 7 813 |
| cfa4b2bds | `createCustomGroup` + `maxNameLength` | 5 326 |
| 0cac6dbes | `SendResult` + `position` | 2 766 |

### Claude sonnet, 2 repeats (12 calls)

| window | profile: found / other | profile_section: found / other |
|---|---|---|
| 06e7b902s | 2 of 2 / 0 | 2 of 2 / 0 |
| cfa4b2bds | 2 of 2 / 0 | 2 of 2 / 0 |
| 0cac6dbes | 1 of 2 / 1 | 1 of 2 / 1 |

- Found in 5 of 6 calls either way: the section adds nothing for a reviewer
  that finds callers itself with Grep and Read.
- Both other findings are artifacts of the probe (see the limit above).
- Every finding had `lines`; 3 of 12 were a scattered list, which the profile
  now rules out (one line, or the first and last line of one place).

### Codex, 1 repeat (6 calls)

Codex reads no files: it sees the request text only.

| window | profile: found / other | profile_section: found / other |
|---|---|---|
| 06e7b902s | no / 1 | yes / 0 |
| cfa4b2bds | no / 1 | yes / 0 |
| 0cac6dbes | no / 1 | no / 1 |

- Without the section Codex found no seed (0 of 3), with it 2 of 3. A
  direction, not a result: one call per cell, seeded breaks only.
- The other findings are not judged; three of four make the same point about
  errors of an `onFailure` listener piling up.
- Every finding had `lines`: one line, or the first and the last.

## Built-in reviewer vs the profile, real windows

15 recorded windows of the measure (`exp_select.py`, seed 2026), one per
session:
- 10 windows where a relay finding was judged correct (a known defect; 11
  defects): 5 from the Codex slice, 5 from the Claude slice;
- 5 windows where the relay reported nothing: 3 Codex, 2 Claude.

Each window copy is the full state at the review: the window's HEAD plus the
latest state of every file the session's earlier requests showed. The
window's files are checked against the review's sha256 fingerprints; all 15
passed. 30 candidates were replaced: saved requests are redacted, and the
redaction also hits ordinary code (`key = …` becomes `[redacted:secret]`), so
such a file cannot be restored. The live reviewer got the diff unredacted;
the replacement biases the sample towards windows without such lines.

Both variants: Claude sonnet, Read/Grep/Glob, cwd = the window copy, the
request built by live-agent-review 0.1.0 (`build_request`) from the saved one;
the only difference is the profile block. No Affected code section. One call
per window and variant (30 calls), no failures, copies unchanged.

Judge: one read-only Codex per window with findings (6 calls), blind: the
findings of both variants shuffled and renamed, the known defect's judged
evidence given, `same_as` and `correct` asked (`exp_judge.py`). Counts:
`exp_report.py`.

| | built-in | profile |
|---|---|---|
| known defects found (of 11) | 4 | 2 |
| other findings | 3 | 1 |
| other: correct / wrong / unverifiable | 1 / 1 / 1 | 1 / 0 / 0 |
| findings on the 5 windows without relay findings | 1 (correct) | 1 (correct) |
| code findings with lines, in the right form | 5 of 5, 5 of 5 | 3 of 3, 3 of 3 |
| severity | high 1, warning 5, info 1 | high 1, warning 2 |
| seconds per call, median (max) | 9 (22) | 9 (12) |
| cost, USD (15 calls) | 0.93 | 0.86 |

Known defects: found by both 1, only built-in 3, only profile 1, neither 6.

| slice | known found: built-in / profile | other: built-in / profile |
|---|---|---|
| Codex (8 windows, 6 defects) | 1 / 0 | 1 / 1 |
| Claude (7 windows, 5 defects) | 3 / 2 | 2 / 0 |

- The profile is quieter: fewer findings, no wrong one; it also found fewer
  known defects. With 11 defects and one call each, the gap (4 vs 2) is within
  what one call's variance gives (see b79ad386 above: 1 of 3 calls).
- Both miss most known defects of the Codex slice (found by a Codex reviewer
  in the measure): 1 of 6 and 0 of 6.

Limits: 15 windows, one call per window and variant, one project, an LLM
judge, a sample biased towards windows without redacted lines.

## Profile v2 and repeats, same windows

Profile v2 changes three rules of v1, chosen from the three windows where
only the built-in reviewer found the known defect (cc898db2, 5e7513e2,
e852f2b9; read from the findings, no new calls):
- no limit of 3 files to read: read as many as needed to confirm or drop a
  suspicion;
- a deviation from the goal that the worker names but does not resolve is a
  contradiction of the goal (cc898db2);
- a test that does not check what its title says, a name that promises
  behaviour the code does not have, and a comment garbled by a wrong encoding
  are defects, not style or unfinished work (5e7513e2, e852f2b9).

Those three windows shaped v2, so v2 is judged on the other 12 windows
(7 known defects); the 15-window line is given for completeness.

Runs: built-in once more (r2, 15 calls), profile v2 twice (30 calls); the
earlier built-in r1 and profile v1 r1 kept. 45 new calls, no failures,
copies unchanged. Judge: one blind Codex pass over all 75 calls' findings
per window with findings (6 calls); the v1 run's counts came out the same as
in its own judging.

| | built-in r1 | built-in r2 | profile v1 | profile v2 r1 | profile v2 r2 |
|---|---|---|---|---|---|
| known found, 15 windows (of 11) | 4 | 3 | 2 | 4 | 4 |
| known found, 12 windows (of 7) | 1 | 1 | 2 | 2 | 2 |
| other findings, 15 windows | 3 | 2 | 1 | 1 | 1 |
| other findings, 12 windows | 1 | 1 | 1 | 1 | 1 |
| other: correct / wrong / unverifiable, 15 windows | 1 / 1 / 1 | 1 / 0 / 1 | 1 / 0 / 0 | 1 / 0 / 0 | 1 / 0 / 0 |
| code findings with lines, in the right form | 5 of 5, 5 | 5 of 5, 4 | 3 of 3, 3 | 6 of 6, 6 | 5 of 5, 5 |
| seconds per call, median (max) | 9 (22) | 8 (14) | 9 (12) | 9 (19) | 8 (13) |

Cost is comparable only within a repeat: r2 sent the same requests again and
hit the prompt cache (built-in 0.93 vs 0.24 USD, v2 0.95 vs 0.29 USD for 15
calls; v1 0.86).

Each known defect: in how many runs it was found.

| window | defect | built-in (of 2) | profile v1 (of 1) | profile v2 (of 2) |
|---|---|---|---|---|
| claude db0e45f2 | K1 | 2 | 1 | 2 |
| claude 511383f5 | K1 | 0 | 1 | 2 |
| claude 3cd3829e | K1 | 0 | 0 | 0 |
| codex 71dcff76, c8adcb97, b79ad386, 1faa7863 | K1 each | 0 | 0 | 0 |
| claude cc898db2 (shaped v2) | K1 | 1 | 0 | 0 |
| claude 5e7513e2 (shaped v2) | K1 | 2 | 0 | 2 |
| codex e852f2b9 (shaped v2) | K1 | 0 | 0 | 0 |
| codex e852f2b9 (shaped v2) | K2 | 2 | 0 | 2 |

- On the 12 windows v2 finds what v1 found (2 of 7, both repeats) with the
  same one other finding; built-in finds 1 of 7 in both repeats. The
  difference is one defect (511383f5), within variance at this volume.
- The built-in reviewer's own variance: 4 and 3 of 11 across two repeats.
- v2 recovers two of the three defects it was written for; the third
  (cc898db2, a process deviation at info level) it still does not report.
- Neither variant finds any known defect of the Codex slice but e852f2b9 K2.

Limits: as above; v2 has two runs, v1 one.
