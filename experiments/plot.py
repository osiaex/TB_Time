"""Draw the six Taobao figures using the chart types of the journal paper."""
import csv
import math
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent / "results"
COLORS = ["#374151", "#167ca3", "#c44938", "#248146"]
NAMES = ["RuleGrowth*", "TaSRM V1", "TaSRM V2", "TaSRM V3"]
BAR = "#9dcfea"
FONT = Path("C:/Windows/Fonts/segoeui.ttf")

def font(size):
    return ImageFont.truetype(str(FONT) if FONT.exists() else "DejaVuSans.ttf", size)

def render(number, case, title, rows):
    panels = {3:["time"], 4:["expansions"], 5:["memory"]}.get(number, ["time","memory","combined"])
    width = 1660 if len(panels)==3 else 1000
    image = Image.new("RGB",(width,495),"white")
    d = ImageDraw.Draw(image)
    def label(x,y,text,size=18,anchor="la",color="#273647"):
        d.text((x,y),text,font=font(size),fill=color,anchor=anchor)
    label(28,12,f"Fig. {number}   {title}",30)
    for v,name in enumerate(NAMES):
        x=32+v*185
        d.rectangle((x,66,x+20,80),fill=COLORS[v])
        label(x+28,59,name)
    if len(panels)==3:
        d.rectangle((790,66,810,80),fill=BAR)
        label(820,59,"Target rules (bar)")
    xkey="users" if number==6 else "minsup"
    data={(int(r[xkey]),int(r["version"])):r for r in rows if r["case"]==case and int(r["users"])>=10000}
    xs=sorted({x for x,_ in data})
    assert len(data)==4*len(xs) and len(xs)>=4
    for j,kind in enumerate(panels):
        left=75+j*548
        right=left+(415 if len(panels)==3 else 850)
        top,bottom=170,391
        label(left,116,{"time":"Mining time (s, log scale)","expansions":"Expansion calls (log scale)","memory":"Sampled Java heap (MiB)","combined":"Target rules (left)   /   Expansion calls (right, log)"}[kind],18)
        gap=(right-left)/len(xs)
        centers=[left+(i+0.5)*gap for i in range(len(xs))]
        def axis(field,log=False,secondary=False):
            vals=[float(r[field]) for r in data.values()]
            if log:
                low=math.floor(math.log10(min(vals))); high=max(low+1,math.ceil(math.log10(max(vals))))
                ticks=[10**k for k in range(low,high+1)]
                def pos(value): return bottom-(bottom-top)*(math.log10(value)-low)/(high-low)
            else:
                step=max(1,math.ceil(max(vals)/4))
                ticks=[0] if max(vals)==0 else [step*k for k in range(5)]
                def pos(value): return bottom-(bottom-top)*value/(4*step)
            for tick in ticks:
                y=pos(tick)
                if not secondary: d.line((left,y,right,y),fill="#dce3e9")
                label(right+7 if secondary else left-7,y,f"{tick:g}",15,"lm" if secondary else "rm")
            return pos
        def lines(field,pos):
            for v in range(4):
                pts=[(c,pos(float(data[x,v][field]))) for c,x in zip(centers,xs)]
                d.line(pts,fill=COLORS[v],width=3)
                for c,y in pts: d.ellipse((c-3,y-3,c+3,y+3),fill=COLORS[v])
        if kind=="memory":
            pos=axis("heap_MiB")
            for c,x in zip(centers,xs):
                for v in range(4):
                    start=c+gap*(v-2)*0.18
                    d.rectangle((start,pos(float(data[x,v]["heap_MiB"])),start+gap*0.17,bottom),fill=COLORS[v])
        elif kind=="combined":
            pos=axis("rules")
            for c,x in zip(centers,xs):
                counts={int(data[x,v]["rules"]) for v in range(4)}
                assert len(counts)==1
                count=counts.pop()
                if count: d.rectangle((c-gap*.24,pos(count),c+gap*.24,bottom),fill=BAR)
                label(c,pos(count)-4,str(count),14,"mb",color="#165477")
            lines("expansions",axis("expansions",True,True))
        else:
            key="seconds" if kind=="time" else "expansions"
            lines(key,axis(key,True))
        for c,x in zip(centers,xs): label(c,bottom+9,str(x),16,"mt")
        label((left+right)/2,bottom+45,"Sampled users" if xkey=="users" else "Minimum supporting users",18,"mt")
    image.save(ROOT/f"fig{number}.png")

if __name__=="__main__":
    rows=[]
    for filename in ["metrics.csv","query_thresholds.csv"]:
        with (ROOT/filename).open() as stream: rows.extend(csv.DictReader(stream))
    for n in [3,4,5]: render(n,"sweep","Support sweep on 10,000 Taobao users",rows)
    for n,case,title in [(6,"both","Both query sides constrained"),(7,"left-support","Antecedent constrained"),(8,"right-support","Consequent constrained")]:
        render(n,case,title,rows)
