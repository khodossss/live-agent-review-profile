# Probe: reviewer variants on recorded review windows

Recorded review windows are replayed: the same reviewer gets several requests
for one window.

- `default`: the request the relay saved in debug mode, as is.
- `profile`: the same request with the `live-reviewer.md` instructions after
  the rules, as the relay's `build_request` puts them.
- `profile_section`: the same plus the experimental `Affected code` section.

The material is sessions of coding agents on a test TypeScript project (a
VS Code extension), recorded by live-reviewer. Window ids below are the first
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
Requests are rebuilt with the relay's `build_request` (live-reviewer 0.1.0),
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
