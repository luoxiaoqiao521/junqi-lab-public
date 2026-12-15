"""Run paired full-visibility evaluations from a registered configuration."""
from argparse import ArgumentParser
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import file_digest
import json
import os
from pathlib import Path
import subprocess
from time import monotonic

from build import ENGINE, HERE, ROOT, WORK
from diagnostics import split_table
from statistics_ev import LOOKS, boundary_constant, estimate

MODES = ("divergence", "whole", "panel")
SUBSETS = ("all", "first_response", "senior")
PANEL_KEYS = ("decisions", "eligible", "changed", "p17", "p18")


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def read(path):
    return [json.loads(line) for line in path.read_bytes().splitlines()]


def write_report(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def positive_int(value):
    return type(value) is int and value > 0


def validate(cfg):
    require(cfg["schema"] == "EV0001" and cfg["stage"] in ("screen", "confirm"), "wrong schema or stage")
    require((ROOT / cfg["rules"]).is_file(), "rules file is missing")
    require(positive_int(cfg["k"]) and 0 < cfg["alpha"] < 1, "invalid K or alpha")
    for arm in ("base", "treatment"):
        entry = cfg["arms"][arm]
        rules = entry["overrides"]
        require(entry["base"] == "v3-native" and isinstance(rules, list)
                and all(isinstance(s, str) and s.isidentifier() for s in rules)
                and len(set(rules)) == len(rules)
                and ("proof_full" not in rules or rules[0] == "proof_full"), f"invalid arm {arm}")
    modes = cfg["modes"]
    require(bool(modes), "at least one mode is required")
    for name, mode in modes.items():
        require(name in MODES and positive_int(mode["first_seed"]) and positive_int(mode["layouts"])
                and mode["first_seed"] + mode["layouts"] <= 2**64, f"invalid mode {name}")
        if name == "whole":
            require(type(mode["team"]) is int and mode["team"] in (0, 1), "invalid whole team")
        else:
            teams = mode.get("teams", [0, 1])
            require(isinstance(teams, list) and teams in ([0], [1], [0, 1], [1, 0]), "invalid treatment teams")
        if cfg["stage"] == "confirm" and name != "panel":
            require(mode["layouts"] >= 4 and mode["layouts"] % 4 == 0,
                    "confirmation requires four equal nonempty layout groups")
    hypotheses = cfg["hypotheses"]
    require(isinstance(hypotheses, list) and len({h["id"] for h in hypotheses}) == len(hypotheses),
            "hypothesis IDs must be distinct")
    for h in hypotheses:
        require(isinstance(h["id"], str) and h["id"] and h["mode"] in modes and h["mode"] != "panel"
                and h["subset"] in SUBSETS and (h["mode"] != "whole" or h["subset"] == "all")
                and h["delta_pp"] > 0, "invalid hypothesis")
        if cfg["stage"] == "screen":
            require(positive_int(h["formal_layouts"]), "screen requires formal_layouts for each hypothesis")
    for name in modes.keys() - {"panel"}:
        require(any(h["mode"] == name for h in hypotheses), f"no hypothesis registered for {name}")
    if cfg["stage"] == "screen":
        require(positive_int(cfg["screen_seconds"]) and cfg["screen_seconds"] <= 595,
                "screen budget must be 1–595 seconds")


def fingerprint(cfg, config_path):
    paths = [ROOT / cfg["rules"], ROOT / "config/observation-full.json",
             ENGINE, config_path.resolve(), *sorted(HERE.glob("*.cpp")), HERE / "overrides.h",
             HERE / "run.py", HERE / "statistics_ev.py", HERE / "diagnostics.py"]
    return dict(program_revision=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT,
                                                          text=True).strip(),
                sha256={p.name: digest(p) for p in paths}, visibility="all_identities")


def measure(cfg, mode, seed, timeout=None):
    spec = cfg["modes"][mode]
    mask = 1 << spec["team"] if mode == "whole" else sum(1 << t for t in spec.get("teams", [0, 1]))
    arms = [",".join(cfg["arms"][name]["overrides"]) for name in ("base", "treatment")]
    cmd = [ENGINE, ROOT / cfg["rules"], mode, str(seed), str(cfg["k"]), *arms, str(mask)]
    value = json.loads(subprocess.check_output(cmd, cwd=ROOT, timeout=timeout))
    return dict(value, schema="EV0001", mode=mode, seed=seed)


