"""Independent test, multi-target, sensitivity, ablation and scaling evaluation."""

from __future__ import annotations

import csv
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
import math
import re
import statistics
import subprocess

from benchmark import JAVA, WORK


RESULTS = Path("results")
SIZES = (10_000, 12_000, 14_000, 16_000, 18_000, 20_000)
OBSERVATION_END = 777_600
MAX_HORIZON = 259_200
HORIZONS = "21600,43200,86400,172800,259200"
MINCONF = 0.05
TOP_CATEGORIES = 5
DEFAULT_MIN_HITS = 10
RULE = re.compile(r"([\d,]+) ==> ([\d,]+) #SUP: (\d+) #CONF: ([^ ]+)")
STAT = re.compile(r"^([^:\r\n]+): (.+)$", re.MULTILINE)


@dataclass
class Metrics:
    denominator: int
    hits: int
    coverage: float
    confidence: float
    lead_q25_hours: float


def top_categories(path: Path, count: int) -> list[int]:
    supports = Counter()
    for line in path.open(encoding="utf-8"):
        purchases = {
            (int(token) - 1) // 4
            for token in line.split()
            if token[0].isdigit() and (int(token) - 1) % 4 == 3
        }
        supports.update(purchases)
    return [category for category, _ in supports.most_common(count)]


