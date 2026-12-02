"""Convert the nine-day Taobao log to TaSRM's integer sequence format."""
import csv
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq


DATA = Path(__file__).resolve().parent / "data"
BEHAVIORS = ["pv", "fav", "cart", "buy"]
ROW = np.dtype([("user", "i4"), ("second", "i4"), ("item", "i4")])
# Midnight in Shanghai corresponds to 16:00 UTC on the previous day.
START = np.datetime64("2017-11-24T16:00:00", "us").astype("int64")
END = np.datetime64("2017-12-03T16:00:00", "us").astype("int64")


def convert():
    source = pq.ParquetFile(DATA / "raw/user_behavior.parquet")
    destination = DATA / "tasrm"
    if destination.exists():
        raise FileExistsError(destination)
    kept = users = unique_events = 0
    codes = set()
    with TemporaryDirectory(dir=DATA) as staging:
        stage = Path(staging)
        result = stage / "result"
        result.mkdir()
        for batch in source.iter_batches(batch_size=500000, columns=[
            "user_id", "category_id", "behavior", "event_at"
        ]):
            if any(column.null_count for column in batch.columns):
                raise ValueError("Missing input field")
            user, category, behavior, timestamp = batch.columns
            timestamp = timestamp.to_numpy().view("i8")
            keep = (timestamp >= START) & (timestamp < END)
            rows = np.empty(int(keep.sum()), dtype=ROW)
            user = user.to_numpy()[keep]
            category = category.to_numpy()[keep]
            action = pc.index_in(behavior, value_set=pa.array(BEHAVIORS))
            if action.null_count or np.any(category < 0) or np.any(category > 536870910):
                raise ValueError("Unencodable item")
            if np.any(user < 0) or np.any(user > 2147483647):
                raise ValueError("Unencodable user")
            rows["user"] = user
            rows["second"] = (timestamp[keep] - START) // 1000000
            rows["item"] = category * 4 + action.to_numpy()[keep] + 1
            kept += len(rows)
            codes.update(np.unique(rows["item"]).tolist())
            # Range partitions keep complete users together, regardless of input order.
            bucket = user // 8192
            order = np.argsort(bucket, kind="stable")
            for indices in np.split(order, np.flatnonzero(np.diff(bucket[order])) + 1):
                if len(indices):
                    with (stage / f"{bucket[indices[0]]:09d}.bin").open("ab") as part:
                        rows[indices].tofile(part)
        with (result / "item_map.csv").open("w", newline="") as out:
            writer = csv.writer(out)
            writer.writerow(["code", "behavior", "category_id"])
            for code in sorted(codes):
                category, action = divmod(code - 1, 4)
                writer.writerow([code, BEHAVIORS[action], category])
        tokens = {code: str(code) for code in codes}
        with (result / "tb_sequences.txt").open("w", newline="\n") as out:
            for part in sorted(stage.glob("*.bin")):
                rows = np.fromfile(part, dtype=ROW)
                rows.sort(order=["user", "second", "item"])
                rows = rows[np.r_[True, rows[1:] != rows[:-1]]]
                unique_events += len(rows)
                ends = np.flatnonzero(np.diff(rows["user"])) + 1
                for seq in np.split(rows, ends):
                    fields = []
                    previous = -1
                    for second, item in zip(seq["second"].tolist(), seq["item"].tolist()):
                        if second != previous and previous != -1:
                            fields.append("-1")
                        fields.append(tokens[item])
                        previous = second
                    out.write(" ".join(fields) + " -1 -2\n")
                    users += 1
        result.rename(destination)
    print(f"source={source.metadata.num_rows} kept={kept} unique_events={unique_events} users={users} codes={len(codes)}")


if __name__ == "__main__":
    convert()
