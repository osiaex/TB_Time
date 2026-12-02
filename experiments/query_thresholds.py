"""Reproduce the support axes of the published Fig. 7 and Fig. 8."""
import csv
from benchmark import RESULT, WORK, X, Y, execute

if __name__ == "__main__":
    with (RESULT/"query_thresholds.csv").open("w",newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow("case users minsup left right version rules seconds expansions heap_MiB sha256".split())
        for case,x,y in [("left-support",X,"-"),("right-support","-",Y)]:
            for support in range(5,11):
                execute(case,10000,support,WORK/"two-10000.txt",x,y,writer,stream)
