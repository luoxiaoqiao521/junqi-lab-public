"""Emit only HB aggregate counts from the frozen local BL panel."""

from argparse import ArgumentParser
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from itertools import batched, chain
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tests"), str(ROOT / "tools")]

from bl import run as bl
import chain_h_factors as h1
import chain_h_t1_regenerate as t1
from pe import run as pe
import t1_live_panel as panel

EXPECTED = dict(human=913, dark=316, reveal=316, d1=200)
NAMES = ("c2", "w1b")


def local_assets(source):
    """Read sealed inputs from their existing worktree, without copying replay files."""
    bl.J1 = source / "build/j1-judgment-bench"
    bl.WORK = source / "build/bl"
    h1.HUMAN = source / h1.HUMAN.relative_to(ROOT)
    h1.HUMAN_STATS = source / h1.HUMAN_STATS.relative_to(ROOT)
    t1.WORK = source / t1.WORK.relative_to(ROOT)
    panel.PLAYER = source / panel.PLAYER.relative_to(ROOT)
    panel.PRIOR = source / panel.PRIOR.relative_to(ROOT)
    t1.PLAYER = panel.PLAYER
    t1.PRIOR = panel.PRIOR
    pe.PRIOR = panel.PRIOR


def native(binaries, cases):
    result = subprocess.run([binaries, *bl.RULES, "--hb-summary"],
                            input=b"".join(case[-1] for case in cases),
                            capture_output=True, timeout=1100)
    if result.returncode:
        raise ValueError("HB native replay rejected")
    return cases, tuple(map(json.loads, result.stdout.splitlines()))


def rates(cells):
    count = sum(cells)
    known = sum(cells[i] for i in (0, 1, 3, 4, 6, 7))
    hits = cells[0] + cells[3] + cells[6]
    unknown = count - known
    return dict(roots=count, known=known, hits=hits, unknown=unknown,
                conservative=(hits + unknown) / count if count else None)


def recount(source, exe):
    local_assets(source)
    games = Counter()
    totals = {name: defaultdict(Counter) for name in NAMES}
    cases = chain(bl.cases(), bl.d1_cases())
    with ThreadPoolExecutor(max_workers=6) as pool:
        for wave in batched(batched(cases, 2), 6):
            for batch, summaries in pool.map(lambda entries: native(exe, entries), wave):
                for case, row in zip(batch, summaries, strict=True):
                    group, _, focal, game, plies, extra, _ = case
                    if (row["summary"], row["plies"]) != (game, plies):
                        raise ValueError("HB replay order differs")
                    if group == "d1" and int(row["rules_hash"]) != extra:
                        raise ValueError("HB D1 rules hash differs")
                    games[group] += 1
                    for name, table in totals.items():
                        arms = row[f"{name}_hindsight_to_public"]
                        if len(arms) != 4 or sum(map(sum, arms)) != plies:
                            raise ValueError("HB transition totals differ from replay plies")
                        for seat, cells in enumerate(arms):
                            if len(cells) != 9 or any(type(n) is not int or n < 0 for n in cells):
                                raise ValueError("HB invalid matrix")
                            key = group if focal is None else f'{group}/{"t1" if seat==focal else "v3"}'
                            table[key].update(dict(enumerate(cells)))
                            if group == "human":
                                visibility = "reveal" if row["flag_reveal"] else "dark"
                                table[f"human/{visibility}"].update(dict(enumerate(cells)))
    if games != EXPECTED:
        raise ValueError("HB replay source coverage differs")
    matrices = {name: {source: [counts[i] for i in range(9)] for source, counts in table.items()}
                for name, table in totals.items()}
    summary = {name: {source: rates(cells) for source, cells in table.items()}
               for name, table in matrices.items()}
    return dict(format=1, order=["trigger", "clear", "unknown"], games=dict(games), matrices=matrices,
                stats=summary, executable_sha256=bl.digest(exe),
                rules_sha256=[bl.digest(path) for path in bl.RULES],
                observation_sha256=[bl.digest(path) for path in bl.OBS])


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("exe", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        payload = recount(args.source.resolve(), args.exe.resolve())
        with args.output.open("x", encoding="ascii", newline="\n") as out:
            json.dump(payload, out, sort_keys=True, indent=2)
            out.write("\n")
    except Exception as error:
        raise SystemExit(f"HB recount failed ({type(error).__name__})") from None


if __name__ == "__main__":
    main()
