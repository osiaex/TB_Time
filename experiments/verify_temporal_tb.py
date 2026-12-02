"""Independently verify Java temporal profiles on the timed TB sample."""

from pathlib import Path
import re


DATABASE = Path("work/timed-10000.txt")
RULES = Path("results/temporal-sweep-10000-220-V3.txt")
FILTERED_RULES = Path("results/temporal-sweep-24h-filtered.txt")
HORIZONS = (21_600, 86_400, 172_800, 259_200)
OBSERVATION_END = 777_600
LINE = re.compile(
    r"([\d,]+) ==> ([\d,]+) #SUP: \d+ #CONF: [^ ]+ "
    r"#TDEN: (\d+) #TSUP: ([\d,]+) #TCONF: ([\d.,Ee-]+)"
)


def load_sequences():
    sequences = []
    for line in DATABASE.read_text().splitlines():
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
            (index for index in range(start, len(sequence)) if item in sequence[index][1]),
            None,
        )
        if position is None:
            return None
        positions.append(position)
    return max(positions)


sequences = load_sequences()
verified = {}
for line in RULES.read_text().splitlines():
    match = LINE.fullmatch(line)
    if match is None:
        raise AssertionError(line)
    left, right, expected_denominator, expected_support, expected_confidence = match.groups()
    antecedent = tuple(map(int, left.split(",")))
    consequent = tuple(map(int, right.split(",")))
    denominator = 0
    support = [0] * len(HORIZONS)
    for sequence in sequences:
        anchor = completion(sequence, antecedent)
        if anchor is None or sequence[anchor][0] > OBSERVATION_END - max(HORIZONS):
            continue
        denominator += 1
        outcome = completion(sequence, consequent, anchor + 1)
        if outcome is None:
            continue
        delay = sequence[outcome][0] - sequence[anchor][0]
        for index, horizon in enumerate(HORIZONS):
            support[index] += delay <= horizon
    confidence = [value / denominator if denominator else 0 for value in support]
    assert denominator == int(expected_denominator), left
    expected_support_values = tuple(map(int, expected_support.split(",")))
    assert tuple(support) == expected_support_values, (
        left,
        tuple(support),
        expected_support_values,
    )
    assert all(
        abs(actual - expected) < 1e-12
        for actual, expected in zip(confidence, map(float, expected_confidence.split(",")))
    ), left

    verified[f"{left} ==> {right}"] = confidence

filtered_names = set()
for line in FILTERED_RULES.read_text().splitlines():
    match = LINE.fullmatch(line)
    if match is None:
        raise AssertionError(line)
    left, right = match.group(1), match.group(2)
    filtered_names.add(f"{left} ==> {right}")
expected_filtered = {
    rule for rule, confidence in verified.items() if confidence[1] >= 0.32
}
assert filtered_names == expected_filtered, filtered_names ^ expected_filtered

print(
    f"verified_rules={len(verified)} filtered_rules={len(filtered_names)} "
    f"sequences={len(sequences)}"
)
