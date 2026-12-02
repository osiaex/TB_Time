"""Test whether cart-to-buy paths share a category-specific calendar rhythm.

The personal clock is preserved: a user supports a category when a cart event is
followed by a buy event in the nine-day observation window.  The market clock is
measured by the day on which that path first reaches a buy event.

Run from experiments/:
    python dual_clock_pilot.py
"""

from __future__ import annotations

import csv
from collections import defaultdict
from pathlib import Path
import random

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq


RAW = Path("../data/raw/user_behavior.parquet")
RESULT = Path("results/dual_clock_pilot.csv")
DAILY_RESULT = Path("results/dual_clock_daily.csv")
START = np.datetime64("2017-11-24T16:00:00", "us")
END = np.datetime64("2017-12-03T16:00:00", "us")
DAY_US = 86_400_000_000
SAMPLE_SIZE = 20_000
MIN_SUPPORT = 20
PERMUTATIONS = 20_000
SEED = 649


def in_window(timestamp: np.ndarray) -> np.ndarray:
    return (timestamp >= START) & (timestamp < END)


def sampled_users(source: pq.ParquetFile) -> np.ndarray:
    users: set[int] = set()
    for batch in source.iter_batches(
        batch_size=1_000_000, columns=["user_id", "event_at"]
    ):
        timestamp = batch.column(1).to_numpy().astype("datetime64[us]")
        user = batch.column(0).to_numpy()
        users.update(np.unique(user[in_window(timestamp)]).tolist())

    ordered = np.asarray(sorted(users), dtype=np.int64)
    positions = random.Random(SEED).sample(range(len(ordered)), SAMPLE_SIZE)
    return ordered[np.asarray(positions)]


