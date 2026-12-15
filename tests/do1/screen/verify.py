"""Check aggregate certificates and, on the measuring machine, replay every look."""
import argparse
from collections import Counter
import json
from math import isclose
import subprocess

from packages import build, header, previous
from runner import BUDGET, FROZEN, HERE, ROOT, WORK, b_header, journal, require
from measure import BOUND, elo, llr
from series import allowance, path, summary

RECORD = HERE / "evidence.json"


def check_batches():
    # Every possible pending point total. Even the extreme outcomes must
    # stay inside both boundaries until the final pair in the batch.
    for cap in (150, 200):
        for n in range(cap):
            for total in range(4*n + 1):
                if abs(llr(n, total)) >= BOUND:
                    continue
                count = allowance(n, total, total, cap, 4)
                require(1 <= count <= min(4, cap - n), "batch size")
                for k in range(1, count):
                    require(llr(n+k, total+4*k) < BOUND and llr(n+k, total) > -BOUND, "batch overshoot")


def check_panel(rows, head):
    seeds = [r["seed"] for r in rows[::2]]
    first = head["seed"]
    if head["arm"] == "B":
        require(seeds == list(range(first, first + len(seeds))), "B continuation sequence")
        return
    require(sorted(set(seeds)) == seeds and first <= min(seeds) <= max(seeds) < first + 20000, "fresh panel")
    for r in rows:
        for i, label in enumerate(("d1", "gate")):
            require(0 <= r["active"][i] <= min(r[label]["n"], r["queries"][i]), "prediction coverage")
        if head["arm"] == "BL":
            require(0 < r["max_nodes_opp"] <= BUDGET and 0 < r["nodes_opp"] <= BUDGET * r["gate"]["n"]
                    and r["gate"]["max_ms"] <= 2000, "L work guard")
        else:
            require(r["nodes_opp"] == r["queries"][1] == 0, "wrong opponent")


def collect(head):
    arm, cap = head["arm"], head["cap"]
    result = previous(arm, head)
    ledger, rows = journal(head)
    check_panel(rows, head)
    replay = summary(rows, cap, BUDGET)
    require(all(result[k] == value for k, value in replay.items()), "summary replay")
    replay["stats"].pop("vs_zero_changed")  # only measured in the feasibility probe
    looks = [path(rows[:i], cap)["llr"] for i in range(2, len(rows), 2)]
    replay.update(header=head, ledger=result["ledger"], native=result["native"], previous_llr=looks[-1],
                  max_previous_low=max(x[0] for x in looks), min_previous_high=min(x[1] for x in looks),
                  executables=sorted({json.loads(b)["exe"] for b in ledger.read_bytes().splitlines()[1:]}))
    if arm != "B":
        for key in ("active", "queries"):
            replay[key] = [sum(r[key][i] for r in rows) for i in range(2)]
    if arm == "BL":
        replay["stats"]["L"] = dict(depth2=sum(r["depth2_opp"] for r in rows),
                                    nodes=sum(r["nodes_opp"] for r in rows),
                                    max_nodes=max(r["max_nodes_opp"] for r in rows))
    return replay


def check_result(r, head, native):
    n, cap = r["n"], head["cap"]
    require(r["header"] == head and 0 < n <= cap and r["cap"] == cap, "screen pin")
    require(r["native"] == native and native["isolation"] == 16 and native["budget"] == BUDGET, "native pin")
    games = Counter()
    for pair, count in r["transitions"].items():
        for outcome in pair.split("->"):
            games[outcome] += count
    require([games[x] for x in ("win", "draw", "loss", "truncated")] == r["wdl"]
            and sum(r["wdl"]) == sum(games.values()) == 2*n, "score histogram")
    w, d, _, u = r["wdl"]
    units = [2*w + d, 2*w + d + 2*u]
    require(units == [r["lo"], r["hi"]] and r["score"] == [x/(4*n) for x in units]
            and r["elo"] == [elo(p) for p in r["score"]], "score bounds")
    low, high = [llr(n, x) for x in units]
    require([low, high] == r["llr"] and r["previous_llr"][0] <= r["max_previous_low"] < BOUND
            and r["previous_llr"][1] >= r["min_previous_high"] > -BOUND, "early crossing")
    verdict = "accept" if low >= BOUND else "reject" if high <= -BOUND else "undecided" if n == cap else "pending"
    require(verdict == r["verdict"] != "pending", "stop")
    stats = r["stats"]
    require(isclose(stats["d1"]["n"] + stats["gate"]["n"], 2*n*r["mean_plies"]), "timed moves")
    sides = [(stats, stats["d1"])]
    if head["arm"] == "BL":
        sides.append((stats["L"], stats["gate"]))
    for work, time in sides:
        require(0 < time["avg_ms"] <= time["max_ms"] <= 2000 and 0 < work["max_nodes"] <= BUDGET
                and 0 < work["nodes"] <= BUDGET*time["n"] and 0 < work["depth2"] <= time["n"], "D1 guard")
    if head["arm"] != "B":
        require(native["B_parity"] == 16 and native["changed_values"] > 0
                and all(0 < r["active"][i] <= r["queries"][i] for i in range(len(sides))), "inactive package")


def verify(write):
    check_batches()
    b = b_header()
    exe = build()
    pins = {"B": b, "L": header("L", exe), "BL": header("BL", exe)}
    native = json.loads(subprocess.check_output([exe, "test"], cwd=ROOT, timeout=100))
    base = {k: FROZEN["metadata"][k] for k in ("isolation", "rules", "observation", "prior")}
    base["budget"] = BUDGET
    recorded = {} if write else json.loads(RECORD.read_bytes())
    local = all((WORK/f"result-{arm}.json").exists() for arm in pins)
    require(not write or local, "no local measurements")
    for arm, pin in pins.items():
        if local:
            current = collect(pin)
            if write:
                recorded[arm] = current
            require(current == recorded[arm], "ledger differs from certificate")
        check_result(recorded[arm], pin, base if arm == "B" else native)
    require(recorded["B"]["verdict"] == "accept", "kill rule")
    if write:
        RECORD.write_text(json.dumps(recorded, indent=2)+"\n", encoding="utf8")
    print(json.dumps(dict(gates=dict(configuration=True, isolation=True, screens=True, kill_rule_checked=True),
                          kill_triggered=False, replayed_local_ledgers=local, packages=pins["L"]["packages"],
                          series={a: [r["n"], r["wdl"], r["verdict"], r["ledger"]] for a, r in recorded.items()})))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--collect", action="store_true", help="create the certificate from all three local ledgers")
    verify(parser.parse_args().collect)
