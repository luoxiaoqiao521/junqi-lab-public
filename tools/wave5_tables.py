"""Fixed Wave 4 controls and serial Wave 5 arena schedules."""
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
import subprocess

from arena_runner import ROOT
from serial_worker import read, write_receipt
from wave4_arena_runtime import fingerprint
import wave4_arena_runtime as arena
import serial_wave4_v5 as previous

WORK = ROOT / "build/wave5"
ARCHIVE = ROOT / "build/wave4/wave4-v5-gate-e32574385d6626c1759c"
ENGINE = ARCHIVE / "wave4.exe"
DEVELOPMENT = previous.FROZEN / "dev-list.json"
FEATURES = dict(omission="use_omission_ledger", persona="use_persona_ally",
                arms="use_combined_arms", stealth="use_observer_stealth")
VARIANTS = {name: WORK / "players" / f"without-{name}.py" for name in FEATURES}
CANDIDATE = WORK / "players/grandmaster_v5_calibrated.py"
FRESH_LOCK = WORK / "fresh/layouts-lock-v2.json"
PANELS = {
    "dark-dev-single": ("dark", "dev", "single", 4),
    "dark-dev-mirror": ("dark", "dev", "mirror", 2),
    "reveal-dev-mirror": ("reveal", "dev", "mirror", 2),
    "dark-new-single": ("dark", "new", "single", 3),
}
PARTNERS = ("v3", "flag-route", "heuristic-3")
RIVALS = ("v3", "race")


@dataclass
class Case:
    key: str
    table: int
    family: int
    focal: int
    context: str
    opening: Path
    first: int
    episode: int
    full: dict
    baseline: dict | None = None


def verify_archived_players():
    registered = read(ARCHIVE/"gate.json")["assets"]
    current = {
        "players": {name: fingerprint(arena.SCRIPTS[name]) for name in ("v3", "race", "graft")},
        "rules": {name: fingerprint(path) for name, path in arena.PROFILES.items()},
    }
    if any(fp != registered["players"][name] for name, fp in current["players"].items()) or (
            current["rules"] != registered["rules"]):
        raise ValueError("Wave 4 controls changed since the archived matrix")
    return current


def prepare_variants():
    verify_archived_players()
    source = arena.SCRIPTS["graft"].read_text(encoding="utf-8")
    template = "    run(sys.stdin, sys.stdout)"
    if source.count(template) != 1:
        raise ValueError("frozen v5 entry point changed")
    for name, path in VARIANTS.items():
        patch = f"    run(sys.stdin, sys.stdout, config={{{FEATURES[name]!r}: False}})"
        output = source.replace(template, patch)
        compile(output, str(path), "exec")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and path.read_text(encoding="utf-8") != output:
            raise ValueError("would mutate a frozen ablation contestant")
        if not path.exists():
            path.write_text(output, encoding="utf-8", newline="\n")


def oracle_openings(source):
    previous_rows = read(ARCHIVE/"layouts-lock.json")[source]
    current = previous.manifest(ARCHIVE, source)
    records = [dict(table=table, group=family, sha256=fingerprint(path))
               for table, family, path in current]
    if records != previous_rows:
        raise ValueError("development or archived generated layout changed")
    return current


def historical_case(kind, profile, source, table, family, opening):
    row = read(ARCHIVE/f"{profile}-{source}-{table:02d}.json")
    if row["profile"] != profile or row["source"] != source:
        raise ValueError("archived table profile mismatch")
    if kind == "mirror":
        duel, = [r for r in row["mirrors"] if r["name"] == "graft" and r["context"] == "v3"]
        if duel["table"] != table or duel["group"] != family:
            raise ValueError("archived mirror family mismatch")
        return [Case(f"{table:02d}-t{team}", table, family, team, "v3", opening, table % 4,
                     1+table*4, game) for team,game in enumerate(duel["legs"])]
    cases = []
    for r in row["single"]:
        if r["table"] != table or r["group"] != family:
            raise ValueError("archived single-seat family mismatch")
        seat, partner = r["seat"], r["context"]
        if source == "new" and partner == "heuristic-3":
            continue
        cases.append(Case(f"{table:02d}-s{seat}", table, family, seat, partner, opening, table % 4,
                          1+table*4+seat, r["matches"]["graft"], r["matches"]["v3"]))
    return cases