def batch(pool, cfg, mode, seeds, deadline=None):
    def game(seed):
        remaining = None if deadline is None else deadline - monotonic()
        if remaining is not None and remaining <= 0:
            return None
        try:
            return measure(cfg, mode, seed, remaining)
        except subprocess.TimeoutExpired:
            return None
    for row in pool.map(game, seeds):
        if row is None:
            break
        yield row


def totals(rows, mode):
    counts = Counter({key: 0 for key in PANEL_KEYS})
    for row in rows:
        for source in row["rotations"] if mode == "whole" else [row]:
            counts.update({key: source["panel"][key] for key in PANEL_KEYS})
    decisions = counts["decisions"]
    return dict(counts, opportunity_rate=counts["eligible"] / decisions if decisions else None,
                firing_rate=counts["changed"] / decisions if decisions else None)


def analysis(rows, cfg, h, z, prediction=False):
    team = cfg["modes"][h["mode"]].get("team", 0)
    formal = h["formal_layouts"] if prediction else None
    kwargs = dict(team=team, repeats=cfg["k"], formal_layouts=formal)
    score = estimate(rows, h, z, **kwargs)
    native = estimate(rows, h, z, native=True, **kwargs) if h["mode"] == "divergence" else None
    return dict(score=score, native=native)


def collect_mode(pool, cfg, name, spec, destination, fingerprints, deadline):
    hypotheses = [h for h in cfg["hypotheses"] if h["mode"] == name]
    screen = cfg["stage"] == "screen"
    confirm = not screen and bool(hypotheses)
    fractions = LOOKS if confirm else (1.0,)
    c = boundary_constant(cfg["alpha"] / max(1, len(cfg["hypotheses"])))
    first, limit = spec["first_seed"], spec["layouts"]
    rows, results = [], {h["id"]: [] for h in hypotheses}
    with (destination / f"{name}.jsonl").open("x", encoding="utf-8", newline="\n") as stream:
        for look, fraction in enumerate(fractions, 1):
            stop = int(limit * fraction)
            for row in batch(pool, cfg, name, range(first + len(rows), first + stop), deadline):
                rows.append(row)
                stream.write(json.dumps(dict(row, provenance=fingerprints), separators=(",", ":")) + "\n")
                stream.flush()
            for h in hypotheses:
                history = results[h["id"]]
                if confirm and history and history[-1]["score"]["status"] not in ("insufficient", "inconclusive"):
                    continue
                z = c / fraction ** .5
                result = analysis(rows, cfg, h, z, prediction=screen)
                history.append(dict(result, look=look if confirm else None, critical_z=z,
                                    status=result["score"]["status"] if confirm else "prediction"))
            if confirm and len(rows) != stop:
                raise RuntimeError("incomplete confirmation look")
            if confirm and all(history[-1]["score"]["status"] not in ("insufficient", "inconclusive")
                               for history in results.values()):
                break
    return dict(layouts=len(rows), planned_layouts=limit, panel=totals(rows, name),
                hypotheses=results, **split_table(rows, name))


