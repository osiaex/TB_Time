"""Compare exact V3/V4 outputs in fresh JVMs. Run from experiments/."""
import csv
import subprocess
from benchmark import JAVA, WORK, QUERY2, X, Y, RESULT

cases = [
    ("full-220", "10000.txt", 220, *QUERY2),
    ("full-298", "10000.txt", 298, *QUERY2),
    ("full-299", "10000.txt", 299, *QUERY2),
    ("both", "two-20000.txt", 8, X, Y),
    ("left", "two-20000.txt", 8, X, "-"),
    ("right", "two-20000.txt", 8, "-", Y),
]
rows = []
for name, db, sup, x, y in cases:
    expected = None
    for trial in range(4):
        for v in ((3, 4) if trial % 2 == 0 else (4, 3)):
            out = WORK / "v4-check-output.txt"
            cmd = [JAVA, "-Xms128m", "-Xmx2g", "-cp", str(WORK), "Run",
                   str(v), str(WORK / db), str(out), str(sup), x, y]
            run = subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=1800)
            stats = dict(line.split(": ", 1) for line in run.stdout.splitlines() if ": " in line)
            rules = sorted(out.read_bytes().splitlines())
            if expected is None:
                expected = rules
            if rules != expected or len(rules) != len(set(rules)):
                raise ValueError(f"Rule mismatch in {name} V{v}")
            rows.append([name, trial + 1, v, len(rules), stats["Total time"].split()[0],
                         stats["Expand count"], stats.get("Query support upper bound", "")])
with (RESULT / "v4.csv").open("w", newline="") as output:
    writer = csv.writer(output)
    writer.writerow(["case", "trial", "version", "rules", "mining_s", "expansions", "early_exit_bound"])
    writer.writerows(rows)
