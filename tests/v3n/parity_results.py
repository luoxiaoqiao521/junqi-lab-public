"""Check the complete, non-overlapping parity panel and summarize its counts."""

import json

from parity import EVIDENCE, FIRST_SEED, FROZEN, PROFILES


def summarize():
    totals = {p: dict(games=0, reference_decisions=0, forced_decisions=0,
                      independent_matched=0, mismatches=0, independent_differences=0,
                      collisions=0, captured=0, reveals=0, retirements=0) for p in PROFILES}
    seen = set()
    binaries = set()
    for first in range(0, 100, 20):
        path = EVIDENCE / f"parity-{first:03d}-{first+20:03d}.log"
        with path.open(encoding="utf-8-sig") as stream:
            records = [json.loads(line) for line in stream if line.startswith("{")]
        if not records:
            raise ValueError(f"missing parity results in {path.name}")
        rows, receipt = records[:-1], records[-1]
        if len(rows) != 40 or receipt.get("games") != 40:
            raise ValueError(f"incomplete panel block {path.name}")
        if receipt.get("passed") is not True or receipt.get("decisions") != sum(r["forced_decisions"] for r in rows):
            raise ValueError(f"failed or incomplete parity comparison in {path.name}")
        expected = {(profile, FIRST_SEED + offset * 100 + i)
                    for offset, profile in enumerate(PROFILES) for i in range(first, first + 20)}
        actual = {(row["profile"], row["seed"]) for row in rows}
        if expected != actual or seen & actual:
            raise ValueError(f"wrong panel block seeds {path.name}")
        seen |= actual
        for row in rows:
            tally = totals[row["profile"]]
            if row["reference_sha256"] != FROZEN or len(row["decisions"]) != 4 or not all(row["decisions"]):
                raise ValueError(f"unexpected yardstick or seat coverage in {path.name}")
            if row["result"]["kind"] == "technical" or row["forced_decisions"] != sum(row["decisions"]):
                raise ValueError(f"technical result or incomplete teacher replay in {path.name}")
            binaries.add((row["engine_sha256"], row["native_sha256"]))
            tally["games"] += 1
            tally["reference_decisions"] += sum(row["decisions"])
            tally["mismatches"] += len(row["forced_mismatches"])
            tally["independent_differences"] += int(row["independent_first_difference"] is not None or
                                                    row["native_events_sha256"] != row["reference_events_sha256"])
            for key in ("forced_decisions", "independent_matched", "collisions", "captured", "reveals", "retirements"):
                tally[key] += row[key]
    if len(binaries) != 1:
        raise ValueError("mixed native binaries used during the parity panel")
    passed = all(t["games"] == 100 and t["reference_decisions"] == t["forced_decisions"] == t["independent_matched"]
                 and not (t["mismatches"] or t["independent_differences"]) for t in totals.values())
    engine, adapter = binaries.pop()
    return dict(passed=passed, profiles=totals, engine_sha256=engine, adapter_sha256=adapter)


if __name__ == "__main__":
    summary = summarize()
    print(json.dumps(summary))
    raise SystemExit(0 if summary["passed"] else 1)