def markdown(report):
    def number(value):
        return "—" if value is None else f"{value:.4f}"
    lines = [f"# EV {report['stage']}", "",
             "| Mode | Layouts | Decisions | Opportunities | Changes | Firing % | P17 | P18 |",
             "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for name, data in report["modes"].items():
        p = data["panel"]
        rate = None if p["firing_rate"] is None else 100 * p["firing_rate"]
        lines.append(f"| {name} | {data['layouts']} | {p['decisions']} | {p['eligible']} | "
                     f"{p['changed']} | {number(rate)} | {p['p17']} | {p['p18']} |")
    lines.extend(["", "| Hypothesis | Look | Lineup | Points | Estimate pp | CI pp | Layout noise pp | "
                  "Pair noise pp | Predicted half-width pp | Status |",
                  "| --- | ---: | --- | ---: | ---: | --- | ---: | ---: | ---: | --- |"])
    for data in report["modes"].values():
        for name, history in data["hypotheses"].items():
            for look in history:
                for field, label in (("score", "primary"), ("native", "v3")):
                    s = look[field]
                    if s is None:
                        continue
                    ci = "—" if s["ci_pp"] is None else " to ".join(map(number, s["ci_pp"]))
                    lines.append(f"| {name} | {look['look'] or '—'} | {label} | {s['points']} | "
                                 f"{number(s['estimate_pp'])} | {ci} | {number(s['layout_noise_pp'])} | "
                                 f"{number(s['pair_noise_pp'])} | "
                                 f"{number(s['predicted_halfwidth_pp'])} | {look['status']} |")
    lines.extend(["", "| Mode | Split | Level | Changes | Heuristic identified pp |",
                  "| --- | --- | --- | ---: | --- |"])
    for mode, data in report["modes"].items():
        for axis, levels in data["splits"].items():
            for level, cell in levels.items():
                if not cell["changed"]:
                    continue
                bounds = cell["heuristic_identified_pp"]
                effect = " to ".join(map(number, bounds)) if bounds else "—"
                lines.append(f"| {mode} | {axis} | {level} | {cell['changed']} | {effect} |")
    lines.extend(["", "| Mode | Seed | Rotation | Ply | Seat | Old | New | Timing and distance |",
                  "| --- | ---: | ---: | ---: | ---: | --- | --- | --- |"])
    for mode, data in report["modes"].items():
        for p in data["positions"]:
            lines.append(f"| {mode} | {p['seed']} | {p['rotation'] if p['rotation'] is not None else '—'} | "
                         f"{p['ply']} | {p['actor']} | {p['old']} | {p['next']} | "
                         f"{p['splits']['timing_distance']} |")
    return "\n".join(lines) + "\n"


def run_one(cfg, destination, pins, lanes, deadline):
    started = monotonic()
    validate(cfg)
    destination.mkdir(parents=True)
    report = dict(schema=cfg["schema"], stage=cfg["stage"], provenance=pins, arms=cfg["arms"],
                  k=cfg["k"], alpha=cfg["alpha"], hypotheses=cfg["hypotheses"], modes={})
    with ThreadPoolExecutor(lanes) as pool:
        for name, spec in cfg["modes"].items():
            # Split a screen deadline across modes so a slow first mode cannot consume all of it.
            mode_deadline = None if deadline is None else started + (deadline - started) * (
                len(report["modes"]) + 1) / len(cfg["modes"])
            report["modes"][name] = collect_mode(pool, cfg, name, spec, destination, pins, mode_deadline)
    write_report(destination / "report.json", report)
    (destination / "report.md").write_text(markdown(report), encoding="utf-8")
    write_report(destination / "runtime.json", dict(lanes=lanes, seconds=monotonic() - started))
    return report


def run(config_path, destination, lanes=None):
    started = monotonic()
    cfg = json.loads(config_path.read_bytes())
    if lanes is None:
        lanes = cfg.get("lanes", max(1, (os.cpu_count() or 1) - 1))
    require(positive_int(lanes), "lanes must be a positive integer")
    pins = fingerprint(cfg, config_path)
    if "comparisons" not in cfg:
        deadline = started + cfg["screen_seconds"] if cfg["stage"] == "screen" else None
        return run_one(cfg, destination, pins, lanes, deadline)

    comparisons = cfg.pop("comparisons")
    names = [spec["id"] for spec in comparisons]
    seconds = cfg["screen_seconds"]
    require(cfg["stage"] == "screen" and positive_int(seconds) and seconds <= 595,
            "comparison suites require a bounded screen")
    require(names and all(isinstance(name, str) and name.isidentifier() for name in names)
            and len(set(names)) == len(names), "comparison IDs must be distinct identifiers")
    explicit = [dict(cfg, **{key: spec[key] for key in ("arms", "modes", "hypotheses")})
                for spec in comparisons]
    for comparison in explicit:
        validate(comparison)
    destination.mkdir(parents=True)
    report = dict(schema=cfg["schema"], stage="screen", provenance=pins, comparisons={})
    text = []
    for i, (name, comparison) in enumerate(zip(names, explicit, strict=True), 1):
        result = run_one(comparison, destination / name, dict(pins, comparison=name), lanes,
                         started + i * seconds / len(names))
        report["comparisons"][name] = result
        text.extend([f"# {name}", markdown(result)])
    write_report(destination / "report.json", report)
    (destination / "report.md").write_text("\n".join(text), encoding="utf-8")
    write_report(destination / "runtime.json", dict(lanes=lanes, seconds=monotonic() - started))
    return report


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--lanes", type=int)
    parser.add_argument("--phase", choices=("pilot", "confirm"))
    args = parser.parse_args()
    out = args.output or WORK / args.config.stem
    if args.phase:
        from search_match import run_match
        run_match(args.config, out, args.phase, args.lanes)
    else:
        run(args.config, out, args.lanes)
    print(json.dumps(dict(report=str(out / "report.json"))))


if __name__ == "__main__":
    main()
