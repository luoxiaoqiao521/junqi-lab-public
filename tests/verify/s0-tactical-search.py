"""Run under tools/cpu_lock.py after a ticketed build. Emit aggregate JSON."""

import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

from frozen_gates import RULES, fixture_result, frozen_gates


def native_gates():
    result = fixture_result("s0_tactical_search.exe", RULES, "--benchmark")
    if not result["pass"]:
        return result
    summary = {}
    benchmarks = []
    for line in result["output"].splitlines():
        label, *fields = line.split()
        row = dict(field.split("=", 1) for field in fields)
        if label == "PASS":
            summary = {key: int(value) for key, value in row.items()}
        elif label == "BENCH":
            benchmarks.append({key: float(value) if "." in value else int(value)
                               for key, value in row.items()})
    passed = (summary.get("oracle_cases", 0) == 21 and summary.get("false_proofs") == 0
              and [row["depth"] for row in benchmarks] == list(range(1, 9))
              and all(row["nodes_per_second"] > 0 and row["table_peak_bytes"] > 0
                      and row["budget"] == (12000000 if row["depth"] == 8 else 2000000)
                      and all(0 < row[f"case{i}_nodes"] <= row["budget"]
                              and not row[f"case{i}_capped"]
                              and (row[f"case{i}_reached"] == row["depth"] or row[f"case{i}_value"] != 0)
                              for i in range(3))
                      for row in benchmarks))
    return {"pass": passed, "oracle": summary, "benchmarks": benchmarks}


def main():
    started = perf_counter()
    tactical = native_gates()
    frozen = frozen_gates()
    oracle_unchanged = subprocess.run(
        ["git", "diff", "--quiet", "621d6cc", "--", "sim/review_endgame.h"],
        cwd=ROOT, check=False).returncode == 0
    gates = {
        "tactical": tactical["pass"],
        "oracle_unchanged": oracle_unchanged,
        "frozen": len(frozen) == 11 and all(row["pass"] for row in frozen.values()),
    }
    print(json.dumps({"gates": gates, "tactical": tactical, "frozen": frozen,
                      "seconds": round(perf_counter() - started, 3)}, ensure_ascii=True))
    return 0 if all(gates.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
