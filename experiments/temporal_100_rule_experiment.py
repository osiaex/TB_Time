"""Mine about 100 timed TaSRM rules and measure 24-hour pruning.

Run from experiments/ after compiling RunTemporal.
"""

from __future__ import annotations

import csv
from pathlib import Path
import re
import shutil
import statistics
import subprocess

from benchmark import JAVA, WORK


SOURCE = WORK / "timed-10000.txt"
PROJECTED = WORK / "timed-two-10000.txt"
RESULTS = Path("results")
ALLOWED = {
    *(2735466 * 4 + offset for offset in range(1, 5)),
    *(4145813 * 4 + offset for offset in range(1, 5)),
}
QUERY_LEFT = "10941867"
HORIZONS = "21600,86400,172800,259200"
OBSERVATION_END = "777600"
LINE = re.compile(
    r"([\d,]+) ==> ([\d,]+) #SUP: (\d+) #CONF: ([^ ]+) "
    r"#TDEN: (\d+) #TSUP: ([\d,]+) #TCONF: ([\d.,Ee-]+)"
)
STAT = re.compile(r"^([^:]+): (.+)$", re.MULTILINE)


def project() -> None:
    if PROJECTED.exists() and PROJECTED.stat().st_mtime >= SOURCE.stat().st_mtime:
        return
    with SOURCE.open() as source, PROJECTED.open("w") as destination:
        for line in source:
            output = []
            timestamp = None
            items = []
            for token in line.split():
                if token.startswith("<"):
                    timestamp = token
                elif token == "-1":
                    kept = [item for item in items if int(item) in ALLOWED]
                    if kept:
                        output.extend((timestamp, *kept, "-1"))
                    timestamp = None
                    items = []
                elif token == "-2":
                    break
                else:
                    items.append(token)
            destination.write(" ".join((*output, "-2")) + "\n")


def run(output: Path, minsup: int, minconf: float, constraint: bool) -> dict:
    command = [
        JAVA,
        "-Xms128m",
        "-Xmx2g",
        "-cp",
        str(WORK),
        "RunTemporal",
        "3",
        str(PROJECTED),
        str(output),
        str(minsup),
        str(minconf),
        QUERY_LEFT,
        "-",
        OBSERVATION_END,
        HORIZONS,
    ]
    if constraint:
        command.extend(("86400", "0.32"))
    completed = subprocess.run(
        command, check=True, stdout=subprocess.PIPE, text=True
    )
    stats = {key: value for key, value in STAT.findall(completed.stdout)}
    stats["lines"] = len(output.read_text().splitlines())
    return stats


def parsed(path: Path) -> list[dict]:
    rules = []
    for text in path.read_text().splitlines():
        match = LINE.fullmatch(text)
        if match is None:
            raise AssertionError(text)
        left, right, support, confidence, denominator, temporal_support, temporal_confidence = (
            match.groups()
        )
        rules.append(
            {
                "key": f"{left} ==> {right}",
                "text": text,
                "support": int(support),
                "confidence": float(confidence),
                "denominator": int(denominator),
                "temporal_support": tuple(map(int, temporal_support.split(","))),
                "temporal_confidence": tuple(map(float, temporal_confidence.split(","))),
            }
        )
    return rules


project()
RESULTS.mkdir(exist_ok=True)

pilots = []
for minsup in (5, 4, 3, 2, 1):
    for minconf in (0.50, 0.45, 0.40, 0.35, 0.30, 0.25, 0.20, 0.15, 0.10):
        pilot = WORK / f"temporal-100-pilot-{minsup}-{minconf:.2f}.txt"
        stats = run(pilot, minsup, minconf, False)
        pilots.append((abs(stats["lines"] - 100), -stats["lines"], minsup, minconf, pilot, stats))
        if stats["lines"] >= 100:
            break
    if any(candidate[5]["lines"] >= 100 for candidate in pilots):
        break

_, _, minsup, minconf, pilot, baseline_stats = min(pilots)
baseline = RESULTS / "temporal-100-rules-baseline.txt"
filtered = RESULTS / "temporal-100-rules-24h-filtered.txt"
sample = RESULTS / "temporal-100-rule-sample.txt"
summary = RESULTS / "temporal-100-rule-summary.csv"
runs_path = RESULTS / "temporal-100-rule-runs.csv"
shutil.copyfile(pilot, baseline)
filtered_stats = run(filtered, minsup, minconf, True)

baseline_rules = parsed(baseline)
filtered_rules = parsed(filtered)
sample_rules = sorted(
    baseline_rules,
    key=lambda rule: (-rule["support"], -rule["confidence"], rule["key"]),
)[:100]
sample.write_text("\n".join(rule["text"] for rule in sample_rules) + "\n")
filtered_keys = {rule["key"] for rule in filtered_rules}
expected_filtered_keys = {
    rule["key"] for rule in baseline_rules
    if rule["temporal_confidence"][1] >= 0.32
}
assert filtered_keys == expected_filtered_keys, (
    filtered_keys ^ expected_filtered_keys
)

runs = []
for repetition in range(8):
    order = (False, True) if repetition % 2 == 0 else (True, False)
    for constrained in order:
        output = WORK / (
            f"temporal-100-benchmark-{repetition}-"
            f"{'filtered' if constrained else 'baseline'}.txt"
        )
        stats = run(output, minsup, minconf, constrained)
        expected = filtered if constrained else baseline
        assert output.read_bytes() == expected.read_bytes()
        runs.append(
            {
                "repetition": repetition,
                "mode": "filtered" if constrained else "baseline",
                "rules": stats["lines"],
                "expansions": float(stats["Expand count"]),
                "pruned": int(stats["Temporal-pruned right branches"]),
                "seconds": float(stats["Total time"].removesuffix(" s")),
                "memory_mb": float(stats["Max memory"].removesuffix(" mb")),
            }
        )

with runs_path.open("w", newline="") as output:
    writer = csv.DictWriter(output, fieldnames=runs[0].keys())
    writer.writeheader()
    writer.writerows(runs)


def median(mode: str, field: str) -> float:
    return statistics.median(
        row[field] for row in runs if row["mode"] == mode
    )

with summary.open("w", newline="") as output:
    writer = csv.writer(output)
    writer.writerow(
        (
            "minsup",
            "minconf",
            "candidate_rules",
            "sample_rules",
            "sample_passing_6h_0.32",
            "sample_passing_24h_0.32",
            "sample_passing_48h_0.32",
            "sample_passing_72h_0.32",
            "filtered_rules",
            "baseline_expansions",
            "filtered_expansions",
            "pruned_right_branches",
            "baseline_median_seconds",
            "filtered_median_seconds",
            "baseline_median_memory_mb",
            "filtered_median_memory_mb",
        )
    )
    writer.writerow(
        (
            minsup,
            minconf,
            len(baseline_rules),
            len(sample_rules),
            sum(rule["temporal_confidence"][0] >= 0.32 for rule in sample_rules),
            sum(rule["key"] in filtered_keys for rule in sample_rules),
            sum(rule["temporal_confidence"][2] >= 0.32 for rule in sample_rules),
            sum(rule["temporal_confidence"][3] >= 0.32 for rule in sample_rules),
            len(filtered_rules),
            median("baseline", "expansions"),
            median("filtered", "expansions"),
            median("filtered", "pruned"),
            median("baseline", "seconds"),
            median("filtered", "seconds"),
            median("baseline", "memory_mb"),
            median("filtered", "memory_mb"),
        )
    )

print(summary.read_text(), end="")
