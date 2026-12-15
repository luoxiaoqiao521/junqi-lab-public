"""Verify HV3 from local ledgers: frozen model digest, the held-out verdict recomputed from its
ledger with the preregistered GSPRT, and the committed arena's replay identity with the tested
build. Run from the repository root. The last line is a JSON summary; non-zero exit on failure."""
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/hv3"))
import match  # noqa: E402

WORK = ROOT / "data/derived/hv3"
final = json.loads((ROOT / "tests/hv3/final.json").read_bytes())
evidence = json.loads((ROOT / "tests/hv3/evidence.json").read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rows(label):
    return [json.loads(x) for x in (WORK / f"{label}.jsonl").read_text().splitlines() if x.startswith("{")]


gates = {}
claim = evidence["four_dark"]
gates["model"] = digest(WORK / final["four_dark"]["model"]) == final["four_dark"]["model_sha256"]
gates["ledger"] = digest(WORK / f"{claim['label']}.jsonl") == claim["ledger_sha256"]
tested = rows(claim["label"])
verdict, used, _ = match.sequential([v for _, v in match.pairs(tested)])
gates["verdict"] = verdict == claim["verdict"] and used == claim["deals"]
# The tested build labelled its side "hv2"; the committed arena labels it "hv3".
old = {(r["pair"], r["swap"]): r for r in tested}
same = 0
replay = rows(evidence["identity"]["label"])
for r in replay:
    o = old[(r["pair"], r["swap"])]
    keys = ("result", "plies", "units", "first_loss")
    same += all(r[k] == o[k] for k in keys) and r["hv3"][0::2] == o["hv2"][0::2] and r["hv1"][0::2] == o["hv1"][0::2]
gates["identity"] = same == len(replay) == evidence["identity"]["games"]
gates["llr_sign"] = match.llr([1.0] * 8) > 0 > match.llr([0.0] * 8)
print(json.dumps({"ticket": "hv3-root-belief", "gates": gates}))
sys.exit(0 if all(gates.values()) else 1)
