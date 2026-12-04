"""Pareto pilot for actionable time-aware TaSRM rules.

The pilot fixes one consequent (purchase in category 2735466) and compares
antecedents by coverage, actionable confidence, lead time, and complexity.
Run from experiments/.
"""

from __future__ import annotations

import csv
from pathlib import Path
import re

import numpy as np


DATABASE = Path("work/timed-two-10000.txt")
RULES = Path("results/pareto-fixed-baseline-tb.txt")
OUTPUT = Path("results/pareto-actionability-pilot.csv")
REPORT = Path("results/pareto-actionability-report.md")
TARGET = (10941868,)  # purchase in category 2735466
OBSERVATION_END = 777_600
MAX_HORIZON = 259_200
MIN_LEAD = 3_600
ACTION_HORIZON = 86_400
HORIZONS = (21_600, 86_400, 172_800, 259_200)
MIN_ACTIONABLE_HITS = 5
EPS_COVERAGE = 0.001  # 0.1 percentage point
EPS_CONFIDENCE = 0.01  # 1 percentage point
EPS_LEAD_HOURS = 0.5
LINE = re.compile(
    r"([\d,]+) ==> ([\d,]+) #SUP: (\d+) #CONF: ([^ ]+) "
    r"#TDEN: (\d+) #TSUP: ([\d,]+) #TCONF: ([\d.,Ee-]+)"
)
BEHAVIORS = ("浏览", "收藏", "加购", "购买")


def decode(item: int) -> str:
    category, behavior = divmod(item - 1, 4)
    label = "A" if category == 2_735_466 else "B"
    return f"{BEHAVIORS[behavior]}{label}"


def load_sequences() -> list[list[tuple[int, set[int]]]]:
    sequences = []
    for line in DATABASE.read_text(encoding="utf-8").splitlines():
        sequence = []
        timestamp = None
        itemset = set()
        for token in line.split():
            if token.startswith("<"):
                timestamp = int(token[1:-1])
            elif token == "-1":
                sequence.append((timestamp, itemset))
                timestamp = None
                itemset = set()
            elif token == "-2":
                break
            else:
                itemset.add(int(token))
        sequences.append(sequence)
    return sequences


def completion(sequence, items, start=0):
    positions = []
    for item in items:
        position = next(
            (
                index
                for index in range(start, len(sequence))
                if item in sequence[index][1]
            ),
            None,
        )
        if position is None:
            return None
        positions.append(position)
    return max(positions)


def load_rules():
    result = []
    for text in RULES.read_text(encoding="utf-8").splitlines():
        match = LINE.fullmatch(text)
        if match is None:
            raise AssertionError(text)
        left, right, support, confidence, denominator, temporal_support, _ = (
            match.groups()
        )
        consequent = tuple(map(int, right.split(",")))
        if consequent != TARGET:
            continue
        result.append(
            {
                "antecedent": tuple(map(int, left.split(","))),
                "support": int(support),
                "confidence": float(confidence),
                "expected_denominator": int(denominator),
                "expected_temporal_support": tuple(
                    map(int, temporal_support.split(","))
                ),
            }
        )
    return result


def dominates(left, right):
    no_worse = (
        left["coverage"] >= right["coverage"]
        and left["actionable_confidence"] >= right["actionable_confidence"]
        and left["lead_q25_hours"] >= right["lead_q25_hours"]
        and left["complexity"] <= right["complexity"]
    )
    strictly_better = (
        left["coverage"] > right["coverage"]
        or left["actionable_confidence"] > right["actionable_confidence"]
        or left["lead_q25_hours"] > right["lead_q25_hours"]
        or left["complexity"] < right["complexity"]
    )
    return no_worse and strictly_better


def practically_dominates(left, right):
    """Epsilon dominance: ignore improvements too small to matter in practice."""
    no_worse = (
        left["coverage"] >= right["coverage"] - EPS_COVERAGE
        and left["actionable_confidence"]
        >= right["actionable_confidence"] - EPS_CONFIDENCE
        and left["lead_q25_hours"]
        >= right["lead_q25_hours"] - EPS_LEAD_HOURS
        and left["complexity"] <= right["complexity"]
    )
    meaningfully_better = (
        left["coverage"] > right["coverage"] + EPS_COVERAGE
        or left["actionable_confidence"]
        > right["actionable_confidence"] + EPS_CONFIDENCE
        or left["lead_q25_hours"]
        > right["lead_q25_hours"] + EPS_LEAD_HOURS
        or left["complexity"] < right["complexity"]
    )
    return no_worse and meaningfully_better


sequences = load_sequences()
rules = load_rules()
latest_anchor = OBSERVATION_END - MAX_HORIZON

