"""Build with the two controller-merged BD3 headers and local frozen weights."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

from runner import HERE, ROOT, WORK, b_header, block, common, compile_native, digest, require, source_hash

MERGED = "18d0b801054c6673f09ef6546c7cc94e422fafcd"
PINS = {"package.h": "4f108cb61d6162137d6e40d25f6cbb6d4e09d3d4d1bd41508aba0725844cd5bc",
        "model.h": "819191cda208911264dbede8ebc83f0224688f2b1de4257e972519900b3c8e33"}
WEIGHTS = ROOT / "data/derived/bd3/weights.h"
SHA = "f15b14626fe08d0623fe50f47618a48cd7480facc7a9e7c764701638b358299b"


def headers():
    require(digest(WEIGHTS)==SHA, "BD3 weight digest")
    include = WORK / "frozen-headers"
    include.mkdir(parents=True, exist_ok=True)
    # Before BD3 is integrated in this worktree, resolve its relative
    # include against the same local BD2 code, even for syntax checks.
    bridge = WORK / "bd2/projection.h"
    bridge.parent.mkdir(exist_ok=True)
    bridge.write_text('#include "../../../tests/bd2/projection.h"\n',encoding="utf8")
    for name, pin in PINS.items():
        path = ROOT / "tests/bd3" / name
        content = (path.read_bytes().replace(b"\r\n", b"\n") if path.is_file() else
                   subprocess.check_output(["git","show",MERGED+":tests/bd3/"+name],cwd=ROOT))
        require(sha256(content).hexdigest()==pin, "BD3 header mismatch")
        (include / name).write_bytes(content)
    return include


def build():
    include = headers()
    package = ROOT / "tests/bd3"
    return compile_native(HERE/"match.cpp", ["/DDO1_BD3_WEIGHTS","/I"+str(package if package.is_dir() else include),
                                             "/I"+str(WEIGHTS.parent)])


def fingerprint(exe):
    # Same composition as native_check.package_hashes. The DO1-specific
    # prior digest covers alpha and the 25x12 count matrix in native order.
    data = subprocess.check_output([exe,"prior"],cwd=ROOT,timeout=40)
    require(len(data.split(b","))==301,"prior serialization")
    prior = sha256(data).hexdigest()
    code = source_hash([WORK/"frozen-headers"/name for name in PINS] +
                       [ROOT/p for p in ("tests/bd2/projection.h","tests/bd2/features.h",
                                         "tests/bd1/predict.h","belief/seat_posterior.h")])
    b = sha256((code+prior).encode()).hexdigest()
    return dict(prior_sha256=prior, package_code=code, B=b, L=sha256((b+SHA).encode()).hexdigest(), weights=SHA)


def header(arm, exe):
    head = arm=="BL"
    return dict(common(),arm=arm,opponent="L" if head else "gate",cap=150 if head else 200,
                seed=73160001 if head else 73140001, packages=fingerprint(exe),
                driver=source_hash([HERE/s for s in ("match.cpp","learned.h","checks.h",
                                                       "series.py","runner.py","packages.py")]))


def previous(arm, expected):
    result = json.loads((WORK/f"result-{arm}.json").read_bytes())
    require(result["header"]==expected and result["verdict"]!="pending" and
            digest(WORK/f"series-{arm}.jsonl")==result["ledger"], "preceding screen incomplete")
    return result


def main(arm):
    require(arm in ("L","BL","test"),"unknown stage")
    require(previous("B",b_header())["verdict"]=="accept","B kill rule")
    exe = build()
    if arm=="test":
        meta = json.loads(subprocess.check_output([exe,"test"],cwd=ROOT,timeout=100))
        require(meta["isolation"]==meta["B_parity"]==16 and meta["changed_values"]>0, "package controls")
        print(json.dumps(dict(native=meta,packages=fingerprint(exe))))
        return
    if arm=="BL":
        previous("L",header("L",exe))
    block(header(arm,exe),exe,[arm])


if __name__=="__main__":
    main(sys.argv[1])
