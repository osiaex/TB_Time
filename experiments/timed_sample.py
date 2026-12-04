"""Create seed-649 timed prefix samples and a disjoint 10k test cohort."""

from pathlib import Path
import random

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq


RAW = Path("../data/raw/user_behavior.parquet")
SIZES = (10_000, 12_000, 14_000, 16_000, 18_000, 20_000)
TEST_START = 10_000
START = np.datetime64("2017-11-24T16:00:00", "us").astype(np.int64)
END = np.datetime64("2017-12-03T16:00:00", "us").astype(np.int64)
BEHAVIORS = pa.array(["pv", "fav", "cart", "buy"])


def in_window(timestamp):
    return (timestamp >= START) & (timestamp < END)


source = pq.ParquetFile(RAW)
users = set()
for batch in source.iter_batches(
    batch_size=1_000_000, columns=["user_id", "event_at"]
):
    timestamp = batch.column(1).to_numpy().astype("datetime64[us]").astype(np.int64)
    user = batch.column(0).to_numpy()
    users.update(np.unique(user[in_window(timestamp)]).tolist())

ordered_users = np.asarray(sorted(users), dtype=np.int64)
positions = random.Random(649).sample(range(len(ordered_users)), 20_000)
sample_users = ordered_users[np.asarray(positions)]
sample_order = {int(user): index for index, user in enumerate(sample_users.tolist())}
selected = np.sort(sample_users)

event_users = []
event_times = []
event_codes = []
for batch in source.iter_batches(
    batch_size=500_000,
    columns=["user_id", "category_id", "behavior", "event_at"],
):
    user = batch.column(0).to_numpy()
    timestamp = batch.column(3).to_numpy().astype("datetime64[us]").astype(np.int64)
    action = pc.fill_null(
        pc.index_in(batch.column(2), value_set=BEHAVIORS), -1
    ).to_numpy()
    keep = in_window(timestamp) & np.isin(user, selected) & (action >= 0)
    if np.any(keep):
        event_users.append(user[keep])
        event_times.append(((timestamp[keep] - START) // 1_000_000).astype(np.int64))
        event_codes.append(batch.column(1).to_numpy()[keep] * 4 + action[keep] + 1)

user = np.concatenate(event_users)
timestamp = np.concatenate(event_times)
code = np.concatenate(event_codes)
sequence_position = np.asarray([sample_order[int(value)] for value in user], dtype=np.int64)
order = np.lexsort((code, timestamp, sequence_position))
sequence_position = sequence_position[order]
timestamp = timestamp[order]
code = code[order]
unique = np.r_[
    True,
    (sequence_position[1:] != sequence_position[:-1])
    | (timestamp[1:] != timestamp[:-1])
    | (code[1:] != code[:-1]),
]
sequence_position = sequence_position[unique]
timestamp = timestamp[unique]
code = code[unique]

boundaries = np.flatnonzero(sequence_position[1:] != sequence_position[:-1]) + 1
sequences = np.split(np.arange(len(code)), boundaries)
if len(sequences) != len(sample_users):
    raise RuntimeError(f"Expected {len(sample_users)} sequences, found {len(sequences)}")

Path("work").mkdir(exist_ok=True)
outputs = {
    size: Path(f"work/timed-{size}.txt").open("w", newline="\n")
    for size in SIZES
}
test_output = Path("work/timed-test-10000.txt").open("w", newline="\n")
try:
    for sequence_index, indices in enumerate(sequences):
        fields = []
        previous = None
        for index in indices:
            current = int(timestamp[index])
            if current != previous:
                if previous is not None:
                    fields.append("-1")
                fields.append(f"<{current}>")
                previous = current
            fields.append(str(int(code[index])))
        fields.extend(["-1", "-2"])
        line = " ".join(fields) + "\n"
        for size, output in outputs.items():
            if sequence_index < size:
                output.write(line)
        if sequence_index >= TEST_START:
            test_output.write(line)
finally:
    for output in outputs.values():
        output.close()
    test_output.close()

print(
    f"users={len(sample_users)} unique_events={len(code)} outputs={SIZES} plus test "
    f"observation_end_seconds={(END - START) // 1_000_000}"
)
