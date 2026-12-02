"""Exhaustive check for common-cohort temporal profiles on a tiny database."""

from itertools import combinations
from pathlib import Path
import random
import re
import subprocess

from benchmark import JAVA, WORK


SEQUENCES = [
    [(0, {1}), (4, {2}), (9, {3}), (25, {4})],
    [(2, {1, 2}), (15, {3}), (40, {4, 5})],
    [(5, {2}), (20, {1, 3}), (28, {4})],
    [(60, {1}), (75, {2, 3}), (90, {4})],
    [(72, {1, 2}), (80, {3, 4})],
]
HORIZONS = (10, 30)
OBSERVATION_END = 100
LINE = re.compile(
    r"([\d,]+) ==> ([\d,]+) #SUP: (\d+) #CONF: ([^ ]+) "
    r"#TDEN: (\d+) #TSUP: ([\d,]+) #TCONF: ([\d.,Ee-]+)"
)


def subsets(items):
    return [
        subset
        for size in range(1, len(items) + 1)
        for subset in combinations(items, size)
    ]


def positions(sequence, items, start=0):
    found = []
    for item in items:
        position = next(
            (index for index in range(start, len(sequence)) if item in sequence[index][1]),
            None,
        )
        if position is None:
            return None
        found.append(position)
    return max(found)


def expected_rules(sequences=SEQUENCES):
    expected = {}
    for antecedent in subsets(range(1, 6)):
        for consequent in subsets(sorted(set(range(1, 6)) - set(antecedent))):
            antecedent_count = support = denominator = 0
            temporal_support = [0] * len(HORIZONS)
            for sequence in sequences:
                anchor = positions(sequence, antecedent)
                if anchor is None:
                    continue
                antecedent_count += 1
                completion = positions(sequence, consequent, anchor + 1)
                if completion is not None:
                    support += 1
                anchor_time = sequence[anchor][0]
                if anchor_time > OBSERVATION_END - max(HORIZONS):
                    continue
                denominator += 1
                if completion is not None:
                    delay = sequence[completion][0] - anchor_time
                    for index, horizon in enumerate(HORIZONS):
                        temporal_support[index] += delay <= horizon
            if support >= 1:
                expected[antecedent, consequent] = (
                    support,
                    support / antecedent_count,
                    denominator,
                    tuple(temporal_support),
                    tuple(value / denominator if denominator else 0 for value in temporal_support),
                )
    return expected


def parse(path):
    actual = {}
    for line in path.read_text().splitlines():
        match = LINE.fullmatch(line)
        if match is None:
            raise AssertionError(line)
        left, right, support, confidence, denominator, temporal_support, temporal_confidence = match.groups()
        actual[tuple(map(int, left.split(","))), tuple(map(int, right.split(",")))] = (
            int(support),
            float(confidence),
            int(denominator),
            tuple(map(int, temporal_support.split(","))),
            tuple(map(float, temporal_confidence.split(","))),
        )
    return actual


def run(
    constraint=False,
    sequences=SEQUENCES,
    query=("-", "-"),
    threshold="0.2",
    return_stats=False,
):
    database = WORK / "temporal-check.txt"
    output = WORK / "temporal-check-output.txt"
    database.write_text(
        "".join(
            " ".join(
                f"<{timestamp}> " + " ".join(map(str, sorted(itemset))) + " -1"
                for timestamp, itemset in sequence
            )
            + " -2\n"
            for sequence in sequences
        )
    )
    command = [
        JAVA,
        "-cp",
        str(WORK),
        "RunTemporal",
        "3",
        str(database),
        str(output),
        "1",
        "0",
        *query,
        str(OBSERVATION_END),
        ",".join(map(str, HORIZONS)),
    ]
    if constraint:
        command.extend(["10", threshold])
    completed = subprocess.run(
        command, check=True, stdout=subprocess.PIPE, text=True
    )
    result = parse(output)
    return (result, completed.stdout) if return_stats else result


expected = expected_rules()
actual = run()
assert actual.keys() == expected.keys(), actual.keys() ^ expected.keys()
for rule, expected_values in expected.items():
    actual_values = actual[rule]
    assert actual_values[0] == expected_values[0], rule
    assert abs(actual_values[1] - expected_values[1]) < 1e-12, rule
    assert actual_values[2] == expected_values[2], rule
    assert actual_values[3] == expected_values[3], rule
    assert all(
        abs(a - e) < 1e-12
        for a, e in zip(actual_values[4], expected_values[4])
    ), rule

constrained, constrained_stats = run(constraint=True, return_stats=True)
kept = {
    rule: values
    for rule, values in expected.items()
    if values[4][0] >= 0.2
}
assert constrained.keys() == kept.keys(), constrained.keys() ^ kept.keys()
pruned = re.search(
    r"Temporal-pruned right branches: (\d+)", constrained_stats
)
assert pruned is not None and int(pruned.group(1)) > 0, constrained_stats
print(f"temporal rules={len(actual)} constrained={len(constrained)}")

# TaSRM reaches the child by expanding the consequent before the antecedent.
# Item 3 first completes after the parent anchor, but must be found again
# after the child anchor. The new 10-second delay is exactly on the boundary.
late_anchor = [[(0, {1}), (5, {3}), (25, {2}), (30, {3}), (35, {4})]]
parent = ((1,), (3, 4))
child = ((1, 2), (3, 4))
late_unfiltered = run(sequences=late_anchor, query=("1", "3,4"))
assert late_unfiltered[parent][3] == (0, 0)
assert late_unfiltered[child][3] == (1, 1)
late_filtered = run(
    constraint=True, sequences=late_anchor, query=("1", "3,4"), threshold="1"
)
assert late_filtered.keys() == {child}
print("right-then-left expansion retains the qualifying child")

# Reordering left and right growth must preserve every qualifying combination.
rng = random.Random(20261202)
for trial in range(6):
    random_sequences = []
    for _ in range(6):
        sequence = []
        for position in range(6):
            itemset = {
                item for item in range(1, 6) if rng.random() < 0.32
            }
            if itemset:
                sequence.append((position * 8 + rng.randrange(4), itemset))
        if not sequence:
            sequence.append((0, {rng.randrange(1, 6)}))
        random_sequences.append(sequence)
    random_expected = {
        rule
        for rule, values in expected_rules(random_sequences).items()
        if values[4][0] >= 0.2
    }
    random_actual = run(constraint=True, sequences=random_sequences)
    assert random_actual.keys() == random_expected, (
        trial,
        random_actual.keys() ^ random_expected,
    )
print("six randomized reordered searches match exhaustive enumeration")
