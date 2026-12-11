"""Verify EV against frozen IB records and exercise the complete runner."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
from threading import Event, Thread
from time import monotonic

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ev"))
from build import ENGINE, ROOT, WORK
from run import digest, measure, read, run, write_report
from statistics_ev import LOOKS, boundary_constant, estimate

ARCHIVE = Path("D:/junqi-lab/build/ib")
SCREEN = ROOT / "config/ev-screen-ib-first.json"
AUDIT = WORK / "verification"
PILOT_HASHES = {
    "roots": "f2966fb82bc0066f011a90fb81f8546a789b2dc2069e15ca481a47d3a31f5780",
    "whole": "d3a2f053b8b533027172e533afa1cd0f932a9be2c4042592f19b6ee4f20441a2",
}
FORMAL = [
    ("roots-a", 82511001, 2900, 425.30, "d227cd03f78f51d99e6e28cd185af90f588243d9eb4c5a5f3eeef734c2aa61f0"),
    ("roots-b", 82515001, 2900, 425.36, "ea7c379361a26c2dd82d7b8ff5baa7360fda38e40abfe5f6e0cf2e720e182374"),
    ("roots-c", 82519001, 2900, 395.83, "8f118d7653d25ace25e701375c101a9881d993b03bd9f42d992c41c12634443d"),
    ("whole", 82525001, 6300, 873.80, "563b069e6e1d9a0b291fcd54d3cf22c3cb741b5e1f28f92fd04ef871f4b7029f"),
]


def pilot_config():
    pilot = json.loads((ROOT / "tests/ib/pilot.json").read_bytes())
    cfg = json.loads(SCREEN.read_bytes())
    spec = cfg.pop("comparisons")[0]
    cfg.update({key: spec[key] for key in ("arms", "modes", "hypotheses")})
    cfg["arms"]["treatment"]["overrides"] = ["intruder_bomb"]
    cfg["k"] = pilot["repeats"]
    cfg["modes"] = {mode: {key: pilot[stage][key] for key in ("first_seed", "layouts")}
                    for mode, stage in (("divergence", "roots"), ("whole", "whole"))}
    cfg["modes"]["whole"]["team"] = 0
    return cfg


def witness(mode, expected, result):
    assert (result["seed"], result["layout"], result["first"]) == (
        expected["seed"], expected["layout"], expected["first"]), (mode, expected["seed"])
    if mode == "divergence":
        assert expected["end"] == result["end"], expected["seed"]
        guard = [r for r in expected["roots"] if r["guard"]]
        changes = [r for r in guard if r["old"] != r["next"]]
        assert (len(guard), len(changes)) == (result["panel"]["eligible"], result["panel"]["changed"])
        fields = ("ply", "actor", "rank", "first_response", "old", "next", "native", "heuristic")
        for index, (reference, collected) in enumerate(zip(changes, result["roots"], strict=True)):
            assert all(collected[key] == reference[key] for key in fields), (expected["seed"], index)
        return len(guard), len(changes)
    fields = ("rotation", "first", "off", "on")
    for reference, collected in zip(expected["rotations"], result["rotations"], strict=True):
        assert all(collected[key] == reference[key] for key in fields), expected["seed"]
        for key in ("eligible", "changed"):
            assert collected["panel"][key] == reference[key], expected["seed"]
    return 0, 0


def benchmark(cfg, source, lanes):
    import psutil

    parent = psutil.Process()
    stop = Event()
    peak = active_peak = 0

    def sample():
        nonlocal peak, active_peak
        while not stop.is_set():
            children = parent.children()
            rss = parent.memory_info().rss
            for process in children:
                try:
                    rss += process.memory_info().rss
                except psutil.NoSuchProcess:
                    pass
            peak = max(peak, rss)
            active_peak = max(active_peak, len(children))
            stop.wait(.02)

    monitor = Thread(target=sample)
    monitor.start()
    result = {}
    try:
        with ThreadPoolExecutor(lanes) as pool:
            for mode, records in source.items():
                started = monotonic()
                rows = list(pool.map(lambda row: measure(cfg, mode, row["seed"]), records))
                elapsed = monotonic() - started
                result[mode] = dict(rows=rows, layouts=len(rows), seconds=elapsed,
                                    layouts_per_second=len(rows) / elapsed)
    finally:
        stop.set()
        monitor.join()
    return result, dict(peak_sampled_rss_bytes=peak, active_lanes_peak=active_peak)


def verify_lanes(cfg):
    # The same config and executable run through all three modes and produce
    # byte-identical scientific artifacts at both lane counts.
    for spec in cfg["modes"].values():
        spec["layouts"] = 22
    cfg["modes"]["panel"] = dict(cfg["modes"]["divergence"], teams=[1])
    path = AUDIT / "invariance.json"
    write_report(path, cfg)
    names = ["divergence.jsonl", "whole.jsonl", "panel.jsonl", "report.json", "report.md"]
    for lanes in (1, 11):
        run(path, AUDIT / str(lanes), lanes)
    equal = {name: digest(AUDIT / "1" / name) for name in names}
    assert equal == {name: digest(AUDIT / "11" / name) for name in names}
    assert all(len(read(AUDIT / "11" / f"{mode}.jsonl")) == 22 for mode in ("divergence", "whole", "panel"))
    changes = [change for row in read(AUDIT / "11" / "panel.jsonl") for change in row["panel"]["changes"]]
    assert changes and all(change["actor"] % 2 == 1 for change in changes)
    return equal


def confirm_control(cfg):
    cfg["stage"] = "confirm"
    cfg["arms"]["treatment"]["overrides"] = []
    cfg["hypotheses"] = [h for h in cfg["hypotheses"] if h["mode"] == "whole"]
    cfg["modes"] = {"whole": dict(cfg["modes"]["whole"], layouts=8)}
    path = AUDIT / "confirmation-control.json"
    write_report(path, cfg)
    outcome = run(path, AUDIT / "confirmation-control", 2)["modes"]["whole"]
    history, = outcome["hypotheses"].values()
    assert len(history) == 1 and history[0]["status"] == "equivalent" and outcome["layouts"] == 2
    return digest(AUDIT / "confirmation-control" / "report.json")


def saved_seconds(indices, used):
    start, total = 0, 0
    for index in indices:
        _, _, size, seconds, _ = FORMAL[index]
        total += seconds * max(0, min(size, start + size - used)) / size
        start += size
    return total


def sequential(archive):
    data = {}
    for name, seed, size, _, sha in FORMAL:
        path = archive / "formal" / name / "block-000000.bin"
        assert digest(path) == sha
        rows = read(path)
        assert [r["seed"] for r in rows] == list(range(seed, seed + size))
        data[name] = rows
    roots = [row for name in ("roots-a", "roots-b", "roots-c") for row in data[name]]
    c = boundary_constant(.05 / 4)
    specs = [("H1", "ib_guard", roots, [0, 1, 2], 3), ("H2", "ib_h2", roots, [0, 1, 2], 3),
             ("H3", "ib_h3", roots, [0, 1, 2], 3), ("H4", "all", data["whole"], [3], 1)]
    result = {}
    for label, subset, rows, blocks, delta in specs:
        h = dict(mode="divergence" if rows is roots else "whole", subset=subset, delta_pp=delta)
        n = len(rows)
        looks = []
        for i, fraction in enumerate(LOOKS, 1):
            used = int(fraction * n)
            z = c / fraction ** .5
            score = estimate(rows[:used], h, z, repeats=3)
            looks.append(dict(score, look=i, critical_z=z))
            if score["status"] not in ("insufficient", "inconclusive"):
                break
        result[label] = dict(looks=looks, stop_look=looks[-1]["look"], layouts_saved=n-used,
                             fraction_saved=(n-used)/n, estimated_seconds_saved=saved_seconds(blocks, used))
    joint = max(result[h]["looks"][-1]["layouts"] for h in ("H1", "H2", "H3"))
    result["combined"] = dict(layouts_saved=len(roots)-joint + result["H4"]["layouts_saved"],
                              estimated_seconds_saved=saved_seconds([0, 1, 2], joint)
                              + result["H4"]["estimated_seconds_saved"])
    return result


def collect(archive):
    AUDIT.mkdir(parents=True)
    cfg = pilot_config()
    source = {}
    for mode, stage in (("divergence", "roots"), ("whole", "whole")):
        path = archive / f"{stage}.jsonl"
        assert digest(path) == PILOT_HASHES[stage]
        source[mode] = read(path)
        spec = cfg["modes"][mode]
        assert [r["seed"] for r in source[mode]] == list(range(spec["first_seed"], spec["first_seed"]+spec["layouts"]))
    rates, samples = {}, {}
    for lanes in (11, 6):
        by_mode, memory = benchmark(cfg, source, lanes)
        rates[str(lanes)] = memory
        samples[lanes] = {mode: data.pop("rows") for mode, data in by_mode.items()}
        rates[str(lanes)]["modes"] = by_mode
        print(json.dumps(dict(lanes=lanes, benchmark=rates[str(lanes)])), flush=True)
    assert samples[11] == samples[6]
    eligible = changed = 0
    for mode, records in source.items():
        for reference, observed in zip(records, samples[11][mode], strict=True):
            a, b = witness(mode, reference, observed)
            eligible += a
            changed += b
    assert (eligible, changed, len(source["whole"])) == (1136, 847, 160)
    for mode, rows in samples[11].items():
        path = AUDIT / f"ib-{mode}.jsonl"
        with path.open("x", encoding="utf-8") as stream:
            for row in rows:
                stream.write(json.dumps(row, separators=(",", ":")) + "\n")
    result = dict(gates=dict(reproduction=True, lane_invariance=True, sequential_replay=True,
                             confirmation_control=True),
                  hashes=dict(engine=digest(ENGINE), pilot=PILOT_HASHES), opportunities=eligible,
                  changed_roots=changed, whole_layouts=len(source["whole"]), rates=rates,
                  invariance=verify_lanes(cfg), confirmation=confirm_control(cfg), sequential=sequential(archive))
    write_report(AUDIT / "evidence.json", result)


def verify(archive):
    evidence = json.loads((AUDIT / "evidence.json").read_bytes())
    assert digest(ENGINE) == evidence["hashes"]["engine"]
    for mode, stage in (("divergence", "roots"), ("whole", "whole")):
        path = archive / f"{stage}.jsonl"
        assert digest(path) == PILOT_HASHES[stage]
        rows = read(AUDIT / f"ib-{mode}.jsonl")
        for reference, row in zip(read(path), rows, strict=True):
            witness(mode, reference, row)
    for name, sha in evidence["invariance"].items():
        assert digest(AUDIT / "1" / name) == digest(AUDIT / "11" / name) == sha
    assert digest(AUDIT / "confirmation-control" / "report.json") == evidence["confirmation"]
    assert evidence["sequential"] == sequential(archive)
    destination = WORK / SCREEN.stem
    screen = json.loads((destination / "report.json").read_bytes())
    assert screen["stage"] == "screen" and screen["provenance"]["sha256"][ENGINE.name] == digest(ENGINE)
    assert screen["provenance"]["sha256"][SCREEN.name] == digest(SCREEN)
    assert list(screen["comparisons"]) == ["first", "first_or_near"]
    for name, comparison in screen["comparisons"].items():
        for mode, data in comparison["modes"].items():
            changed = data["panel"]["changed"]
            assert data["layouts"] == data["planned_layouts"] and changed > 0
            for cells in data["splits"].values():
                assert sum(cell["changed"] for cell in cells.values()) == changed
            joint = data["splits"]["timing_distance"]
            assert joint["first"]["changed"] > 0
            later = joint["later_near"]["changed"]
            assert (later > 0 if name == "first_or_near" else later == 0)
            assert joint["first"]["changed"] + later == changed
            assert data["positions"] and all("ply" in p for p in data["positions"])
            for history in data["hypotheses"].values():
                assert len(history) == 1 and history[0]["score"]["predicted_halfwidth_pp"] > 0
    first, near = [read(destination / name / "divergence.jsonl")
                   for name in ("first", "first_or_near")]
    for left, right in zip(first, near, strict=True):
        assert all(left[key] == right[key] for key in ("seed", "layout", "end"))
        assert left["roots"] == [r for r in right["roots"] if r["first_response"]]
    old, new = [read(destination / name / "whole.jsonl") for name in ("first", "first_or_near")]
    for left, right in zip(old, new, strict=True):
        assert all(left[key] == right[key] for key in ("seed", "layout", "first"))
        assert [r["off"] for r in left["rotations"]] == [r["off"] for r in right["rotations"]]
    subprocess.run([ENGINE, ROOT / pilot_config()["rules"], "controls"], check=True)
    print(json.dumps(dict(gates=dict(evidence["gates"], screen=True, controls=True),
                          exact=True, opportunities=evidence["opportunities"],
                          changed_roots=evidence["changed_roots"], whole_layouts=evidence["whole_layouts"],
                          replay=evidence["sequential"]["combined"], hashes=evidence["hashes"])))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--collect", action="store_true")
    parser.add_argument("--archive", default=ARCHIVE, type=Path)
    args = parser.parse_args()
    if args.collect:
        collect(args.archive)
    else:
        verify(args.archive)


if __name__ == "__main__":
    main()
