"""Reproduce B1-1 using sealed H1 and T1 traces, with aggregate outputs only."""

from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
from random import Random
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tests")]

from chain_h_factors import COUNTERS, engine_games, human_games, native_rows, peak_memory
from chain_h_t1_regenerate import PANEL_SHA, PRIOR, PRIOR_HASH, WORK, freeze_inputs, trace_path
from frozen_gates import frozen_gates

KEYS = ("roots", "contact_roots", "opportunities", "selected", "selected_qualified",
        "active_bombs", "active_large", "opportunity_large", "comparisons",
        "chosen_mass", "alternative_mass", "best_mass")
TRACE_SHA = "d0db29eb1852022dfedee25adf1bb8cceb1896351f44574415b359c4391ba463"
OUTPUT = ROOT / "build/b1-opportunities.json"


def verify_trace_seal():
    _, keys, _ = freeze_inputs()
    paths = [trace_path(*key) for key in keys]
    if set(paths) != set((WORK / "traces").glob("*.jsonl.gz")):
        raise ValueError("sealed T1 file set differs")
    digest = sha256(b"".join(sha256(path.read_bytes()).digest() for path in paths)).hexdigest()
    if digest != TRACE_SHA:
        raise ValueError("sealed T1 event digest differs")


def counters(line, index, game):
    fields = line.split()
    width = 4 * len(COUNTERS) * 2
    if tuple(map(int, fields[:3])) != (index, game.result, game.plies) or len(fields) != 3+width+4*len(KEYS):
        raise ValueError("native replay row differs")
    h2 = list(map(int, fields[3:3+width]))
    payload = fields[3+width:]
    rows = []
    for seat in range(4):
        values = payload[seat*len(KEYS):(seat+1)*len(KEYS)]
        row = Counter(dict(zip(KEYS, [*map(int, values[:9]), *map(float, values[9:])], strict=True)))
        if not (0 <= row["comparisons"] <= row["selected"] <= row["opportunities"] <=
                row["contact_roots"] <= row["roots"] and
                0 <= row["opportunity_large"] <= row["selected_qualified"] <= row["selected"] <=
                row["active_bombs"] <= row["contact_roots"] and
                0 <= row["chosen_mass"] <= row["best_mass"] <= row["comparisons"] and
                0 <= row["alternative_mass"] <= row["best_mass"]):
            raise ValueError("inconsistent opportunity counters")
        offset = 2*(seat*len(COUNTERS)+COUNTERS.index("bomb"))
        if (row["active_large"], row["active_bombs"]) != tuple(h2[offset:offset+2]):
            raise ValueError("H2 bomb label cross-check failed")
        rows.append(row)
    if sum(row["roots"] for row in rows) != game.plies:
        raise ValueError("acting roots do not cover the trace")
    return rows


def collect(games):
    families = defaultdict(lambda: defaultdict(Counter))
    counts = Counter()
    for index, (line, game) in enumerate(native_rows(games, PRIOR)):
        rows = counters(line, index, game)
        counts[game.group] += 1
        groups = (game.group, "t1") if game.focal is not None else (game.group,)
        for group in groups:
            for seat in (range(4) if game.focal is None else (game.focal,)):
                families[group][game.family].update(rows[seat])
    return counts, families


def summarize(blocks):
    row = sum(blocks.values(), Counter())
    row["families"] = len(blocks)
    for label, numerator, denominator in (
        ("opportunity_rate", "opportunities", "roots"),
        ("choice_rate", "selected", "opportunities"),
        ("qualified_choice_rate", "selected_qualified", "opportunities"),
        ("chosen_mean", "chosen_mass", "comparisons"),
        ("alternative_mean", "alternative_mass", "comparisons"),
        ("best_mean", "best_mass", "comparisons"),
    ):
        row[label] = row[numerator]/row[denominator] if row[denominator] else None
    return row


def selection_rate(blocks):
    denominator = sum(n for _, n in blocks)
    return sum(k for k, _ in blocks)/denominator if denominator else None


def selection_gap(human, engine):
    left, right = ([(row["selected"], row["opportunities"]) for row in blocks.values()]
                   for blocks in (human, engine))
    point_left, point_right = selection_rate(left), selection_rate(right)
    if point_left is None or point_right is None:
        return dict(difference_pp=None, interval_pp=None)
    rng = Random(194963)
    differences = []
    for _ in range(6000):
        x = selection_rate(rng.choices(left, k=len(left)))
        y = selection_rate(rng.choices(right, k=len(right)))
        if x is not None and y is not None:
            differences.append(100*(x-y))
    if len(differences) != 6000:
        raise ValueError("choice rate missing in a bootstrap resample")
    differences.sort()
    return dict(difference_pp=100*(point_left-point_right), interval_pp=[differences[150], differences[5849]])


def main():
    started = perf_counter()
    verify_trace_seal()
    games = list(human_games()) + list(engine_games(required=True))
    counts, families = collect(games)
    groups = {name: summarize(blocks) for name, blocks in families.items()}
    gaps = {name: selection_gap(families["human"], families[name]) for name in ("t1", "dark", "reveal")}
    primary = gaps["t1"]
    proceed = (primary["difference_pp"] is not None and primary["difference_pp"] >= 10 and
               primary["interval_pp"][0] > 0)
    replay_seconds = perf_counter()-started
    frozen = frozen_gates()
    gates = {name: row["pass"] for name, row in frozen.items()}
    gates.update(frozen_count=len(frozen)==11, complete_replay=counts==dict(human=913, dark=316, reveal=316),
                 frozen_layout_families=groups["human"]["families"]==913 and
                 all(groups[name]["families"]==79 for name in ("t1", "dark", "reveal")),
                 sealed_traces=True, h2_labels=True, no_new_panel_games=True)
    output = dict(gates=gates, games=counts, groups=groups, selection_gaps=gaps, enter_b1_2=proceed,
                  prior_sha256=PRIOR_HASH, panel_sha256=PANEL_SHA, trace_sha256=TRACE_SHA,
                  analysis_seconds=replay_seconds, seconds=perf_counter()-started,
                  python_peak_working_set_bytes=peak_memory(), new_evaluation_games=0, promotion_games=0)
    pending = OUTPUT.with_suffix(".tmp")
    line = json.dumps(output, sort_keys=True)
    pending.write_text(line+"\n", encoding="ascii")
    pending.replace(OUTPUT)
    print(line)
    return 0 if all(gates.values()) else 1


if __name__ == "__main__":
    try:
        if len(sys.argv) != 1:
            raise SystemExit("Usage: b1-bomb-value.py")
        raise SystemExit(main())
    except Exception as error:
        if isinstance(error, ValueError) and error.args and isinstance(error.args[0], str):
            print(error.args[0], file=sys.stderr)
        raise SystemExit(f"B1 verification failed ({type(error).__name__})") from None
