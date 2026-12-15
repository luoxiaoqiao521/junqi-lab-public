"""Re-score the two frozen judge panels. These are legacy single-depth measurements only."""
import hashlib
from pathlib import Path
import random
import statistics
from records import ROOT, C, rows, digest

JUDGE = ROOT / "build/judge"


def fingerprint(paths):
    h = hashlib.sha256()
    for path in sorted(paths):
        h.update(path.relative_to(ROOT).as_posix().encode())
        h.update(bytes.fromhex(digest(path)))
    return h.hexdigest()


def judged(folder, completed=False):
    data, files = {}, []
    for f in sorted(folder.glob("*.out")):
        if completed and not f.with_suffix(".done").exists():
            continue
        files.append(f)
        for r in rows(f):
            key = (Path(r["src"]).name, r["ply"])
            if key in data:
                raise ValueError("duplicate reference root")
            data[key] = r
    return data, files


def recall():
    data, files = judged(JUDGE / "show100", True)
    names = {name for name, _ in data}
    panel = ROOT / "build/show100"
    tactics, moments = panel / "tactics.jsonl", panel / "moments.jsonl"
    groups = {"P20": [], "P21": [], "P19": []}
    for item in rows(tactics):
        name = Path(item["log"]).name
        if name not in names:
            continue
        key = (name, item["ply"])
        if item["rank"] == 3 and item["capture"] and item["target"] >= 4:
            groups["P20"].append(key)
        if item["free_rank"] >= 7 and not item["capture"]:
            groups["P21"].append(key)
    for item in rows(moments):
        name = Path(item["log"]).name
        if name in names:
            groups["P19"].extend((name, chance["ply"]) for chance in item["chances"])
    table = {}
    for name, keys in groups.items():
        losses = [data.get(k, {}).get("loss", -1) for k in keys]
        table[name] = [sum(x >= 1 for x in losses), len(keys), sum(x < 0 for x in losses)]
    return dict(games=len(names), decisions=len(data), table=table, files=len(files),
                inputs=fingerprint([*files, tactics, moments]))


def legacy_games():
    for g in rows(JUDGE / "v5tr/games.jsonl"):
        name = f"d{g['deal']}_t{g['a_team']}.moves"
        text = (JUDGE / "v5tr/tr" / name).read_text().splitlines()
        header = text[0].split()
        if (list(map(int, header[1:6])) != g["layouts"] + [g["first"]] or len(text) != g["plies"] + 1
                or header[6:] != [g["A"], g["B"], str(g["a_team"])]):
            raise ValueError("invalid archive header")
        moves = [list(map(int, line.split(","))) for line in text[1:]]
        yield name, dict(g, moves=moves)


def interval(values):
    rng = random.Random(C["bootstrap_seed"])
    n = C["bootstrap_repeats"]
    boot = sorted(statistics.fmean(rng.choice(values) for _ in values) for _ in range(n))
    return [round(v, 6) for v in (statistics.fmean(values), boot[n//40], boot[-1-n//40])]


def precision():
    data, files = judged(JUDGE / "v5j")
    games = dict(legacy_games())
    records, seen = [], set()
    for f in sorted((JUDGE / "v5j").glob("roots.part.*.res")):
        files.append(f)
        for r in rows(f):
            key = (Path(r["trace"]).name, r["ply"])
            g, j = games[key[0]], data[key]
            if (key in seen or r["alt"] != j["best"] or g["moves"][key[1]] != j["played"]
                    or r["mover_team"] != g["a_team"]):
                raise ValueError("inconsistent precision panel")
            seen.add(key)
            records.append((j["loss"], r["alt_score"] - g["a_score"]))
    table = []
    for low, high in ((2, 1e9), (1, 2), (.3, 1), (0, .3)):
        v = [d for loss, d in records if low <= loss < high]
        table.append(dict(lower=low, n=len(v), ci=interval(v),
                          transitions=[sum(d > 0 for d in v), v.count(0), sum(d < 0 for d in v)]))
    return dict(n=len(records), games=len(games), table=table,
                inputs=fingerprint([*files, JUDGE / "v5tr/games.jsonl", *(JUDGE / "v5tr/tr").glob("*.moves")]))


if __name__ == "__main__":
    print(recall(), precision())
