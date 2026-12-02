"""Held-out temporal stability pilot for TaSRM rules on the TB dataset.

Rules are discovered on the first 10,000 users from the established seed-649
sample and evaluated on the next 10,000 users.  A disjoint 10,000-user sample
defines the market-activity environment.  Each eligible validation user gets
the same 24-hour outcome window after completing a rule antecedent.

Run from experiments/:
    python temporal_stability_pilot.py
"""

from __future__ import annotations

import csv
from collections import defaultdict
from dataclasses import dataclass
import math
from pathlib import Path
import random
import re

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq


RAW = Path("../data/raw/user_behavior.parquet")
RULE_FILES = {
    "full": Path("results/sweep-10000-220-V3.txt"),
    "two_category_left": Path("results/left-10000-8-V3.txt"),
}
RESULT = Path("results/temporal_stability_pilot.csv")
MARKET_RESULT = Path("results/temporal_stability_market.csv")
START = np.datetime64("2017-11-24T16:00:00", "us").astype(np.int64)
END = np.datetime64("2017-12-03T16:00:00", "us").astype(np.int64)
HOUR_US = 3_600_000_000
HORIZONS_HOURS = (6, 24, 48, 72)
MAX_HORIZON_US = max(HORIZONS_HOURS) * HOUR_US
SAMPLE_SEED = 649
MARKET_SEED = 650
BOOTSTRAP_SEED = 651
COHORT_SIZE = 10_000
BOOTSTRAPS = 10_000
MIN_ENV_DENOMINATOR = 5
BEHAVIORS = pa.array(["pv", "fav", "cart", "buy"])
RULE_PATTERN = re.compile(
    r"([\d,]+) ==> ([\d,]+) #SUP: (\d+) #CONF: (.*)"
)


@dataclass(frozen=True)
class Rule:
    source: str
    antecedent: tuple[int, ...]
    consequent: tuple[int, ...]
    discovery_support: int
    discovery_confidence: float

    @property
    def text(self) -> str:
        left = ",".join(map(str, self.antecedent))
        right = ",".join(map(str, self.consequent))
        return f"{left} ==> {right}"


def in_window(timestamp: np.ndarray) -> np.ndarray:
    return (timestamp >= START) & (timestamp < END)


def read_rules() -> list[Rule]:
    rules: dict[tuple[tuple[int, ...], tuple[int, ...]], Rule] = {}
    for source, path in RULE_FILES.items():
        for line in path.read_text().splitlines():
            match = RULE_PATTERN.fullmatch(line)
            if match is None:
                raise ValueError(f"Cannot parse rule: {line}")
            left, right, support, confidence = match.groups()
            rule = Rule(
                source,
                tuple(map(int, left.split(","))),
                tuple(map(int, right.split(","))),
                int(support),
                float(confidence),
            )
            rules[rule.antecedent, rule.consequent] = rule
    return list(rules.values())


def sample_cohorts(
    source: pq.ParquetFile,
) -> tuple[np.ndarray, np.ndarray]:
    users: set[int] = set()
    for batch in source.iter_batches(
        batch_size=1_000_000, columns=["user_id", "event_at"]
    ):
        timestamp = batch.column(1).to_numpy().astype("datetime64[us]").astype(np.int64)
        user = batch.column(0).to_numpy()
        users.update(np.unique(user[in_window(timestamp)]).tolist())

    ordered = np.asarray(sorted(users), dtype=np.int64)
    sample_positions = random.Random(SAMPLE_SEED).sample(
        range(len(ordered)), 2 * COHORT_SIZE
    )
    validation = ordered[np.asarray(sample_positions[COHORT_SIZE:])]

    used = np.zeros(len(ordered), dtype=bool)
    used[np.asarray(sample_positions)] = True
    remaining_positions = np.flatnonzero(~used)
    market_offsets = random.Random(MARKET_SEED).sample(
        range(len(remaining_positions)), COHORT_SIZE
    )
    market = ordered[remaining_positions[np.asarray(market_offsets)]]
    return np.sort(validation), np.sort(market)