def cart_buy_rows(
    source: pq.ParquetFile, selected_users: np.ndarray
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    selected_users = np.sort(selected_users)
    users: list[np.ndarray] = []
    categories: list[np.ndarray] = []
    actions: list[np.ndarray] = []
    timestamps: list[np.ndarray] = []

    for batch in source.iter_batches(
        batch_size=500_000,
        columns=["user_id", "category_id", "behavior", "event_at"],
    ):
        user = batch.column(0).to_numpy()
        timestamp = batch.column(3).to_numpy().astype("datetime64[us]")
        action = pc.fill_null(
            pc.index_in(batch.column(2), value_set=pa.array(["cart", "buy"])),
            -1,
        ).to_numpy()
        keep = (
            in_window(timestamp)
            & np.isin(user, selected_users, assume_unique=False)
            & (action >= 0)
        )
        if np.any(keep):
            users.append(user[keep])
            categories.append(batch.column(1).to_numpy()[keep])
            actions.append(action[keep])
            timestamps.append(timestamp[keep].astype(np.int64))

    return tuple(
        np.concatenate(parts) for parts in (users, categories, actions, timestamps)
    )


def first_cart_to_buy_witnesses(
    user: np.ndarray,
    category: np.ndarray,
    action: np.ndarray,
    timestamp: np.ndarray,
) -> dict[int, np.ndarray]:
    order = np.lexsort((action, timestamp, category, user))
    user, category, action, timestamp = (
        values[order] for values in (user, category, action, timestamp)
    )
    boundaries = np.flatnonzero((user[1:] != user[:-1]) | (category[1:] != category[:-1])) + 1
    witnesses: dict[int, list[int]] = defaultdict(list)

    for indices in np.split(np.arange(len(user)), boundaries):
        first_cart_time: int | None = None
        for index in indices:
            if action[index] == 0:
                if first_cart_time is None:
                    first_cart_time = int(timestamp[index])
            elif first_cart_time is not None and timestamp[index] > first_cart_time:
                witnesses[int(category[index])].append(int(timestamp[index]))
                break

    return {
        category_id: np.asarray(times, dtype=np.int64)
        for category_id, times in witnesses.items()
    }


def deviance(counts: np.ndarray, probabilities: np.ndarray) -> float:
    expected = counts.sum() * probabilities
    positive = counts > 0
    return float(2 * np.sum(counts[positive] * np.log(counts[positive] / expected[positive])))


def empirical_p(null: np.ndarray, observed: float) -> float:
    return float((1 + np.count_nonzero(null >= observed)) / (len(null) + 1))


def bh_qvalues(p_values: list[float]) -> list[float]:
    order = np.argsort(p_values)
    ranked = np.asarray(p_values)[order]
    adjusted = np.minimum.accumulate(
        (ranked * len(ranked) / np.arange(1, len(ranked) + 1))[::-1]
    )[::-1]
    result = np.empty(len(ranked))
    result[order] = np.minimum(adjusted, 1)
    return result.tolist()


def main() -> None:
    source = pq.ParquetFile(RAW)
    selected = sampled_users(source)
    user, category, action, timestamp = cart_buy_rows(source, selected)
    witnesses = first_cart_to_buy_witnesses(user, category, action, timestamp)

    start_us = START.astype(np.int64)
    daily = {
        category_id: np.bincount((times - start_us) // DAY_US, minlength=9)
        for category_id, times in witnesses.items()
    }
    eligible = sorted(
        (category_id for category_id, counts in daily.items() if counts.sum() >= MIN_SUPPORT),
        key=lambda category_id: (-daily[category_id].sum(), category_id),
    )
    pooled = np.sum([daily[category_id] for category_id in eligible], axis=0)
    market_probabilities = pooled / pooled.sum()
    uniform_probabilities = np.full(9, 1 / 9)
    rng = np.random.default_rng(SEED)

    rows = []
    for category_id in eligible:
        counts = daily[category_id]
        support = int(counts.sum())
        market_score = deviance(counts, market_probabilities)
        uniform_score = deviance(counts, uniform_probabilities)
        market_null = np.asarray(
            [
                deviance(sample, market_probabilities)
                for sample in rng.multinomial(
                    support, market_probabilities, size=PERMUTATIONS
                )
            ]
        )
        uniform_null = np.asarray(
            [
                deviance(sample, uniform_probabilities)
                for sample in rng.multinomial(
                    support, uniform_probabilities, size=PERMUTATIONS
                )
            ]
        )
        rows.append(
            {
                "category_id": category_id,
                "support": support,
                "peak_day": int(np.argmax(counts)) + 1,
                "peak_count": int(np.max(counts)),
                "market_deviance": market_score,
                "market_p": empirical_p(market_null, market_score),
                "uniform_deviance": uniform_score,
                "uniform_p": empirical_p(uniform_null, uniform_score),
            }
        )

    market_q = bh_qvalues([row["market_p"] for row in rows])
    uniform_q = bh_qvalues([row["uniform_p"] for row in rows])
    for row, mq, uq in zip(rows, market_q, uniform_q):
        row["market_q"] = mq
        row["uniform_q"] = uq

    RESULT.parent.mkdir(exist_ok=True)
    columns = list(rows[0])
    with RESULT.open("w", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=columns)
        writer.writeheader()
        writer.writerows(sorted(rows, key=lambda row: (row["market_q"], -row["market_deviance"])))

    with DAILY_RESULT.open("w", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(["category_id", *[f"day_{day}" for day in range(1, 10)]])
        writer.writerow(["ALL_ELIGIBLE", *pooled.tolist()])
        for category_id in eligible:
            writer.writerow([category_id, *daily[category_id].tolist()])

    significant = sum(row["market_q"] <= 0.05 for row in rows)
    print(f"sample_users={len(selected)} cart_buy_rows={len(user)}")
    print(f"eligible_categories={len(rows)} market_q_le_0.05={significant}")
    for row in sorted(rows, key=lambda row: (row["market_q"], -row["market_deviance"]))[:10]:
        print(row)


if __name__ == "__main__":
    main()