def project(source: Path, destination: Path, categories: set[int]) -> None:
    if destination.exists() and destination.stat().st_mtime >= source.stat().st_mtime:
        return
    with source.open(encoding="utf-8") as input_file, destination.open("w", encoding="utf-8", newline="\n") as output:
        for line in input_file:
            result, timestamp, items = [], None, []
            for token in line.split():
                if token.startswith("<"):
                    timestamp = token
                elif token == "-1":
                    kept = [item for item in items if (int(item) - 1) // 4 in categories]
                    if kept:
                        result.extend((timestamp, *kept, "-1"))
                    timestamp, items = None, []
                elif token == "-2":
                    break
                else:
                    items.append(token)
            output.write(" ".join((*result, "-2")) + "\n")


def load_sequences(path: Path):
    sequences = []
    for line in path.open(encoding="utf-8"):
        sequence, timestamp, itemset = [], None, set()
        for token in line.split():
            if token.startswith("<"):
                timestamp = int(token[1:-1])
            elif token == "-1":
                sequence.append((timestamp, itemset))
                timestamp, itemset = None, set()
            elif token == "-2":
                break
            else:
                itemset.add(int(token))
        sequences.append(sequence)
    return sequences


def completion(sequence, items, start=0):
    positions = []
    for item in items:
        position = next((i for i in range(start, len(sequence)) if item in sequence[i][1]), None)
        if position is None:
            return None
        positions.append(position)
    return max(positions)


def parse_rules(path: Path):
    rules = []
    for line in path.read_text(encoding="utf-8").splitlines():
        match = RULE.match(line)
        if not match:
            raise AssertionError(line)
        left, right, support, confidence = match.groups()
        rules.append({
            "key": f"{left} ==> {right}",
            "antecedent": tuple(map(int, left.split(","))),
            "consequent": tuple(map(int, right.split(","))),
            "support": int(support),
            "ordinary_confidence": float(confidence),
        })
    return rules


def evaluate(rule, sequences, minimum_lead=3600, horizon=86400) -> Metrics:
    denominator, delays = 0, []
    cutoff = OBSERVATION_END - MAX_HORIZON
    for sequence in sequences:
        anchor = completion(sequence, rule["antecedent"])
        if anchor is None or sequence[anchor][0] > cutoff:
            continue
        denominator += 1
        outcome = completion(sequence, rule["consequent"], anchor + 1)
        if outcome is not None:
            delay = sequence[outcome][0] - sequence[anchor][0]
            if minimum_lead <= delay <= horizon:
                delays.append(delay)
    delays.sort()
    q25 = 0.0
    if delays:
        position = 0.25 * (len(delays) - 1)
        lower, upper = math.floor(position), math.ceil(position)
        q25 = (delays[lower] * (upper - position) + delays[upper] * (position - lower)) / 3600
    return Metrics(
        denominator,
        len(delays),
        denominator / len(sequences),
        len(delays) / denominator if denominator else 0.0,
        q25,
    )


def frontier(rows, minimum_hits):
    eligible = [row for row in rows if row["metrics"].hits >= minimum_hits]
    result = []
    for row in eligible:
        dominated = any(
            other is not row
            and other["metrics"].coverage >= row["metrics"].coverage
            and other["metrics"].confidence >= row["metrics"].confidence
            and (
                other["metrics"].coverage > row["metrics"].coverage
                or other["metrics"].confidence > row["metrics"].confidence
            )
            for other in eligible
        )
        if not dominated:
            result.append(row)
    return eligible, result


def java_run(database: Path, output: Path, target: int, minsup: int, pareto=False, minhits=5):
    tail = ["pareto", "3600", "86400", str(minhits), "1"] if pareto else ["fixed"]
    completed = subprocess.run(
        [JAVA, "-Xms128m", "-Xmx2g", "-cp", str(WORK), "RunTemporal", "3",
         str(database), str(output), str(minsup), str(MINCONF), "-", str(target),
         str(OBSERVATION_END), HORIZONS, *tail],
        check=True, stdout=subprocess.PIPE, text=True,
    )
    raw = dict(STAT.findall(completed.stdout))
    return {
        "rules": int(raw["Sequential rules count"]),
        "expansions": float(raw["Expand count"]),
        "pruned": int(raw.get("Pareto-feasibility-pruned left branches", 0)),
        "seconds": float(raw["Total time"].removesuffix(" s")),
        "memory_mb": float(raw["Max memory"].removesuffix(" mb")),
    }


RESULTS.mkdir(exist_ok=True)
categories = top_categories(WORK / "timed-10000.txt", TOP_CATEGORIES)
category_set = set(categories)
for size in SIZES:
    project(WORK / f"timed-{size}.txt", WORK / f"timed-top5-{size}.txt", category_set)
project(WORK / "timed-test-10000.txt", WORK / "timed-top5-test-10000.txt", category_set)

train_path = WORK / "timed-top5-10000.txt"
test_path = WORK / "timed-top5-test-10000.txt"
train_sequences = load_sequences(train_path)
test_sequences = load_sequences(test_path)

multi_rows, stability_rows, selected_rows, all_target_rows = [], [], [], {}
for rank, category in enumerate(categories, 1):
    target = category * 4 + 4
    rule_path = RESULTS / f"actionable-target-{rank}-train-rules.txt"
    mining = java_run(train_path, rule_path, target, 5, False)
    rules = [rule for rule in parse_rules(rule_path) if rule["consequent"] == (target,)]
    train_rows = [{"rule": rule, "metrics": evaluate(rule, train_sequences)} for rule in rules]
    test_rows = [{"rule": row["rule"], "metrics": evaluate(row["rule"], test_sequences)} for row in train_rows]
    train_eligible, train_front = frontier(train_rows, DEFAULT_MIN_HITS)
    test_eligible, test_front = frontier(test_rows, DEFAULT_MIN_HITS)
    train_keys = {row["rule"]["key"] for row in train_front}
    test_keys = {row["rule"]["key"] for row in test_front}
    test_by_key = {row["rule"]["key"]: row["metrics"] for row in test_rows}
    train_front_test_valid = sum(test_by_key[key].hits >= DEFAULT_MIN_HITS for key in train_keys)
    pareto_path = RESULTS / f"actionable-target-{rank}-pareto.txt"
    pareto_mining = java_run(train_path, pareto_path, target, 5, True, DEFAULT_MIN_HITS)
    java_keys = {rule["key"] for rule in parse_rules(pareto_path)}
    assert java_keys == train_keys, (target, java_keys ^ train_keys)
    all_target_rows[target] = (train_rows, test_rows)
    multi_rows.append({
        "target_rank": rank,
        "category": category,
        "target_item": target,
        "candidate_rules": len(rules),
        "train_eligible": len(train_eligible),
        "train_frontier": len(train_front),
        "test_eligible": len(test_eligible),
        "test_frontier": len(test_front),
        "frontier_overlap": len(train_keys & test_keys),
        "frontier_jaccard": len(train_keys & test_keys) / len(train_keys | test_keys) if train_keys | test_keys else 1.0,
        "train_front_test_valid": train_front_test_valid,
        "train_front_test_valid_rate": train_front_test_valid / len(train_keys) if train_keys else 1.0,
        "train_front_test_median_confidence": statistics.median(test_by_key[key].confidence for key in train_keys) if train_keys else 0.0,
        "mining_expansions": mining["expansions"],
        "pareto_expansions": pareto_mining["expansions"],
        "pareto_pruned": pareto_mining["pruned"],
    })
    train_by_key = {row["rule"]["key"]: row["metrics"] for row in train_rows}
    for key in sorted(train_keys):
        train_metric, test_metric = train_by_key[key], test_by_key[key]
        selected_rows.append({
            "target_item": target, "rule": key,
            "train_denominator": train_metric.denominator,
            "train_hits": train_metric.hits,
            "train_coverage": train_metric.coverage,
            "train_confidence": train_metric.confidence,
            "test_denominator": test_metric.denominator,
            "test_hits": test_metric.hits,
            "test_coverage": test_metric.coverage,
            "test_confidence": test_metric.confidence,
            "on_test_frontier": key in test_keys,
        })
    for minimum_hits in (3, 5, 10, 20):
        _, train_parameter_front = frontier(train_rows, minimum_hits)
        _, test_parameter_front = frontier(test_rows, minimum_hits)
        train_parameter_keys = {row["rule"]["key"] for row in train_parameter_front}
        test_parameter_keys = {row["rule"]["key"] for row in test_parameter_front}
        union = train_parameter_keys | test_parameter_keys
        stability_rows.append({
            "target_item": target,
            "minimum_hits": minimum_hits,
            "train_frontier": len(train_parameter_keys),
            "test_frontier": len(test_parameter_keys),
            "overlap": len(train_parameter_keys & test_parameter_keys),
            "jaccard": len(train_parameter_keys & test_parameter_keys) / len(union) if union else 1.0,
            "train_front_test_valid_rate": (
                sum(test_by_key[key].hits >= minimum_hits for key in train_parameter_keys) / len(train_parameter_keys)
                if train_parameter_keys else 1.0
            ),
        })

with (RESULTS / "actionable-multitarget-independent.csv").open("w", newline="", encoding="utf-8") as output:
    writer = csv.DictWriter(output, fieldnames=multi_rows[0].keys())
    writer.writeheader(); writer.writerows(multi_rows)
with (RESULTS / "actionable-frontier-stability.csv").open("w", newline="", encoding="utf-8") as output:
    writer = csv.DictWriter(output, fieldnames=stability_rows[0].keys())
    writer.writeheader(); writer.writerows(stability_rows)
with (RESULTS / "actionable-selected-frontiers.csv").open("w", newline="", encoding="utf-8") as output:
    writer = csv.DictWriter(output, fieldnames=selected_rows[0].keys())
    writer.writeheader(); writer.writerows(selected_rows)

# Sensitivity on the most frequent purchase target.
primary = categories[0] * 4 + 4
sensitivity = []
for minimum_lead in (0, 3600, 7200):
    for horizon in (43200, 86400, 172800):
        evaluated = [
            {"rule": row["rule"], "metrics": evaluate(row["rule"], train_sequences, minimum_lead, horizon)}
            for row in all_target_rows[primary][0]
        ]
        for minimum_hits in (3, 5, 10, 20):
            eligible, selected = frontier(evaluated, minimum_hits)
            sensitivity.append({
                "minimum_lead_hours": minimum_lead / 3600,
                "horizon_hours": horizon / 3600,
                "minimum_hits": minimum_hits,
                "eligible_rules": len(eligible),
                "frontier_rules": len(selected),
            })
with (RESULTS / "actionable-parameter-sensitivity.csv").open("w", newline="", encoding="utf-8") as output:
    writer = csv.DictWriter(output, fieldnames=sensitivity[0].keys())
    writer.writeheader(); writer.writerows(sensitivity)

# Ablation: ordinary output -> temporal support -> actionable support -> Pareto.
ablation = []
for target, (train_rows, _) in all_target_rows.items():
    temporal = [
        {"rule": row["rule"], "metrics": evaluate(row["rule"], train_sequences, 0, 86400)}
        for row in train_rows
    ]
    actionable = [
        {"rule": row["rule"], "metrics": evaluate(row["rule"], train_sequences, 3600, 86400)}
        for row in train_rows
    ]
    temporal_valid = sum(row["metrics"].hits >= DEFAULT_MIN_HITS for row in temporal)
    actionable_valid, selected = frontier(actionable, DEFAULT_MIN_HITS)
    ablation.append({
        "target_item": target,
        "ordinary_candidates": len(train_rows),
        "temporal_0_24h_min10": temporal_valid,
        "actionable_1_24h_min10": len(actionable_valid),
        "pareto_frontier": len(selected),
    })
with (RESULTS / "actionable-ablation.csv").open("w", newline="", encoding="utf-8") as output:
    writer = csv.DictWriter(output, fieldnames=ablation[0].keys())
    writer.writeheader(); writer.writerows(ablation)

# Scaling: three alternating pairs at each prefix size for the primary target.
scale_runs = []
for size in SIZES:
    minsup = max(1, math.ceil(size * 0.0005))
    minhits = max(1, math.ceil(size * 0.001))
    database = WORK / f"timed-top5-{size}.txt"
    for repetition in range(3):
        order = (False, True) if repetition % 2 == 0 else (True, False)
        for pareto in order:
            output = WORK / f"full-eval-{size}-{repetition}-{'pareto' if pareto else 'baseline'}.txt"
            stats = java_run(database, output, primary, minsup, pareto, minhits)
            scale_runs.append({
                "users": size, "repetition": repetition,
                "mode": "pareto" if pareto else "baseline", "minsup": minsup, **stats,
            })
with (RESULTS / "actionable-scale-runs.csv").open("w", newline="", encoding="utf-8") as output:
    writer = csv.DictWriter(output, fieldnames=scale_runs[0].keys())
    writer.writeheader(); writer.writerows(scale_runs)

scale_summary = []
for size in SIZES:
    rows = [row for row in scale_runs if row["users"] == size]
    record = {"users": size}
    for mode in ("baseline", "pareto"):
        selected = [row for row in rows if row["mode"] == mode]
        for field in ("rules", "expansions", "pruned", "seconds", "memory_mb"):
            record[f"{mode}_{field}"] = statistics.median(row[field] for row in selected)
    scale_summary.append(record)
with (RESULTS / "actionable-scale-summary.csv").open("w", newline="", encoding="utf-8") as output:
    writer = csv.DictWriter(output, fieldnames=scale_summary[0].keys())
    writer.writeheader(); writer.writerows(scale_summary)

print("categories=", categories)
print("multi_target=", multi_rows)
print("ablation=", ablation)
print("scale=", scale_summary)
