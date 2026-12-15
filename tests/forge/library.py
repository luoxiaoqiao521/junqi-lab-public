"""Strict problem extraction and matched continuations. No rule or evaluation code in Python."""
from collections import Counter
import random
import statistics
import time
from collections import defaultdict
from legacy import JUDGE, judged, legacy_games, interval
from records import OUT, C, rows, append, invoke, parallel, metadata

PANEL = OUT / "problems.jsonl"


def game_id(g):
    return g["deal"], g["a_team"], g["B"]


def moves_text(moves):
    return " ".join(f"{a} {b}" for a, b in moves)


def games():
    for _, g in legacy_games():
        yield g
    for filename in ("active-reproduction.jsonl", "supplement.jsonl"):
        for g in rows(OUT / filename):
            yield {**g, "moves": [r["decision"]["move"] for r in g["turns"]]}


def point(g, f):
    return dict(f, deal=g["deal"], seed=g["deal"], layouts=g["layouts"], first=g["first"],
                a_team=g["a_team"], B=g["B"], prefix=g["moves"][:f["ply"]], played_score=g["a_score"],
                played_plies=g["plies"], result=g["result"])


def preliminary():
    archive = dict(legacy_games())
    data, _ = judged(JUDGE / "v5j")
    ranked = sorted(data.items(), key=lambda x: (-x[1]["loss"], x[0]))
    return [point(archive[name], r) for (name, _), r in ranked[:C["proof_sample"]]]


def bench(panel, player, proof, budget, dest):
    if dest.exists():
        raise FileExistsError("Select a fresh measurement name")
    start = time.monotonic()
    text = "".join(f"{r['deal']} {r['ply']} {moves_text(r['prefix'])}\n" for r in panel)
    measured = invoke("bench", player, budget, int(proof), stdin=text)
    elapsed = time.monotonic() - start
    for r, m in zip(panel, measured, strict=True):
        if (r["deal"], r["ply"]) != (m["deal"], m["ply"]):
            raise ValueError("probe order")
    seconds = sum(m["seconds"] for m in measured)
    row = dict(player=player, nodes=budget, count=len(panel), wall_seconds=elapsed, seconds=seconds,
               nps=sum(m["nodes"] for m in measured)/seconds, seed=C["simulation"]["seed"], event=0,
               hits=sum(r["best"] == m["move"] for r, m in zip(panel, measured)),
               same_played=sum(r["played"] == m["move"] for r, m in zip(panel, measured)))
    if proof:
        times = sorted(m["proof_seconds"] for m in measured)
        row.update(proof_mean=statistics.fmean(times), proof_p99=times[int(.99*len(times))-1],
                   proof_seconds=sum(times), proof_nodes=sum(m["proof_nodes"] for m in measured))
    print(row, flush=True)
    append(dest, [dict(row, results=measured)])
    return row


def probe():
    panel = preliminary()
    for player in ("v5rt", "v4"):
        dest = OUT / f"probe-{player}.jsonl"
        if not dest.exists():
            bench(panel, player, player == "v5rt", C["nodes"], dest)


def analyze(g, both=False):
    output = invoke("judge", g["deal"], -1 if both else g["a_team"],
                    stdin=f"{g['plies']} {moves_text(g['moves'])}")
    end = output.pop()
    if any(end[k] != g[k] for k in ("result", "plies", "layouts", "first")):
        raise ValueError("archive replay mismatch")
    if any(f["played"] != g["moves"][f["ply"]] for f in output):
        raise ValueError("judge root mismatch")
    return output


def mine():
    path = OUT / "judgments.jsonl"
    prior = list(rows(path))
    if any(r["program"] != metadata()["program"] or r["config_hash"] != metadata()["config_hash"] for r in prior):
        raise ValueError("stale judgments")
    done = {game_id(r) for r in prior}
    todo = [g for g in games() if game_id(g) not in done]

    def save(g, findings):
        result = {k: g[k] for k in ("deal", "layouts", "first", "a_team", "B")}
        append(path, [dict(result, seed=g["deal"], event=len(done), findings=findings)])
        done.add(game_id(g))

    parallel(todo, analyze, save)
    print("strict roots", sum(f["strict"] for g in rows(path) for f in g["findings"]))