def scan_events(
    source: pq.ParquetFile,
    validation_users: np.ndarray,
    market_users: np.ndarray,
    relevant_codes: np.ndarray,
) -> tuple[
    np.ndarray,
    np.ndarray,
    np.ndarray,
    np.ndarray,
    np.ndarray,
    np.ndarray,
    np.ndarray,
]:
    validation_event_users: list[np.ndarray] = []
    validation_codes: list[np.ndarray] = []
    validation_times: list[np.ndarray] = []
    market_event_users: list[np.ndarray] = []
    market_times: list[np.ndarray] = []
    market_actions: list[np.ndarray] = []
    validation_activity = np.zeros(len(validation_users), dtype=np.int64)

    for batch in source.iter_batches(
        batch_size=500_000,
        columns=["user_id", "category_id", "behavior", "event_at"],
    ):
        user = batch.column(0).to_numpy()
        category = batch.column(1).to_numpy()
        timestamp = (
            batch.column(3).to_numpy().astype("datetime64[us]").astype(np.int64)
        )
        action = pc.fill_null(
            pc.index_in(batch.column(2), value_set=BEHAVIORS), -1
        ).to_numpy()
        window = in_window(timestamp)

        validation_mask = window & np.isin(user, validation_users)
        if np.any(validation_mask):
            validation_batch_users = user[validation_mask]
            positions = np.searchsorted(validation_users, validation_batch_users)
            validation_activity += np.bincount(
                positions, minlength=len(validation_users)
            )
            validation_batch_actions = action[validation_mask]
            codes = (
                category[validation_mask] * 4 + validation_batch_actions + 1
            )
            relevant = (validation_batch_actions >= 0) & np.isin(
                codes, relevant_codes
            )
            if np.any(relevant):
                validation_event_users.append(validation_batch_users[relevant])
                validation_codes.append(codes[relevant])
                validation_times.append(timestamp[validation_mask][relevant])

        market_mask = window & np.isin(user, market_users)
        if np.any(market_mask):
            market_event_users.append(user[market_mask])
            market_times.append(timestamp[market_mask])
            market_actions.append(action[market_mask])

    return (
        np.concatenate(validation_event_users),
        np.concatenate(validation_codes),
        np.concatenate(validation_times),
        validation_activity,
        np.concatenate(market_event_users),
        np.concatenate(market_times),
        np.concatenate(market_actions),
    )


