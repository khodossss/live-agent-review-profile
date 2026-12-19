"""Counts of the experiment, as markdown tables (no file contents, no paths).

python probe/exp_report.py <out dir> [results file] [judge tag]

One column per variant and repeat found in the results. The judge tag reads
`judge-<tag>.jsonl` and `judge-map-<tag>.json`; without it `judge.jsonl` and
`judge-map.json`. A map entry is (variant, repeat, index) or, from the first
run, (variant, index) with repeat 1.
"""

from __future__ import annotations

import json
import statistics
import sys
from collections import Counter
from pathlib import Path
from typing import Any

NAMES = {"builtin": "built-in", "profile": "profile v1", "profile_v2": "profile v2"}
ORDER = ("builtin", "profile", "profile_v2")
# Windows whose built-in findings shaped profile v2: a fit, not a test of it.
FIT = {"cc898db2", "5e7513e2", "e852f2b9"}
SLICES = (
    ("all", None),
    ("12 windows not used to write profile v2", "unfit"),
    ("Codex slice", "codex"),
    ("Claude slice", "claude"),
)

Run = tuple[str, int]


def lines_form(lines: Any) -> bool:
    return isinstance(lines, list) and (
        len(lines) == 1 or (len(lines) == 2 and lines[0] <= lines[1])
    )


def label(run: Run) -> str:
    return f"{NAMES.get(run[0], run[0])} r{run[1]}"


def main() -> None:
    out = Path(sys.argv[1])
    results = out / (sys.argv[2] if len(sys.argv) > 2 else "results.jsonl")
    tag = f"-{sys.argv[3]}" if len(sys.argv) > 3 else ""
    meta = json.loads((out / "meta.json").read_text(encoding="utf-8"))
    known = json.loads((out / "known.json").read_text(encoding="utf-8"))
    rows = [json.loads(x) for x in results.read_text(encoding="utf-8").splitlines()]
    judged = {}
    judge_file = out / f"judge{tag}.jsonl"
    if judge_file.exists():
        for line in judge_file.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            judged[row["stem"]] = {v["id"]: v for v in row["verdicts"]}
    id_map = json.loads((out / f"judge-map{tag}.json").read_text(encoding="utf-8"))

    verdict: dict[tuple[str, str, int, int], dict[str, Any]] = {}
    for stem, ids in id_map.items():
        for fid, key in ids.items():
            variant, repeat, index = key if len(key) == 3 else (key[0], 1, key[1])
            if fid in judged.get(stem, {}):
                verdict[(stem, variant, repeat, index)] = judged[stem][fid]

    runs: list[Run] = sorted(
        {(r["variant"], r.get("repeat", 1)) for r in rows},
        key=lambda x: (ORDER.index(x[0]) if x[0] in ORDER else 9, x[1]),
    )
    by_window = {(m["unit"], m["review"]): m for m in meta}
    found_all: dict[Run, set[tuple[str, str]]] = {run: set() for run in runs}
    lines_out = []
    for title, sl in SLICES:
        windows = [
            m
            for m in meta
            if sl is None
            or m["slice"] == sl
            or (sl == "unfit" and m["review"] not in FIT)
        ]
        stems = {f"{m['unit']}-{m['review']}" for m in windows}
        k_total = sum(len(known.get(s) or []) for s in stems)
        table: dict[Run, dict[str, Any]] = {}
        for run in runs:
            c: Counter[str] = Counter()
            sev: Counter[str] = Counter()
            secs, costs = [], []
            found: set[tuple[str, str]] = set()
            for r in rows:
                stem = f"{r['unit']}-{r['review']}"
                m = by_window.get((r["unit"], r["review"]))
                if (r["variant"], r.get("repeat", 1)) != run or stem not in stems:
                    continue
                assert m is not None
                secs.append(r["seconds"])
                costs.append(r.get("cost_usd") or 0)
                c["calls"] += 1
                c["failed"] += r.get("reason") is not None
                for i, f in enumerate(r["findings"]):
                    c["findings"] += 1
                    sev[f.get("severity", "?")] += 1
                    if f.get("file"):
                        c["code"] += 1
                        c["with_lines"] += f.get("lines") is not None
                        c["lines_form"] += lines_form(f.get("lines"))
                    v = verdict.get((stem, run[0], run[1], i))
                    same = (v or {}).get("same_as", "none")
                    if v and same.startswith("K"):
                        found.add((stem, same))
                        continue
                    c["other"] += 1
                    c["other_" + (v["correct"] if v else "unjudged")] += 1
                    if m["kind"] == "clean":
                        c["clean_findings"] += 1
            if sl is None:
                found_all[run] = found
            table[run] = {
                "c": c,
                "sev": sev,
                "secs": secs,
                "cost": sum(costs),
                "found": len(found),
            }

        lines_out.append(
            f"### {title}: {len(windows)} windows, {k_total} known defects\n"
        )
        lines_out.append(
            "| | "
            + " | ".join(label(r) for r in runs)
            + " |\n|---"
            + "|---" * len(runs)
            + "|"
        )

        def row(name: str, key: Any, table: dict[Run, Any] = table) -> None:
            lines_out.append(
                f"| {name} | " + " | ".join(str(key(table[r])) for r in runs) + " |"
            )

        row("calls (failed)", lambda t: f"{t['c']['calls']} ({t['c']['failed']})")
        row(
            "known defects found",
            lambda t, k_total=k_total: f"{t['found']} of {k_total}",
        )
        row("other findings", lambda t: t["c"]["other"])
        row(
            "other: correct / wrong / unverifiable",
            lambda t: (
                f"{t['c']['other_yes']} / {t['c']['other_no']} / "
                f"{t['c']['other_unverifiable']}"
            ),
        )
        row(
            "findings on windows without relay findings",
            lambda t: t["c"]["clean_findings"],
        )
        row(
            "code findings with lines (right form)",
            lambda t: (
                f"{t['c']['with_lines']} of {t['c']['code']} ({t['c']['lines_form']})"
            ),
        )
        row(
            "severity",
            lambda t: ", ".join(f"{k} {v}" for k, v in sorted(t["sev"].items())) or "-",
        )
        row(
            "seconds per call, median (max)",
            lambda t: (
                f"{statistics.median(t['secs']):.0f} ({max(t['secs']):.0f})"
                if t["secs"]
                else "-"
            ),
        )
        row("cost, USD", lambda t: f"{t['cost']:.2f}")
        lines_out.append("")

    variants = [v for v in ORDER if any(r[0] == v for r in runs)]
    reps = {v: [r for r in runs if r[0] == v] for v in variants}
    lines_out.append("### Known defects: in how many runs each was found\n")
    lines_out.append(
        "| window | defect | "
        + " | ".join(f"{NAMES[v]} (of {len(reps[v])})" for v in variants)
        + " |\n|---|---"
        + "|---" * len(variants)
        + "|"
    )
    for m in meta:
        stem = f"{m['unit']}-{m['review']}"
        for k in range(len(known.get(stem) or [])):
            kid = f"K{k + 1}"
            counts = [
                sum((stem, kid) in found_all[r] for r in reps[v]) for v in variants
            ]
            lines_out.append(
                f"| {m['slice']} {m['review']}"
                f"{' (fit)' if m['review'] in FIT else ''} | {kid} | "
                + " | ".join(str(n) for n in counts)
                + " |"
            )
    print("\n".join(lines_out))


if __name__ == "__main__":
    main()
