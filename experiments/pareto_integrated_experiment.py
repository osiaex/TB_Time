"""Validate and benchmark integrated actionable-Pareto TaSRM on TB.

Run from experiments/.  The comparison fixes the consequent to purchase A;
the baseline enumerates every eligible antecedent, while Pareto mode performs
safe reliability pruning and emits only the practical frontier.
"""

from __future__ import annotations

import csv
from pathlib import Path
import re
import statistics
import subprocess

from benchmark import JAVA, WORK


RESULTS = Path("results")
BASELINE = RESULTS / "pareto-fixed-baseline-tb.txt"
INTEGRATED = RESULTS / "pareto-integrated-tb.txt"
RUNS = RESULTS / "pareto-integrated-runs.csv"
SUMMARY = RESULTS / "pareto-integrated-summary.csv"
DATABASE = WORK / "timed-two-10000.txt"
STAT = re.compile(r"^([^:\r\n]+): (.+)$", re.MULTILINE)
COMMON = [
    JAVA,
    "-Xms128m",
    "-Xmx2g",
    "-cp",
    str(WORK),
    "RunTemporal",
    "3",
    str(DATABASE),
]
TAIL = [
    "5",
    "0.15",
    "-",
    "10941868",
    "777600",
    "21600,86400,172800,259200",
]
PARETO = ["pareto", "3600", "86400", "5", "1", "0.001", "0.01", "0.5"]


def run(output: Path, pareto: bool) -> dict[str, float]:
    mode = PARETO if pareto else ["fixed"]
    completed = subprocess.run(
        [*COMMON, str(output), *TAIL, *mode],
        check=True,
        stdout=subprocess.PIPE,
        text=True,
    )
    raw = dict(STAT.findall(completed.stdout))
    return {
        "rules": int(raw["Sequential rules count"]),
        "expansions": float(raw["Expand count"]),
        "pruned": int(raw.get("Pareto-feasibility-pruned left branches", 0)),
        "evaluated": int(raw.get("Pareto-evaluated candidates", 0)),
        "reliable": int(raw.get("Pareto-reliable candidates", 0)),
        "dominated": int(raw.get("Pareto-dominated candidates", 0)),
        "seconds": float(raw["Total time"].removesuffix(" s")),
        "memory_mb": float(raw["Max memory"].removesuffix(" mb")),
    }


RESULTS.mkdir(exist_ok=True)
baseline_stats = run(BASELINE, False)
pareto_stats = run(INTEGRATED, True)
assert baseline_stats["rules"] == 9
assert pareto_stats["rules"] == 2
assert pareto_stats["evaluated"] == 9
assert pareto_stats["reliable"] == 3
assert pareto_stats["dominated"] == 1
assert pareto_stats["expansions"] < baseline_stats["expansions"]

# Recompute every temporal and Pareto metric independently in Python.
subprocess.run(["python", "pareto_actionability_pilot.py"], check=True)
with (RESULTS / "pareto-actionability-pilot.csv").open(encoding="utf-8") as source:
    expected = {
        row["rule"] for row in csv.DictReader(source)
        if row["practical_pareto"] == "True"
    }
actual = {line.split(" #SUP:", 1)[0] for line in INTEGRATED.read_text(encoding="utf-8").splitlines()}
assert actual == expected, (actual, expected)

runs = []
canonical = {False: BASELINE.read_bytes(), True: INTEGRATED.read_bytes()}
for repetition in range(8):
    for pareto in ((False, True) if repetition % 2 == 0 else (True, False)):
        output = WORK / f"pareto-benchmark-{repetition}-{'integrated' if pareto else 'baseline'}.txt"
        stats = run(output, pareto)
        assert output.read_bytes() == canonical[pareto]
        runs.append({"repetition": repetition, "mode": "pareto" if pareto else "baseline", **stats})

with RUNS.open("w", newline="", encoding="utf-8") as output:
    writer = csv.DictWriter(output, fieldnames=runs[0].keys())
    writer.writeheader()
    writer.writerows(runs)


def median(mode: str, field: str) -> float:
    return statistics.median(row[field] for row in runs if row["mode"] == mode)


summary = {
    "baseline_rules": baseline_stats["rules"],
    "pareto_rules": pareto_stats["rules"],
    "evaluated_candidates": pareto_stats["evaluated"],
    "reliable_candidates": pareto_stats["reliable"],
    "dominated_candidates": pareto_stats["dominated"],
    "baseline_expansions": baseline_stats["expansions"],
    "pareto_expansions": pareto_stats["expansions"],
    "pruned_left_branches": pareto_stats["pruned"],
    "baseline_median_seconds": median("baseline", "seconds"),
    "pareto_median_seconds": median("pareto", "seconds"),
    "baseline_median_memory_mb": median("baseline", "memory_mb"),
    "pareto_median_memory_mb": median("pareto", "memory_mb"),
}
with SUMMARY.open("w", newline="", encoding="utf-8") as output:
    writer = csv.DictWriter(output, fieldnames=summary.keys())
    writer.writeheader()
    writer.writerow(summary)

for key, value in summary.items():
    print(f"{key}={value}")