for rule in rules:
    delays = []
    denominator = 0
    temporal_support = [0] * len(HORIZONS)
    for sequence in sequences:
        anchor = completion(sequence, rule["antecedent"])
        if anchor is None or sequence[anchor][0] > latest_anchor:
            continue
        denominator += 1
        outcome = completion(sequence, TARGET, anchor + 1)
        if outcome is None:
            continue
        delay = sequence[outcome][0] - sequence[anchor][0]
        delays.append(delay)
        for index, horizon in enumerate(HORIZONS):
            temporal_support[index] += delay <= horizon

    assert denominator == rule["expected_denominator"], rule["antecedent"]
    assert tuple(temporal_support) == rule["expected_temporal_support"], (
        rule["antecedent"],
        temporal_support,
        rule["expected_temporal_support"],
    )
    within_24h = [delay for delay in delays if delay <= ACTION_HORIZON]
    actionable = [
        delay for delay in delays if MIN_LEAD <= delay <= ACTION_HORIZON
    ]
    rule.update(
        {
            "rule": ",".join(map(str, rule["antecedent"])) + " ==> 10941868",
            "readable_rule": ",".join(map(decode, rule["antecedent"]))
            + " → 购买A",
            "complexity": len(rule["antecedent"]),
            "denominator": denominator,
            "coverage": denominator / len(sequences),
            "confidence_24h": len(within_24h) / denominator,
            "too_fast_confidence": (
                sum(delay < MIN_LEAD for delay in delays) / denominator
            ),
            "actionable_confidence": len(actionable) / denominator,
            "actionable_hits": len(actionable),
            "lead_q25_hours": (
                float(np.percentile(actionable, 25)) / 3_600
                if actionable
                else 0.0
            ),
            "lead_median_hours": (
                float(np.median(actionable)) / 3_600
                if actionable
                else 0.0
            ),
        }
    )

for rule in rules:
    dominators = [
        candidate["readable_rule"]
        for candidate in rules
        if candidate is not rule and dominates(candidate, rule)
    ]
    rule["pareto"] = not dominators
    rule["dominated_by"] = " | ".join(dominators)

reliable = [rule for rule in rules if rule["actionable_hits"] >= MIN_ACTIONABLE_HITS]
for rule in rules:
    practical_dominators = [
        candidate["readable_rule"]
        for candidate in reliable
        if candidate is not rule and practically_dominates(candidate, rule)
    ]
    rule["reliable"] = rule in reliable
    rule["practical_pareto"] = rule in reliable and not practical_dominators
    rule["practically_dominated_by"] = " | ".join(practical_dominators)

fields = (
    "rule",
    "readable_rule",
    "complexity",
    "support",
    "confidence",
    "denominator",
    "coverage",
    "confidence_24h",
    "too_fast_confidence",
    "actionable_confidence",
    "actionable_hits",
    "lead_q25_hours",
    "lead_median_hours",
    "pareto",
    "dominated_by",
    "reliable",
    "practical_pareto",
    "practically_dominated_by",
)
with OUTPUT.open("w", newline="", encoding="utf-8") as output:
    writer = csv.DictWriter(output, fieldnames=fields)
    writer.writeheader()
    writer.writerows({field: rule[field] for field in fields} for rule in rules)

frontier = [rule for rule in rules if rule["pareto"]]
practical_frontier = [rule for rule in rules if rule["practical_pareto"]]
rows = [
    "# 可行动规则帕累托先导实验",
    "",
    f"- 固定后件：购买A（{TARGET[0]}）",
    f"- 候选规则：{len(rules)} 条",
    f"- 帕累托前沿：{len(frontier)} 条",
    f"- 可靠候选：{len(reliable)} 条（至少 {MIN_ACTIONABLE_HITS} 个可行动命中）",
    f"- 实用前沿：{len(practical_frontier)} 条",
    "- 行动窗口：前件完成至少 1 小时后、24 小时内购买",
    "- 目标：最大化覆盖率、可行动置信度、有效命中的25%提前量，最小化前件长度",
    "- 实用前沿忽略小于 0.1 个百分点覆盖率、1 个百分点置信度、0.5 小时提前量的差异",
    "",
    "| 规则 | 覆盖率 | 可行动置信度 | 命中数 | 提前量Q25 | 前件长度 | 原始前沿 | 实用前沿 |",
    "| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |",
]
for rule in sorted(
    rules,
    key=lambda value: (
        not value["pareto"],
        -value["actionable_confidence"],
        -value["coverage"],
    ),
):
    rows.append(
        f"| {rule['readable_rule']} | {rule['coverage']:.2%} | "
        f"{rule['actionable_confidence']:.2%} | "
        f"{rule['actionable_hits']} | "
        f"{rule['lead_q25_hours']:.2f}h | {rule['complexity']} | "
        f"{'是' if rule['pareto'] else '否'} | "
        f"{'是' if rule['practical_pareto'] else '否'} |"
    )
REPORT.write_text("\n".join(rows) + "\n", encoding="utf-8")
print(f"rules={len(rules)} frontier={len(frontier)}")
print(
    f"reliable={len(reliable)} practical_frontier={len(practical_frontier)}"
)
for rule in practical_frontier:
    print(
        rule["readable_rule"],
        f"coverage={rule['coverage']:.2%}",
        f"actionable={rule['actionable_confidence']:.2%}",
        f"q25={rule['lead_q25_hours']:.2f}h",
        f"length={rule['complexity']}",
    )
