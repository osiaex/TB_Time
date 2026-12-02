"""Independent exhaustive correctness check on a tiny multi-itemset database."""
from itertools import combinations
from pathlib import Path
import re
import subprocess
from benchmark import JAVA, WORK

sequences = [
    [{1,2},{1,3},{3,4},{5}],
    [{1},{1,2},{4},{3,5}],
    [{2},{1,3},{4,5}],
    [{1,2},{4,5}],
    [{1,2},{3,4}],
    [{1,2},{2}],
]
def subsets(items):
    return [s for n in range(1,len(items)+1) for s in combinations(items,n)]
db = WORK/"check.txt"
db.write_text("".join(" ".join(" ".join(map(str,sorted(g)))+" -1" for g in seq)+" -2\n" for seq in sequences))
for x,y in [((1,2),(3,4)),((1,),(4,)),((1,),()),((),(4,))]:
    expected={}
    for a in subsets(range(1,6)):
        if not set(x)<=set(a): continue
        for b in subsets(sorted(set(range(1,6))-set(a))):
            if not set(y)<=set(b): continue
            total=0
            support=0
            for seq in sequences:
                if not set(a)<=set.union(*seq): continue
                total+=1
                support+=any(set(a)<=set.union(*seq[:k]) and set(b)<=set.union(*seq[k:]) for k in range(1,len(seq)))
            if support>=2 and support/total>=0.5:
                expected[a,b]=(support,support/total)
    for v in range(5):
        p=WORK/"check-output.txt"
        encode=lambda items: ",".join(map(str,items)) or "-"
        subprocess.run([JAVA,"-cp",str(WORK),"Run",str(v),str(db),str(p),"2",encode(x),encode(y)],check=True,stdout=subprocess.DEVNULL)
        actual={}
        for line in p.read_text().splitlines():
            a,b,n,c=re.fullmatch(r"([\d,]+) ==> ([\d,]+) #SUP: (\d+) #CONF: (.*)",line).groups()
            actual[tuple(map(int,a.split(","))),tuple(map(int,b.split(",")))]=int(n),float(c)
        assert actual==expected,(x,y,v,actual.keys()^expected.keys())
    print(x,y,len(expected))
