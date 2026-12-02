"""Probe the strict 95% confidence ceiling for the 5 percentage-point gain task."""
import csv
import hashlib
import re
import subprocess
from functools import lru_cache
from itertools import combinations
from pathlib import Path
from time import perf_counter
import numpy as np
from benchmark import JAVA, WORK, RESULT

probe = WORK / "gain95"
probe.mkdir(exist_ok=True)
source = Path("src/TaSRM_V3.java").read_text()
start = source.index("    private void expandLeft(")
body = source.index("{", start)
signature = source[start:body]
source = source[:start] + """
    final String mode = System.getProperty("gain95", "off");
    long roots, calls, nanos;
    boolean covered;
""" + signature + """{
        boolean eligible = xMatch == XQuery.size() && 20L*tidsIJ.size() > 19L*tidsI.size();
        if (eligible && mode.equals("skip")) { roots++; return; }
        boolean root = eligible && !covered;
        long tick = 0;
        if (root) { roots++; covered = true; tick = System.nanoTime(); }
        if (covered) calls++;
        expandLeftBody(itemsetI,itemsetJ,tidsI,tidsIJ,occurencesJ,xMatch);
        if (root) { nanos += System.nanoTime()-tick; covered=false; }
    }
""" + signature.replace("expandLeft(", "expandLeftBody(") + source[body:]
source = source.replace("public void printStats() {",'public void printStats() { System.out.println("probe "+roots+" "+calls+" "+nanos);')
(probe/"TaSRM_V3.java").write_text(source)
subprocess.run([str(Path(JAVA).with_name("javac.exe")),"-cp",str(WORK),"-d",str(probe),str(probe/"TaSRM_V3.java")],check=True)
db = WORK/"10000.txt"
def gain_rules(file):
    parsed = []
    for line in file.read_text().splitlines():
        lhs,rhs,n,c = re.fullmatch(r"([\d,]+) ==> ([\d,]+) #SUP: (\d+) #CONF: (.*)",line).groups()
        parsed.append((tuple(map(int,lhs.split(","))),tuple(map(int,rhs.split(","))),float(c),line))
    items = {i for a,b,_,_ in parsed for i in a+b}
    first = {i:np.full(10000,32767,np.int32) for i in items}
    last = {i:np.full(10000,-1,np.int32) for i in items}
    for u,line in enumerate(db.open()):
        for t,g in enumerate(line.strip().split(" -1 ")[:-1]):
            for i in map(int,g.split()):
                if i in first:
                    first[i][u]=min(t,first[i][u])
                    last[i][u]=t
    @lru_cache(None)
    def confidence(a,b):
        lo=np.maximum.reduce([first[i] for i in a])
        hi=np.minimum.reduce([last[i] for i in b])
        return np.sum(lo<hi)/np.sum(lo<32767)
    kept=[]
    for a,b,c,line in parsed:
        simpler=[confidence(s,b) for k in range(1,len(a)) for s in combinations(a,k) if 10941867 in s]
        if simpler and c-max(simpler)>=0.05-1e-12: kept.append(line)
    return sorted(kept)

expected=None
with (RESULT/"gain95.csv").open("w",newline="") as stream:
    writer=csv.writer(stream)
    writer.writerow("mode roots covered_calls covered_ms expansions raw kept mining_s end_to_end_s sha256".split())
    for mode in ["profile","base","skip","skip","base","base","skip"]:
        output=probe/f"{mode}.txt"
        cp=str(WORK) if mode=="base" else f"{probe};{WORK}"
        tick=perf_counter()
        run=subprocess.run([JAVA,"-Xms128m","-Xmx2g","-Dgain95="+mode,"-cp",cp,"Run","3",str(db),str(output),"60","10941867","-"],check=True,capture_output=True,text=True)
        kept=gain_rules(output)
        duration=perf_counter()-tick
        if expected is None: expected=kept
        assert len(kept)==117 and kept==expected
        match=re.search(r"probe (\d+) (\d+) (\d+)",run.stdout)
        roots,calls,nanos=map(int,match.groups()) if match else (0,0,0)
        def stat(key):return re.search(key+r": ([\d.]+)",run.stdout)[1]
        row=[mode,roots,calls,nanos/1e6,stat("Expand count"),stat("Target sequential rules count"),len(kept),stat("Total time"),round(duration,4),hashlib.sha256("\n".join(kept).encode()).hexdigest()]
        writer.writerow(row)
        stream.flush()
        print(row[:-1],flush=True)
