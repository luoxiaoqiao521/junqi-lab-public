"""Rebuild the BD2 test split in memory, with the original census and priors."""
import json
import sys
import traceback
from study import OUT, ROOT, digest, require, store
import native
from intake import census
from panel import split


def held_out():
    native.OUT = OUT
    reader = native.Native(native.compile_native())
    bd2 = ROOT/"data/derived/bd2"
    pin = digest(bd2/"full-frozen.json")
    require(pin == (bd2/"test.opened").read_text(), "test seal")
    frozen = json.loads((bd2/"full-frozen.json").read_bytes())
    hashes = reader.fingerprints()
    require(all(hashes[k]==v for k,v in frozen["hashes"].items() if k!="bd2.dll"), "archive profiles")
    games, priors, _, info = census(reader)
    panel, counts = split(reader,games)
    require(counts==frozen["panel"] and info==frozen["census"], "panel drift")
    require(digest(bd2/"library.json")==frozen["library_prior"] and
            json.loads(json.dumps(priors[-1]))==json.loads((bd2/"library.json").read_bytes()), "prior drift")
    group = [g for g in panel["test"] if g.mode=="double_open"]
    require(len(group)==60, "double-open split")
    meta = dict(games=len(group), contacts=sum(g.contacts for g in group), plies=sum(g.plies for g in group),
                seal=pin, prior=frozen["library_prior"], rules=hashes["archive_rules"], observation=hashes["double_open"])
    return group, priors[-1], meta


def safe_error(error):
    print(type(error).__name__, [(t.name,t.lineno) for t in traceback.extract_tb(error.__traceback__)],flush=True)
    sys.exit(1)


if __name__=="__main__":
    try:
        *_, meta = held_out()
        store("archive",meta)
        print(json.dumps(meta))
    except Exception as error:
        safe_error(error)
