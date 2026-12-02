"""Pivot personal and market clocks into one readable row per TaSRM rule."""

from __future__ import annotations

import csv
from pathlib import Path


INPUT = Path("results/temporal_stability_pilot.csv")
ITEM_MAP = Path("../data/tasrm/item_map.csv")
OUTPUT = Path("results/market_clock_summary.csv")
REPORT = Path("results/market_clock_report.md")
HORIZONS = (6, 24, 48, 72)
BEHAVIOR_NAMES = {"pv": "浏览", "fav": "收藏", "cart": "加购", "buy": "购买"}


def number(value: str) -> float:
    return float(value)


def readable_item(code: int, item_map: dict[int, tuple[str, str]]) -> str:
    behavior, category = item_map[code]
    return f"类别{category}/{BEHAVIOR_NAMES.get(behavior, behavior)}"


def readable_rule(rule: str, item_map: dict[int, tuple[str, str]]) -> str:
    left, right = rule.split(" ==> ")
    left_text = " + ".join(readable_item(int(code), item_map) for code in left.split(","))
    right_text = " + ".join(readable_item(int(code), item_map) for code in right.split(","))
    return f"{left_text} → {right_text}"


with ITEM_MAP.open(newline="") as stream:
    item_map = {
        int(row["code"]): (row["behavior"], row["category_id"])
        for row in csv.DictReader(stream)
    }

with INPUT.open(newline="") as stream:
    raw_rows = list(csv.DictReader(stream))

grouped: dict[tuple[str, str], dict[int, dict[str, str]]] = {}
for row in raw_rows:
    grouped.setdefault((row["source"], row["rule"]), {})[
        int(row["horizon_hours"])
    ] = row

summary = []
for (source, rule), horizons in grouped.items():
    if set(horizons) != set(HORIZONS):
        raise ValueError(f"Incomplete horizons for {rule}")
    first = horizons[HORIZONS[0]]
    row: dict[str, object] = {
        "source": source,
        "rule": rule,
        "readable_rule": readable_rule(rule, item_map),
        "discovery_support": int(first["discovery_support"]),
        "discovery_confidence": number(first["discovery_confidence"]),
        "validation_tasrm_confidence": number(first["validation_tasrm_confidence"]),
        "eligible_users": int(first["eligible_antecedent"]),
        "low_n": int(first["low_n"]),
        "middle_n": int(first["middle_n"]),
        "high_n": int(first["high_n"]),
        "all_environments_n_ge_5": all(
            value["all_environments_n_ge_5"] == "True" for value in horizons.values()
        ),
    }
    for horizon in HORIZONS:
        value = horizons[horizon]
        for field in ("global", "low", "middle", "high"):
            source_field = "global_confidence" if field == "global" else f"{field}_confidence"
            row[f"{field}_{horizon}h"] = number(value[source_field])
        row[f"gap_{horizon}h"] = number(value["environment_gap"])
        row[f"high_low_difference_{horizon}h"] = number(value["high_low_difference"])
        row[f"high_low_p_{horizon}h"] = number(value["high_low_p"])
        row[f"high_low_q_{horizon}h"] = number(value["high_low_q"])

    row["fast_ratio_6h_to_72h"] = (
        number(horizons[6]["global_confidence"])
        / number(horizons[72]["global_confidence"])
        if number(horizons[72]["global_confidence"])
        else float("nan")
    )
    row["late_gain_72h_minus_6h"] = (
        number(horizons[72]["global_confidence"])
        - number(horizons[6]["global_confidence"])
    )
    row["max_environment_gap"] = max(
        number(horizons[horizon]["environment_gap"]) for horizon in HORIZONS
    )
    row["min_high_low_q"] = min(
        number(horizons[horizon]["high_low_q"]) for horizon in HORIZONS
    )
    row["market_difference_detected_fdr_05"] = (
        bool(row["all_environments_n_ge_5"]) and number(row["min_high_low_q"]) <= 0.05
    )
    summary.append(row)

with OUTPUT.open("w", newline="") as stream:
    writer = csv.DictWriter(stream, fieldnames=list(summary[0]))
    writer.writeheader()
    writer.writerows(
        sorted(summary, key=lambda row: float(row["max_environment_gap"]), reverse=True)
    )

adequate = [row for row in summary if bool(row["all_environments_n_ge_5"])]
detected = [row for row in adequate if bool(row["market_difference_detected_fdr_05"])]
ranked = sorted(adequate, key=lambda row: float(row["max_environment_gap"]), reverse=True)
full_rules = [row for row in summary if row["source"] == "full"]

lines = [
    "# 个人时钟与市场时钟先导结果",
    "",
    f"候选规则共 {len(summary)} 条，其中 {len(adequate)} 条在低、中、高市场环境中各有至少 5 名合格用户。多重比较校正后检出市场差异的规则为 {len(detected)} 条。",
    "",
    "所有时间窗口使用同一批用户。市场环境由一组独立的 10,000 名用户估计，并在相同小时之间按活跃用户数划分为低、中、高三档。这里的差异表示关联，不表示市场活跃度导致用户行为。",
    "",
    "## 全词表三条规则",
    "",
    "| 规则 | 合格用户 | 全局6h | 全局24h | 全局48h | 全局72h | 最大环境差异 | 最小校正q值 |",
    "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
]
for row in full_rules:
    lines.append(
        f"| {row['readable_rule']} | {row['eligible_users']} | "
        f"{row['global_6h']:.3f} | {row['global_24h']:.3f} | "
        f"{row['global_48h']:.3f} | {row['global_72h']:.3f} | "
        f"{row['max_environment_gap']:.3f} | {row['min_high_low_q']:.3f} |"
    )

lines.extend(
    [
        "",
        "## 环境差异最大的可检验规则",
        "",
        "| 规则 | 合格用户 | 最大环境差异 | 最小校正q值 |",
        "| --- | ---: | ---: | ---: |",
    ]
)
for row in ranked[:10]:
    lines.append(
        f"| {row['readable_rule']} | {row['eligible_users']} | "
        f"{row['max_environment_gap']:.3f} | {row['min_high_low_q']:.3f} |"
    )

lines.extend(
    [
        "",
        "当前数据没有检出经过多重比较校正的市场环境差异。描述性差异最大的规则主要来自较小样本，因此市场时钟保留为规则稳定性诊断，不进入主挖掘约束。",
        "",
    ]
)
REPORT.write_text("\n".join(lines), encoding="utf-8")

print(
    f"rules={len(summary)} adequate={len(adequate)} detected={len(detected)} "
    f"output={OUTPUT} report={REPORT}"
)