def supplement():
    # Additional development only, after the reserved A/A deals. Never extend the final 1..100 holdout.
    path = OUT / "supplement.jsonl"
    done = list(rows(path))
    n = C["replay_deals"]
    first = C["first_aa"] + C["aa_deals"] + (len(done)//(2*n))*n
    pairs = [(d, t) for d in range(first, first+n) for t in (0, 1)]
    seen = {(g["deal"], g["a_team"]) for g in done}

    def generate(item):
        return invoke("play", *item, "v5rt", "v4", C["nodes"], C["nodes"])[0]

    def save(item, game):
        append(path, [dict(game, event=len(seen), seed=item[0])])
        seen.add(item)

    parallel([p for p in pairs if p not in seen], generate, save)


def library():
    sources = {game_id(g): g for g in games()}
    seen = set()
    points = []
    for row in rows(OUT / "judgments.jsonl"):
        game = sources[game_id(row)]
        for f in row["findings"]:
            if f["strict"] and f["position"] not in seen:
                seen.add(f["position"])
                points.append(point(game, f))
    if len(points) < C["library_min"]:
        raise ValueError(f"only {len(points)} strict positions")
    return points


def paired(item):
    prefix = moves_text(item["prefix"])
    args = ("rollout", item["deal"], item["a_team"], item["B"], item["ply"])
    arms = [invoke(*args, stdin=prefix + " " + moves_text([item[k]]))[0] for k in ("played", "best")]
    if (arms[0]["score"], arms[0]["plies"], arms[0]["result"]) != (
            item["played_score"], item["played_plies"], item["result"]):
        raise ValueError("recorded arm mismatch")
    return dict(deal=item["deal"], seed=item["deal"], a_team=item["a_team"], layouts=item["layouts"],
                position=item["position"], ply=item["ply"], arms=arms, delta=arms[1]["score"]-arms[0]["score"])


def stratified_sample(panel):
    groups = defaultdict(list)
    legacy = {game_id(g) for _, g in legacy_games()}
    for r in panel:
        key = "archive" if game_id(r) in legacy else "development" if r["deal"]>=C["first_aa"] else r["B"]
        groups[key].append(r)
    rng = random.Random(C["simulation"]["seed"])
    return [r for k in sorted(groups) for r in rng.sample(groups[k], min(len(groups[k]), C["rollout_sample"]))]


def confirm():
    panel = library()
    sample = stratified_sample(panel)
    path = OUT / "continuations.jsonl"
    done = {r["position"] for r in rows(path)}

    def save(item, result):
        append(path, [dict(result, event=len(done))])
        done.add(item["position"])

    parallel([r for r in sample if r["position"] not in done], paired, save)
    if done != {r["position"] for r in sample}:
        raise ValueError("wrong continuation sample")
    deltas = [r["delta"] for r in rows(path)]
    print("paired score", interval(deltas), sorted(Counter(deltas).items()))
    if sum(deltas) <= 0:
        raise ValueError("no positive sample confirmation")
    if not PANEL.exists():
        append(PANEL, (dict(r, event=i, sampled=r["position"] in done) for i, r in enumerate(panel)))
    elif [r["position"] for r in rows(PANEL)] != [r["position"] for r in panel]:
        raise ValueError("library fingerprint changed")
    if not (OUT / "baseline.jsonl").exists():
        bench(panel, "v5rt", False, C["nodes"], OUT / "baseline.jsonl")


def proof():
    panel = list(rows(PANEL))[:C["proof_sample"]]
    if len(panel) != C["proof_sample"]:
        raise ValueError("incomplete proof panel")
    bench(panel, "v5rt", True, C["nodes"], OUT / "proof-library.jsonl")


if __name__ == "__main__":
    import sys
    metadata()
    {"probe": probe, "mine": mine, "confirm": confirm, "proof": proof, "supplement": supplement}[sys.argv[1]]()
