from pathlib import Path
import random


def sample():
    source = Path("../data/tasrm/tb_sequences.txt")
    # One sequence per user. Sample positions in a fixed random order.
    with source.open("rb") as stream:
        user_count = sum(1 for _ in stream)
    positions = random.Random(649).sample(range(user_count), 20000)
    selected = set(positions)
    with source.open("rb") as stream:
        lines = {i: line for i, line in enumerate(stream) if i in selected}
    Path("work").mkdir(exist_ok=True)
    for size in [500, 10000, 12000, 14000, 16000, 18000, 20000]:
        with Path(f"work/{size}.txt").open("wb") as out:
            out.writelines(lines[i] for i in positions[:size])


if __name__ == "__main__":
    sample()
