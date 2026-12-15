"""RV2 frozen controls, native rule regression, and move-type census."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter

if not sys.flags.isolated:
    raise SystemExit(subprocess.call([sys.executable, "-I", "-B", *sys.argv]))

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/rv2"))
from records import PIN, external, local
from frozen_gates import AUDIT_SHA, observed_golden
from integration import AUDIT_BASELINE, AUDIT_POLICIES, compare_audits, decision_audit

NATIVE = ROOT / "build/rv2_audit.exe"
FIELDS = ("games plies legal collisions reveal_events marshals draws at71 aligned early continued "
          "contact_after70 bomb_flag bomb_mine other_end code1 incomplete").split()
TYPES = [f"T{i}" for i in range(1, 15)] + ["T12-road", "T12-rail", "T4-long"]
RULING = "用户裁定 2026-12-12，外部 QQ 格式棋谱佐证（10,840／10,840 亮旗；42 局 71 手），未经 QQ 实测"
BOMBS = "外部棋谱佐证（18 次、94 次同消），未经 QQ 实测"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def profiles():
    result = {}
    for stem, name in (("ruleset-cw", "qq-four-dark-experimental-1-v2"),
                       ("ruleset-selfplay-cw", "four-dark-selfplay-elimination-2")):
        old = ROOT / "config" / (stem + ".json")
        new = ROOT / "config" / (stem + "-v2.json")
        expected = json.loads(old.read_bytes())
        expected["id"] = name
        expected["evidence_status"] = RULING
        for key, value in (("marshal_death.reveal_flag", True), ("draw.no_progress.limit", 71)):
            expected["experimental"][key] = value
            expected["evidence"][key] = RULING
        for key in ("combat.bomb_vs_flag", "combat.bomb_vs_mine"):
            expected["evidence"][key] = BOMBS
        if json.loads(new.read_bytes()) != expected:
            raise ValueError("unexpected profile change")
        result[stem] = dict(v1=digest(old), v2=digest(new))
    return result


def frozen_inputs():
    # Check the caller inventory at the opening baseline even after a fresh worktree checkout.
    base = "491f8e6"
    raw = subprocess.check_output(["git", "grep", "-l", "-E", r"ruleset(-selfplay)?-cw\.json", base,
                                   "--", "sim", "tools", "tests", "config", "web"], cwd=ROOT)
    callers = [line.split(":", 1)[1] for line in raw.decode().splitlines()
               if line.endswith((".py", ".h", ".cpp", ".json", ".ps1"))]
    return len(callers) == 22 and not subprocess.run(
        ["git", "diff", "--quiet", base, "--", *callers, "config/ruleset-cw.json",
         "config/ruleset-selfplay-cw.json", "config/observation.json", "config/observation-reveal.json",
         "tests/golden_seed42.sha256", "docs/review_inputs/c1-audit-baseline.jsonl"], cwd=ROOT).returncode


def audit(games, public):
    payload = "".join(f"{key[:16] if public else '-'} {tape}\n" for key, tape in sorted(games.items()))
    run = subprocess.run([NATIVE, "--audit"], cwd=ROOT, input=payload.encode("ascii"),
                         capture_output=True, timeout=480, check=True)
    counts, samples, *rows = run.stdout.decode("ascii").splitlines()
    out = dict(zip(FIELDS, map(int, counts.split()), strict=True))
    if out["games"] != len(games) or out["legal"] < out["plies"]:
        raise ValueError("incomplete native coverage")
    if public:
        out["examples"] = dict(zip(("reveal", "draw", "long_arc"), samples.split(), strict=True))
    elif samples != "- - -":
        raise ValueError("local witness not allowed")
    out["types"] = {}
    for tag, row in zip(TYPES, rows, strict=True):
        pos, choices, played, *examples = row.split()
        p, a, n = int(pos), int(choices), int(played)
        if not 0 <= n <= p <= min(a, out["plies"]) or a > out["legal"]:
            raise ValueError("invalid census denominator")
        flags = []
        if p >= 1000 and n == 0:
            flags.append("possibly_broad")
        if 100 * n * out["legal"] < a * out["plies"]:
            flags.append("rare")
        item = dict(positions=p, available=a, played=n, flags=flags)
        if flags and public:
            if len(set(examples)) != 3:
                raise ValueError("missing anonymous examples")
            item["examples"] = examples
        elif not public and examples:
            raise ValueError("local examples not allowed")
        out["types"][tag] = item
    return out


def valid(result, public):
    counts = result["types"]
    expected = (3235, 185, 42, 2) if public else (3873, 217, 46, 5)
    if tuple(result[k] for k in ("games", "draws", "at71", "contact_after70")) != expected:
        return False
    if public and tuple(result[k] for k in ("plies", "collisions", "marshals", "bomb_flag", "bomb_mine")) != (
            654829, 158940, 10840, 18, 94):
        return False
    if not public and tuple(result[k] for k in ("plies", "reveal_events", "marshals")) != (
            785510, 9223, 12837):
        return False
    return (result["early"] == result["continued"] == 0 and result["aligned"] == result["at71"]
            and result["other_end"] == result["code1"] == (1 if public else 4) and not result["incomplete"]
            and counts["T12"]["played"] == result["collisions"]
            and all(counts["T12"][key] == counts["T12-road"][key] + counts["T12-rail"][key]
                    for key in ("available", "played")))


def table_matches(report):
    text = (ROOT / "tests/rv2/CENSUS.md").read_text(encoding="utf8")
    rows = [line.strip("|").split("|") for line in text.splitlines() if line.startswith("|T")]
    if [row[0] for row in rows] != TYPES:
        return False
    for tag, _, *cells in rows:
        expected = []
        for label in ("external", "local"):
            data = report[label]
            row = data["types"][tag]
            expected.extend(f"{row[k]:,}" for k in ("positions", "available", "played"))
            scale = row["available"] * data["plies"]
            expected.append(f"{row['played'] * data['legal'] / scale:.4f}" if scale else "—")
        if cells != expected:
            return False
    return True


def main():
    start = perf_counter()
    gates = {}
    report = dict(gates=gates, archive_sha256=PIN)
    try:
        report["profiles"] = profiles()
        gates["config"] = True
        gates["unchanged_inputs"] = frozen_inputs()
        report["native_sha256"] = digest(NATIVE)
        result = subprocess.check_output([NATIVE], cwd=ROOT, timeout=60, stderr=subprocess.PIPE)
        report["fixtures"] = result.decode("ascii").strip()
        gates["fixtures"] = result.startswith(b"PASS ")
        for label, source in (("external", external), ("local", local)):
            report[label] = audit(source(), label == "external")
            gates[label] = valid(report[label], label == "external")
            if not gates[label]:
                break
        if all(gates.values()):
            gates["census_table"] = table_matches(report)
            report["golden_sha256"] = observed_golden()
            gates["golden"] = report["golden_sha256"] == (ROOT / "tests/golden_seed42.sha256").read_text().strip()
            report["c1_sha256"] = compare_audits(AUDIT_BASELINE.read_bytes(),
                                                 {p: decision_audit(p) for p in AUDIT_POLICIES})
            gates["c1"] = report["c1_sha256"] == AUDIT_SHA["C1"]
    except Exception as error:
        # No source paths, tapes, or program arguments in error reports.
        gates["execution"] = False
        report["error"] = type(error).__name__
    report["seconds"] = round(perf_counter()-start, 3)
    print(json.dumps(report, sort_keys=True))
    return int(not all(gates.values()))


if __name__ == "__main__":
    raise SystemExit(main())
