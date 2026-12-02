"""Run from experiments/ after compiling src/ and running sample.py."""
import csv
import hashlib
import os
from pathlib import Path
import shutil
import subprocess

WORK = Path("work")
RESULT = Path("results")
JAVA = shutil.which("java") or r"C:\Program Files\Android Studio\jbr\bin\java.exe"
SIZES = [10000,12000,14000,16000,18000,20000]
X = "10941867"
Y = "10941868"
QUERY2 = ("16583253,19024423","9420289,19024421")


def project(n):
    cats = {(int(Y)-1)//4,(16583256-1)//4}
    allowed = {str(c*4+k).encode() for c in cats for k in range(1,5)}
    path = WORK / f"two-{n}.txt"
    with (WORK / f"{n}.txt").open("rb") as src, path.open("wb") as out:
        for line in src:
            result = []
            for group in line.rstrip().split(b" -1 ")[:-1]:
                items = [i for i in group.split() if i in allowed]
                if items:
                    result.extend([*items,b"-1"])
            out.write(b" ".join([*result,b"-2"]) + b"\n")
    return path


def execute(case,n,sup,db,x,y,writer,stream):
    expected = None
    for v in range(4):
        out = RESULT / f"{case}-{n}-{sup}-V{v}.txt"
        cmd = [JAVA,"-Xms128m","-Xmx2g","-cp",str(WORK),"Run",str(v),str(db),str(out),str(sup),x,y]
        run = subprocess.run(cmd,capture_output=True,text=True,timeout=1800,check=True)
        stats = dict(l.split(": ",1) for l in run.stdout.splitlines() if ": " in l)
        rules = sorted(out.read_bytes().splitlines())
        digest = hashlib.sha256(b"\n".join(rules)).hexdigest()
        if expected is None:
            expected = digest
        if digest != expected or len(set(rules)) != len(rules):
            raise RuntimeError(f"rule mismatch {out}")
        writer.writerow([case,n,sup,x,y,v,len(rules),stats["Total time"].split()[0],stats["Expand count"],stats["Max memory"].split()[0],digest])
        stream.flush()
        print(case,n,sup,v,len(rules),flush=True)


if __name__ == "__main__":
    with (RESULT/"metrics.csv").open("w",newline="") as f:
        writer=csv.writer(f)
        writer.writerow("case users minsup left right version rules seconds expansions heap_MiB sha256".split())
        for n in [500,*SIZES]:
            path=project(n)
            for case,x,y in [("both",X,Y),("left",X,"-"),("right","-",Y)]:
                execute(case,n,1 if n==500 else 8,path,x,y,writer,f)
        for sup in [220,240,260,280]:
            execute("sweep",10000,sup,WORK/"10000.txt",*QUERY2,writer,f)
