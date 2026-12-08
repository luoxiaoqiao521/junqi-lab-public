"""Scan the historical layout-seed record without opening private layouts."""

import json
from argparse import ArgumentParser
from pathlib import PurePosixPath
import re
import subprocess

from p0_3c_certified_paired import ROOT
from t0_power import WORK, historic_panels

T0_BASE = "032088f"
T0_REF = "refs/heads/codex/t0-measurement-power"
GUARD = 1_000_000
STARTS = {"iteration": 1932400000, "promotion": 1934400000}
PUBLIC_ROOTS = {"config", "docs", "ops", "tests", "tools", "core", "observe", "sim", "belief", "strategy", "public_sdk"}
TEXT = {".h", ".cpp", ".c", ".py", ".ps1", ".json", ".jsonl", ".txt", ".md", ".csv", ".yaml", ".yml", ".js", ".cjs"}
NUM = r"(?:0[xX][0-9a-fA-F](?:[0-9a-fA-F]|[_'][0-9a-fA-F])*|0[bB][01](?:[01]|[_'][01])*|[0-9](?:[0-9]|[_'][0-9])*)"
TOKEN = re.compile(rf"(?<![\w.])({NUM})(?:[uU][lL]*|[lL]+[uU]?)?(?![\w.])")
SPAN = re.compile(rf"(?<![\w.])({NUM})\s*(?:[–—~～]|\.\.|到|至|-)\s*({NUM})(?![\w.])")
RANGE = re.compile(rf"\brange\(\s*({NUM})\s*,\s*({NUM})\s*\)")
CPP_LOOP = re.compile(rf"\b(?P<var>\w*seed\w*)\s*=\s*({NUM})\s*;\s*(?P=var)\s*<\s*({NUM})")
SEED = re.compile(r"seed|种子|播种|开局编号|布局族编号|\bRng\b", re.I)
MANUAL = {
    "P0-3c and C4a": (12062000,12062023), "M1": (12062100,12062123),
    "Wave 6–11a development": (915601,915624), "C5 and P0-3": (900000,900059),
    "Step A and B0": (1112200,1112207), "Wave 4 generated development": (913401,913409),
    "Wave 2 generated holdout": (912262,912277), "Wave 3 generated development": (912601,912612),
}


def git(*args,input_bytes=None):
    return subprocess.run(["git",*args],cwd=ROOT,input=input_bytes,capture_output=True,check=True).stdout


def inventory_refs():
    refs=git("for-each-ref","--format=%(objectname) %(refname)","refs/heads","refs/tags","refs/remotes")
    entries=[line.split(" ",1) for line in refs.decode("utf-8").splitlines()]
    commits={name:oid for oid,name in entries if name!=T0_REF}
    commits["T0 baseline"]=git("rev-parse",T0_BASE).decode("ascii").strip()
    return commits


def public_path(name):
    path=PurePosixPath(name)
    return path.suffix.lower() in TEXT and (path.parts[0] in PUBLIC_ROOTS or len(path.parts)==1)


def public_objects(refs):
    ids="\n".join(sorted(set(refs.values())))+"\n"
    listing=git("rev-list","--objects","--stdin",input_bytes=ids.encode("ascii"))
    for line in listing.decode("utf-8",errors="strict").splitlines():
        oid,sep,name=line.partition(" ")
        if sep and public_path(name):
            yield oid,name


def contents(objects):
    # One cat-file child, writing requests a page at a time to avoid filling the Windows pipe.
    page=64
    for i in range(0,len(objects),page):
        chunk=objects[i:i+page]
        data=git("cat-file","--batch",input_bytes=("\n".join(oid for oid,_ in chunk)+"\n").encode("ascii"))
        at=0
        for oid,path in chunk:
            end=data.index(b"\n",at)
            actual,kind,size=data[at:end].decode("ascii").split()
            length=int(size)
            at=end+1
            if kind!="blob" or actual!=oid:
                raise ValueError("Git object did not match the inventory")
            raw=data[at:at+length]
            encoding="utf-16" if raw.startswith((b"\xff\xfe",b"\xfe\xff")) else "utf-8-sig"
            yield path,raw.decode(encoding,errors="replace")
            at+=length+1


def integer(token):
    value=token.replace("_","").replace("'","")
    return int(value,0 if value.lower().startswith(("0x","0b")) else 10)


class Inventory:
    def __init__(self,windows):
        self.windows=windows
        self.uses={}
        self.spans={limits:name for name,limits in MANUAL.items()}
        self.near={}

    def add_line(self,line,source):
        seed_context=bool(SEED.search(line))
        for match in TOKEN.finditer(line):
            value=integer(match[1])
            if seed_context:
                self.uses.setdefault(value,source)
            if any(low-GUARD<=value<=high+GUARD for low,high in self.windows.values()):
                self.near.setdefault(value,source)
        if seed_context:
            for pattern,shift in ((SPAN,0),(RANGE,1)):
                for a,b in pattern.findall(line):
                    low,high=integer(a),integer(b)-shift
                    if low<=high:
                        self.spans.setdefault((low,high),source)
            for _,a,b in CPP_LOOP.findall(line):
                low,high=integer(a),integer(b)-1
                if low<=high:
                    self.spans.setdefault((low,high),source)

    def add_archive(self,name,rows):
        for row in rows:
            self.uses[row["seed"]]=name

    def verify(self):
        if self.near:
            raise ValueError(f"historical literals within the reserve margin: {self.near}")
        for name,(low,high) in self.windows.items():
            hits=[(a,b,source) for (a,b),source in self.spans.items() if a<=high and low<=b]
            if hits:
                raise ValueError(f"{name} intersects a historical interval: {hits}")
        windows=list(self.windows.values())
        if windows[0][1]>=windows[1][0]:
            raise ValueError("T0 panels overlap")


def survey(windows,refs=None):
    refs=inventory_refs() if refs is None else refs
    objects=list(public_objects(refs))
    index=Inventory(windows)
    for path,text in contents(objects):
        for number,line in enumerate(text.splitlines(),1):
            index.add_line(line,f"{path}:{number}")
    for name,rows in historic_panels().items():
        index.add_archive(name,rows)
    index.verify()
    return dict(history_refs=refs,inspected_blobs=len(objects),guard=GUARD,windows=windows,
                literal_candidates=[(seed,path) for seed,path in sorted(index.uses.items())],
                contextual_intervals=[(lo,hi,path) for (lo,hi),path in sorted(index.spans.items())],
                private_real_layouts={"R768": "11 permanently sealed confirmation tables; not generator seeds"})


if __name__=="__main__":
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--verify-record",action="store_true")
    args=parser.parse_args()
    power=json.loads((WORK/"power.json").read_bytes())
    windows={kind:(start,start+power[kind+"_blocks"]-1) for kind,start in STARTS.items()}
    export=ROOT/"docs/review_inputs/t0-seed-inventory.json"
    if args.verify_record:
        saved=json.loads(export.read_bytes())
        result=survey(windows,saved["history_refs"])
        if json.loads(json.dumps(result))!=saved:
            raise ValueError("frozen seed inventory does not reproduce")
    else:
        result=survey(windows)
        export.write_text(json.dumps(result,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    print(f"Scanned {result['inspected_blobs']} distinct public blobs, {len(result['literal_candidates'])} seed-context "
          f"literals, {len(result['contextual_intervals'])} intervals. Disjoint reserved ranges {windows}.")
