"""Verify HV2 generation 1 from local ledgers: frozen model digests, and each held-out verdict
recomputed from its ledger with the preregistered GSPRT. Run from the repository root.
The last line is a JSON summary; the exit code is non-zero if any gate fails."""
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/hv2"))
import match  # noqa: E402

WORK = ROOT / "data/derived/hv2"
final = json.loads((ROOT / "tests/hv2/final.json").read_bytes())
evidence = json.loads((ROOT / "tests/hv2/evidence.json").read_bytes())
gates = {}
for mode in ("double_open", "four_dark"):
    if mode not in final:
        continue
    item = final[mode]
    model = WORK / f"{item['model']}.model"
    gates[f"{mode}_model"] = hashlib.sha256(model.read_bytes()).hexdigest() == item["model_sha256"]
    claim = evidence.get(mode)
    if claim is None:
        continue
    rows = [json.loads(x) for x in (WORK / f"{claim['label']}.jsonl").read_text().splitlines()]
    x = [v for _, v in match.pairs(rows)]
    used, verdict = [], "inconclusive"
    for look in range(8, len(x) + 1, 8):
        used = x[:look]
        value = match.llr(used)
        if abs(value) >= match.BOUND:
            verdict = "H1 (HV2 stronger)" if value > 0 else "H0 (no +60 gain)"
            break
    gates[f"{mode}_verdict"] = verdict == claim["verdict"] and len(used) == claim["deals"]
gates["llr_sign"] = match.llr([1.0] * 8) > 0 > match.llr([0.0] * 8)
print(json.dumps({"ticket": "hv2-learned-value", "gates": gates}))
sys.exit(0 if gates and all(gates.values()) else 1)