def unique_users_per_hour(
    user: np.ndarray, timestamp: np.ndarray, keep: np.ndarray | None = None
) -> np.ndarray:
    if keep is not None:
        user = user[keep]
        timestamp = timestamp[keep]
    hour = (timestamp - START) // HOUR_US
    modulus = int(user.max()) + 1
    encoded = hour * modulus + user
    unique = np.unique(encoded)
    return np.bincount(unique // modulus, minlength=216)


def market_environments(
    user: np.ndarray, timestamp: np.ndarray, action: np.ndarray
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    active = unique_users_per_hour(user, timestamp)
    cart = unique_users_per_hour(user, timestamp, action == 2)
    buy = unique_users_per_hour(user, timestamp, action == 3)
    environment = np.empty(216, dtype=np.int8)

    # Compare each local clock hour only with the same hour on the other days.
    # This controls the strong time-of-day rhythm without estimating a model.
    for hour_of_day in range(24):
        indices = hour_of_day + 24 * np.arange(9)
        order = indices[np.argsort(active[indices], kind="stable")]
        environment[order[:3]] = 0
        environment[order[3:6]] = 1
        environment[order[6:]] = 2
    return active, cart, buy, environment


def occurrences_by_user(
    user: np.ndarray, code: np.ndarray, timestamp: np.ndarray
) -> dict[int, dict[int, np.ndarray]]:
    result: dict[int, dict[int, list[int]]] = defaultdict(lambda: defaultdict(list))
    for user_id, item, time in zip(user.tolist(), code.tolist(), timestamp.tolist()):
        result[user_id][item].append(time)
    return {
        user_id: {
            item: np.asarray(sorted(times), dtype=np.int64)
            for item, times in items.items()
        }
        for user_id, items in result.items()
    }


def next_completion(
    items: tuple[int, ...],
    occurrences: dict[int, np.ndarray],
    anchor: int,
) -> int | None:
    completion = anchor
    for item in items:
        times = occurrences.get(item)
        if times is None:
            return None
        position = np.searchsorted(times, anchor, side="right")
        if position == len(times):
            return None
        completion = max(completion, int(times[position]))
    return completion


def confidence(successes: int, denominator: int) -> float:
    return successes / denominator if denominator else float("nan")


def fisher_two_sided(
    high_success: int, high_total: int, low_success: int, low_total: int
) -> float:
    """Exact conditional two-sided p-value for the high/low 2x2 table."""
    total = high_total + low_total
    successes = high_success + low_success
    observed_log_p = (
        math.lgamma(successes + 1)
        - math.lgamma(high_success + 1)
        - math.lgamma(successes - high_success + 1)
        + math.lgamma(total - successes + 1)
        - math.lgamma(high_total - high_success + 1)
        - math.lgamma(total - successes - high_total + high_success + 1)
        - math.lgamma(total + 1)
        + math.lgamma(high_total + 1)
        + math.lgamma(total - high_total + 1)
    )
    lower = max(0, high_total - (total - successes))
    upper = min(high_total, successes)
    probability = 0.0
    for value in range(lower, upper + 1):
        log_p = (
            math.lgamma(successes + 1)
            - math.lgamma(value + 1)
            - math.lgamma(successes - value + 1)
            + math.lgamma(total - successes + 1)
            - math.lgamma(high_total - value + 1)
            - math.lgamma(total - successes - high_total + value + 1)
            - math.lgamma(total + 1)
            + math.lgamma(high_total + 1)
            + math.lgamma(total - high_total + 1)
        )
        if log_p <= observed_log_p + 1e-12:
            probability += math.exp(log_p)
    return min(probability, 1.0)


def bh_qvalues(p_values: list[float]) -> list[float]:
    order = np.argsort(p_values)
    ranked = np.asarray(p_values)[order]
    adjusted = np.minimum.accumulate(
        (ranked * len(ranked) / np.arange(1, len(ranked) + 1))[::-1]
    )[::-1]
    result = np.empty(len(ranked))
    result[order] = np.minimum(adjusted, 1)
    return result.tolist()


def evaluate_rule(
    rule: Rule,
    occurrences: dict[int, dict[int, np.ndarray]],
    validation_users: np.ndarray,
    validation_activity: np.ndarray,
    environment: np.ndarray,
    rng: np.random.Generator,
    horizon_hours: int,
) -> dict[str, object]:
    horizon_us = horizon_hours * HOUR_US
    original_denominator = 0
    original_support = 0
    env_successes = np.zeros(3, dtype=np.int64)
    env_denominators = np.zeros(3, dtype=np.int64)
    env_activity: list[list[int]] = [[], [], []]

    for user_position, user_id in enumerate(validation_users.tolist()):
        user_occurrences = occurrences.get(user_id)
        if user_occurrences is None:
            continue
        antecedent_times = [user_occurrences.get(item) for item in rule.antecedent]
        if any(times is None for times in antecedent_times):
            continue
        anchor = max(int(times[0]) for times in antecedent_times if times is not None)
        original_denominator += 1
        completion = next_completion(rule.consequent, user_occurrences, anchor)
        if completion is not None:
            original_support += 1

        # Every horizon uses the same cohort so confidence values form a
        # comparable cumulative curve rather than changing their denominator.
        if anchor > END - MAX_HORIZON_US:
            continue
        anchor_hour = int((anchor - START) // HOUR_US)
        env = int(environment[anchor_hour])
        env_denominators[env] += 1
        env_activity[env].append(int(validation_activity[user_position]))
        if completion is not None and completion <= anchor + horizon_us:
            env_successes[env] += 1

    fixed_denominator = int(env_denominators.sum())
    fixed_successes = int(env_successes.sum())
    env_confidence = np.divide(
        env_successes,
        env_denominators,
        out=np.full(3, np.nan),
        where=env_denominators > 0,
    )
    adequate = bool(np.all(env_denominators >= MIN_ENV_DENOMINATOR))
    robust_confidence = float(np.min(env_confidence)) if adequate else float("nan")
    gap = float(np.max(env_confidence) - np.min(env_confidence)) if adequate else float("nan")

    low_n, high_n = int(env_denominators[0]), int(env_denominators[2])
    low_p, high_p = env_confidence[0], env_confidence[2]
    if low_n and high_n:
        bootstrap_difference = (
            rng.binomial(high_n, high_p, size=BOOTSTRAPS) / high_n
            - rng.binomial(low_n, low_p, size=BOOTSTRAPS) / low_n
        )
        difference_low, difference_high = np.quantile(
            bootstrap_difference, [0.025, 0.975]
        )
        high_low_difference = float(high_p - low_p)
        high_low_p = fisher_two_sided(
            int(env_successes[2]), high_n, int(env_successes[0]), low_n
        )
    else:
        difference_low = difference_high = high_low_difference = float("nan")
        high_low_p = float("nan")

    labels = ("low", "middle", "high")
    row: dict[str, object] = {
        "source": rule.source,
        "rule": rule.text,
        "horizon_hours": horizon_hours,
        "discovery_support": rule.discovery_support,
        "discovery_confidence": rule.discovery_confidence,
        "validation_tasrm_antecedent": original_denominator,
        "validation_tasrm_support": original_support,
        "validation_tasrm_confidence": confidence(
            original_support, original_denominator
        ),
        "eligible_antecedent": fixed_denominator,
        "success": fixed_successes,
        "global_confidence": confidence(fixed_successes, fixed_denominator),
        "robust_confidence": robust_confidence,
        "environment_gap": gap,
        "high_low_difference": high_low_difference,
        "high_low_ci_low": float(difference_low),
        "high_low_ci_high": float(difference_high),
        "high_low_p": high_low_p,
        "high_low_q": float("nan"),
        "all_environments_n_ge_5": adequate,
    }
    for env, label in enumerate(labels):
        row[f"{label}_n"] = int(env_denominators[env])
        row[f"{label}_success"] = int(env_successes[env])
        row[f"{label}_confidence"] = float(env_confidence[env])
        row[f"{label}_mean_user_activity"] = (
            float(np.mean(env_activity[env])) if env_activity[env] else float("nan")
        )
    return row


def top_overlap(
    rows: list[dict[str, object]], source: str, horizon_hours: int, k: int = 10
) -> float:
    eligible = [
        row
        for row in rows
        if row["source"] == source
        and int(row["horizon_hours"]) == horizon_hours
        and bool(row["all_environments_n_ge_5"])
    ]
    if not eligible:
        return float("nan")
    k = min(k, len(eligible))
    global_top = {
        row["rule"]
        for row in sorted(
            eligible, key=lambda row: float(row["global_confidence"]), reverse=True
        )[:k]
    }
    robust_top = {
        row["rule"]
        for row in sorted(
            eligible, key=lambda row: float(row["robust_confidence"]), reverse=True
        )[:k]
    }
    return len(global_top & robust_top) / k


def main() -> None:
    rules = read_rules()
    relevant_codes = np.asarray(
        sorted({item for rule in rules for item in rule.antecedent + rule.consequent}),
        dtype=np.int64,
    )
    source = pq.ParquetFile(RAW)
    validation_users, market_users = sample_cohorts(source)
    (
        event_users,
        event_codes,
        event_times,
        validation_activity,
        market_event_users,
        market_times,
        market_actions,
    ) = scan_events(
        source, validation_users, market_users, relevant_codes
    )
    active, cart, buy, environment = market_environments(
        market_event_users, market_times, market_actions
    )
    occurrences = occurrences_by_user(event_users, event_codes, event_times)
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    rows = [
        evaluate_rule(
            rule,
            occurrences,
            validation_users,
            validation_activity,
            environment,
            rng,
            horizon_hours,
        )
        for horizon_hours in HORIZONS_HOURS
        for rule in rules
    ]
    tested = [
        index
        for index, row in enumerate(rows)
        if bool(row["all_environments_n_ge_5"])
        and math.isfinite(float(row["high_low_p"]))
    ]
    adjusted = bh_qvalues([float(rows[index]["high_low_p"]) for index in tested])
    for index, q_value in zip(tested, adjusted):
        rows[index]["high_low_q"] = q_value

    RESULT.parent.mkdir(exist_ok=True)
    with RESULT.open("w", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    with MARKET_RESULT.open("w", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(
            ["hour_index", "day", "hour_of_day", "active_users", "cart_users", "buy_users", "environment"]
        )
        labels = ("low", "middle", "high")
        for hour in range(216):
            writer.writerow(
                [
                    hour,
                    hour // 24 + 1,
                    hour % 24,
                    int(active[hour]),
                    int(cart[hour]),
                    int(buy[hour]),
                    labels[int(environment[hour])],
                ]
            )

    adequate = sum(bool(row["all_environments_n_ge_5"]) for row in rows)
    print(
        f"rules={len(rows)} adequate_rules={adequate} "
        f"validation_users={len(validation_users)} market_users={len(market_users)}"
    )
    for horizon_hours in HORIZONS_HOURS:
        for source_name in RULE_FILES:
            print(
                f"horizon={horizon_hours}h {source_name}_top10_overlap="
                f"{top_overlap(rows, source_name, horizon_hours):.3f}"
            )
    for row in sorted(
        (row for row in rows if bool(row["all_environments_n_ge_5"])),
        key=lambda row: float(row["environment_gap"]),
        reverse=True,
    )[:10]:
        print(
            row["source"],
            row["rule"],
            f"horizon={row['horizon_hours']}h",
            f"eligible={row['eligible_antecedent']}",
            f"global={row['global_confidence']:.3f}",
            f"robust={row['robust_confidence']:.3f}",
            f"gap={row['environment_gap']:.3f}",
            f"high-low CI=[{row['high_low_ci_low']:.3f}, {row['high_low_ci_high']:.3f}]",
        )


if __name__ == "__main__":
    main()
