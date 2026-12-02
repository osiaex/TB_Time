"""Check every projected query against exhaustive first/last-position matching."""
from itertools import combinations
from pathlib import Path
import numpy as np
from benchmark import WORK, RESULT, X, Y, SIZES

def check(n):
    data=(WORK/f"two-{n}.txt").read_text().splitlines()
    items=sorted({int(t) for line in data for t in line.split() if not t.startswith("-")})
    index={code:k for k,code in enumerate(items)}
    missing=2**30
    first=np.full((len(items),n),missing,dtype=np.int32)
    last=np.full((len(items),n),-1,dtype=np.int32)
    for sid,line in enumerate(data):
        for pos,g in enumerate(line.split(" -1 ")[:-1]):
            for t in g.split():
                k=index[int(t)]
                first[k,sid]=min(first[k,sid],pos)
                last[k,sid]=pos
    groups=[c for k in range(1,len(items)) for c in combinations(items,k)]
    start={g:first[[index[i] for i in g]].max(axis=0) for g in groups}
    end={g:last[[index[i] for i in g]].min(axis=0) for g in groups}
    expected={case:set() for case in ("both","left","right")}
    for a in groups:
        denominator=int(np.count_nonzero(start[a]<missing))
        if denominator==0: continue
        for b in groups:
            if not set(a).isdisjoint(b): continue
            l=int(X) in a
            r=int(Y) in b
            if not (l or r): continue
            support=int(np.count_nonzero(start[a]<end[b]))
            if support<8 or 2*support<denominator: continue
            rule=(a,b,support,support/denominator)
            if l: expected["left"].add(rule)
            if r: expected["right"].add(rule)
            if l and r: expected["both"].add(rule)
    for case,rules in expected.items():
        path=RESULT/f"{case}-{n}-8-V0.txt"
        found=set()
        for row in path.read_text().splitlines():
            a,b=row.split(" ==> ")
            b,metrics=b.split(" #SUP: ")
            sup,conf=metrics.split(" #CONF: ")
            found.add((tuple(map(int,a.split(","))),tuple(map(int,b.split(","))),int(sup),float(conf)))
        assert found==rules,(case,n)
    print(n,{k:len(v) for k,v in expected.items()})

for n in SIZES: check(n)