def ablation_cases(panel):
    profile,source,kind,_ = PANELS[panel]
    cases = [c for table,family,opening in oracle_openings(source)
             for c in historical_case(kind, profile, source, table, family, opening)]
    expected = dict(single=36 if source=="dev" else 24, mirror=18)[kind]
    if len(cases)!=expected or len({c.key for c in cases})!=expected:
        raise ValueError("incomplete locked ablation panel")
    for case in cases:
        roster=case.full["roster"]
        expected = (previous.roster_for("graft",case.focal,case.context) if kind=="single"
                    else ["graft" if s%2==case.focal else "v3" for s in range(4)])
        if roster!=expected:
            raise ValueError("archived arm does not match the declared seating")
    return cases


def register():
    # The existing trusted arena command dispatcher resolves these local scripts.
    arena.SCRIPTS.update({f"without-{name}": p for name,p in VARIANTS.items()})
    arena.SCRIPTS["calibrated"] = CANDIDATE


def ablation_game(folder, profile, case):
    register()
    reference = case.full["roster"]
    games = {}
    for label in FEATURES:
        roster = [f"without-{label}" if p=="graft" else p for p in reference]
        games[label] = arena.match(ENGINE, folder, case.opening, profile, case.first, case.episode, roster)
    return dict(table=case.table, group=case.family, focal=case.focal, context=case.context, games=games)


def ablation_stage(panel):
    verify_archived_players()
    profile,_,_,steps = PANELS[panel]
    folder=WORK/"ablation"/panel
    folder.mkdir(parents=True, exist_ok=True)
    cases=ablation_cases(panel)
    size=len(cases)//steps
    remaining = next((i for i,c in enumerate(cases) if not (folder/f"{c.key}.json").exists()), None)
    if remaining is None or remaining % size:
        raise ValueError("preregistered phase incomplete or already measured")
    for c in cases[remaining:remaining+size]:
        dest=folder/f"{c.key}.json"
        if dest.exists():
            raise ValueError("would overwrite completed ablation")
        write_receipt(dest,ablation_game(folder,profile,c))
    return len(cases[remaining:remaining+size])*len(FEATURES)


def family_identity(path):
    """Canonical matchup up to board rotation and the standard left/right reflection."""
    values=tuple(map(int,path.read_text(encoding="utf-8").split()))
    if len(values)!=100:
        raise ValueError("unexpected opening shape")
    blocks=tuple(values[r:r+25] for r in range(0,100,25))
    occupied=tuple(n for n in range(30) if n not in (6,8,12,16,18))
    reflected=tuple(occupied.index((p//5)*5+4-p%5) for p in occupied)
    opposite=tuple(tuple(row[j] for j in reflected) for row in (blocks[0],blocks[3],blocks[2],blocks[1]))
    return min(x[i:]+x[:i] for x in (blocks,opposite) for i in range(4))


def lock_fresh_openings():
    folder=WORK/"fresh"
    folder.mkdir(parents=True,exist_ok=True)
    used={family_identity(path) for source in ("dev","new") for _,_,path in oracle_openings(source)}
    rows=[]
    for table in range(24):
        seed=914501+table
        path=folder/f"{table:02d}.txt"
        expected=subprocess.check_output([ENGINE,"generate",str(seed)],cwd=folder,timeout=5)
        if path.exists() and path.read_bytes()!=expected:
            raise ValueError("locked layout changed")
        if not path.exists():
            path.write_bytes(expected)
        key=family_identity(path)
        if key in used:
            raise ValueError("new cohort overlaps another measured family")
        used.add(key)
        first=table%4
        # 16 Cartesian assignments and two balanced extra permutations.
        extras=((0,1,3,2),(1,3,0,2))
        focal=(first+table//4)%4 if table<16 else extras[(table-16)//4][first]
        rows.append(dict(table=table,group=table,seed=seed,first=first,
                         focal={p:(focal+i)%4 for i,p in enumerate(PARTNERS)},sha256=fingerprint(path)))
    for partner in PARTNERS:
        absolute=Counter(r["focal"][partner] for r in rows)
        relative=Counter((r["focal"][partner]-r["first"])%4 for r in rows)
        if absolute!=relative or set(absolute.values())!={6} or len(absolute)!=4:
            raise ValueError("fresh panel did not balance physical seats and relative order")
    lock=FRESH_LOCK
    if lock.exists() and read(lock)!=rows:
        raise ValueError("would mutate fresh layout lock")
    if not lock.exists():
        write_receipt(lock,rows)
    return rows
