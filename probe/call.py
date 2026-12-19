"""Call a reviewer on the prepared requests (live-agent-review's own call_reviewer).

Run with live-agent-review's venv python (read-only import). Stops at the first failed
call: a usage limit must not be retried.

Codex sees only the request text and runs in an empty temp dir. Claude reads
files, so it runs in the window's copy that prep.py made (base + window diff),
and the batch copy's path in the request is rewritten to that copy: the batch
copy holds the final state of the session, not the state of the window.
"""

import json
import os
import sys
import tempfile
import time
from pathlib import Path

# Usage (live-agent-review venv):
#   python probe/call.py <probe dir> <binary> <variants,csv> <results file>
#                        [codex|claude] [repeats] [max calls]
PROBE = Path(sys.argv[1])
BINARY = sys.argv[2]
VARIANTS = sys.argv[3].split(",")
RESULTS = sys.argv[4]
HARNESS = sys.argv[5] if len(sys.argv) > 5 else "codex"
REPEATS = int(sys.argv[6]) if len(sys.argv) > 6 else 1
MAX_CALLS = int(sys.argv[7]) if len(sys.argv) > 7 else 10

os.environ["LIVE_AGENT_REVIEW_REVIEWER_HARNESS"] = HARNESS
from live_agent_review import review  # noqa: E402
from live_agent_review.reviewers import Reviewer  # noqa: E402


def batch_top(request: str) -> str:
    return request.split("### Working copy ", 1)[1].split("\n", 1)[0].strip()


def for_claude(request: str, copy: Path) -> str:
    top = batch_top(request)
    local = str(copy.resolve())
    return request.replace(top, local).replace(
        top.replace("\\", "/"), local.replace("\\", "/")
    )


meta = json.loads((PROBE / "meta.json").read_text(encoding="utf-8"))
results = PROBE / RESULTS
done = set()
if results.exists():
    done = {
        (r["review"], r["variant"], r.get("repeat", 1))
        for r in map(json.loads, results.read_text(encoding="utf-8").splitlines())
    }
calls = len(done)
for repeat in range(1, REPEATS + 1):
    for m in meta:
        for variant in VARIANTS:
            if (m["review"], variant, repeat) in done:
                continue
            if calls >= MAX_CALLS:
                print(f"stopped: call budget {MAX_CALLS} reached", flush=True)
                sys.exit(0)
            name = (
                "default" if variant in ("default", "builtin") else "live-agent-review"
            )
            stem = f"{m['unit']}-{m['review']}"
            request = (PROBE / f"{stem}.{variant}.txt").read_text(encoding="utf-8")
            copy = PROBE / "copies" / stem
            started = time.time()
            calls += 1
            if HARNESS == "claude":
                request = for_claude(request, copy)
                call = review.call_reviewer(
                    request, Reviewer(name=name), cwd=copy, timeout=300, binary=BINARY
                )
            else:
                with tempfile.TemporaryDirectory() as cwd:
                    call = review.call_reviewer(
                        request,
                        Reviewer(name=name),
                        cwd=Path(cwd),
                        timeout=300,
                        binary=BINARY,
                    )
            row = {
                "review": m["review"],
                "unit": m["unit"],
                "variant": variant,
                "repeat": repeat,
                "harness": HARNESS,
                "model": call.model,
                "seconds": round(time.time() - started, 1),
                "reason": call.reason,
                "exit_code": call.exit_code,
                "permission_denials": call.permission_denials,
                "cost_usd": call.cost_usd,
                "findings": call.findings,
                "request_chars": len(request),
            }
            with results.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            print(
                m["review"],
                variant,
                repeat,
                row["seconds"],
                call.reason,
                len(call.findings),
                flush=True,
            )
            if call.reason is not None:
                print("stopped: a failed call is not retried", flush=True)
                sys.exit(1)
