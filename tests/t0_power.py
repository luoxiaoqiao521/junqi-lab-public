"""Plan team-score measurements from independent paired layout blocks."""

from functools import lru_cache
from hashlib import sha256
import json
from math import exp, lgamma, log, sqrt
from statistics import NormalDist, mean, variance
import subprocess

from p0_3c_certified_paired import ARMS, PROFILES, ROOT, score_bounds

WORK = ROOT / "build/t0-measurement-power"
SOURCES = {
    "P0-3c": ("a230bfc", "docs/review_inputs/p0-3c-certified-paired.jsonl",
              "66f945edf4598faeabce6ff7d41242546ddbec6efeefc5e73fcc4e70b4bbc148"),
    "M1": ("fdfbd79", "docs/review_inputs/m1-new-panel.jsonl",
           "0269c1c274978b41080a1fb2ebc0c96c12340e4e079f6a748351dc2603a2c739"),
}
CONTRASTS = ("B-A", "C-A", "C-B")
ALPHA = .05
TARGET_POWER = .8
C4A_RATE = 768 / 2024.138
NORMAL = NormalDist()


def historic_panels():
    panels = {}
    for name,(rev,path,expected) in SOURCES.items():
        raw = subprocess.check_output(["git","show",f"{rev}:{path}"],cwd=ROOT)
        if sha256(raw).hexdigest()!=expected:
            raise ValueError(f"frozen {name} evidence hash differs")
        panels[name]=[json.loads(row) for row in raw.splitlines()]
        if len(panels[name])!=576:
            raise ValueError(f"frozen {name} panel has the wrong size")
    a,b=panels.values()
    for field in ("seed","opening"):
        if {r[field] for r in a} & {r[field] for r in b}:
            raise ValueError(f"historical panels overlap on {field}")
    return panels


def score_blocks(rows):
    blocks={}
    for row in rows:
        profile,seed,focal,arm=(row[k] for k in ("profile","seed","focal","arm"))
        if row["policy"]!=ARMS[arm] or profile not in PROFILES:
            raise ValueError("unexpected policy or configuration in paired results")
        block=blocks.setdefault((profile,seed),[])
        block.append(row)
    grouped={profile:{} for profile in PROFILES}
    for (profile,seed),rows in sorted(blocks.items()):
        if len(rows)!=12 or {(r["focal"],r["arm"]) for r in rows}!={(i,a) for i in range(4) for a in ARMS}:
            raise ValueError(f"incomplete or duplicated block: {profile}/{seed}")
        if len({(r["opening"],r["first"]) for r in rows})!=1:
            raise ValueError(f"layout or first seat drift: {profile}/{seed}")
        grouped[profile][seed]={a:score_bounds([r for r in rows if r["arm"]==a]) for a in ARMS}
    return grouped


def block_differences(blocks,left,right):
    return [(score[left][0]-score[right][1],score[left][1]-score[right][0]) for score in blocks.values()]


def estimate(panels):
    out={}
    for name,rows in panels.items():
        out[name]={}
        for profile,blocks in score_blocks(rows).items():
            if len(blocks)!=24:
                raise ValueError(f"historic {name}/{profile} block count differs")
            out[name][profile]={}
            for pair in CONTRASTS:
                left,right=pair.split("-")
                lows,highs=zip(*block_differences(blocks,left,right),strict=True)
                out[name][profile][pair]=dict(low=mean(lows),high=mean(highs),variance=[variance(lows),variance(highs)],
                                             block_bounds=list(zip(lows,highs,strict=True)))
    return out


@lru_cache
def mixture(n):
    # The law of sqrt(ChiSquare(n-1)). Fixed Simpson quadrature suppresses
    # tail mass much smaller than the precision used in the planning tables.
    df=n-1
    center=sqrt(df)
    start=max(0.,center-9)
    stop=center+9
    cells=512
    step=(stop-start)/cells
    normalizer=(1-df/2)*log(2)-lgamma(df/2)
    samples=[]
    for i in range(cells+1):
        x=start+i*step
        density=exp(normalizer+(df-1)*log(x)-x*x/2) if x else (exp(normalizer) if df==1 else 0.)
        weight=1 if i in (0,cells) else 4 if i%2 else 2
        samples.append((x/center,weight*density*step/3))
    return samples


def bisect(low,high,fun):
    for _ in range(38):
        middle=(low+high)/2
        if fun(middle):
            high=middle
        else:
            low=middle
    return high


@lru_cache
def critical(n):
    return bisect(0.,20.,lambda t: sum(w*(2*NORMAL.cdf(-t*x)) for x,w in mixture(n))<=ALPHA)


def power(n,noncentrality):
    t=critical(n)
    return sum(w*(NORMAL.cdf(noncentrality-t*x)+NORMAL.cdf(-noncentrality-t*x)) for x,w in mixture(n))


def half_width(n,sd):
    return critical(n)*sd/sqrt(n)


def detectable(n,sd):
    return bisect(0.,10.,lambda z: power(n,z)>=TARGET_POWER)*sd/sqrt(n)


def minimum_blocks(sd,effect=None,width=None):
    def fits(n):
        if effect is not None:
            return power(n,effect*sqrt(n)/sd)>=TARGET_POWER
        return half_width(n,sd)<=width
    low,high=12,24
    while not fits(high):
        low,high=high+1,high*2
    while low<high:
        middle=(low+high)//2
        if fits(middle):
            high=middle
        else:
            low=middle+1
    return low


def resources(n):
    return {str(arms):dict(games=n*4*arms,minutes=n*4*arms/C4A_RATE/60) for arms in (2,3)}


def plan():
    samples=estimate(historic_panels())
    primary={profile:max(v for panel in samples.values() for contrast in ("B-A","C-A")
                         for v in panel[profile][contrast]["variance"]) for profile in PROFILES}
    sd=sqrt(max(primary.values()))
    iteration=minimum_blocks(sd,effect=.10)
    promotion=minimum_blocks(sd,effect=.05)
    precision=minimum_blocks(sd,width=.05)
    sizes=sorted({24,48,iteration,96,precision,192,promotion,384})
    return dict(source=samples,profiles=primary,sd=sd,iteration_blocks=iteration,promotion_blocks=promotion,
                precision_blocks=precision,rate=C4A_RATE,rows=[dict(n=n,half_width=half_width(n,sd),
                    detectable=detectable(n,sd),resources=resources(n)) for n in sizes])


if __name__=="__main__":
    WORK.mkdir(parents=True,exist_ok=True)
    result=plan()
    (WORK/"power.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({k:v for k,v in result.items() if k!="source"},indent=2))
