"""Paired statistics and a reproducible forecast. Engines return team points and terminal state."""
from collections import Counter
import math
import statistics
from records import C, OUT, invoke, references, rows, matches, verify_game, append, metadata
from legacy import recall, precision


def bins(games):
    paired = sorted(games, key=lambda g: (g["deal"], g["a_team"]))
    if not paired or len(paired) % 2:
        raise ValueError("need matched games")
    output = []
    for a, b in zip(paired[::2], paired[1::2]):
        if (a["a_team"], b["a_team"]) != (0, 1) or any(
                a[k] != b[k] for k in ("layouts", "first", "deal", "A", "B")):
            raise ValueError("broken pair")
        if any(g["a_score"] not in (0, .5, 1) for g in (a, b)):
            raise ValueError("invalid score")
        if a["deal"] != paired[0]["deal"] + len(output):
            raise ValueError("non-contiguous or duplicate deals")
        output.append(int(2*(a["a_score"] + b["a_score"])))
    return output


def sequential(stage, paired):
    return invoke(stage, stdin=" ".join(map(str, paired)))[0]


def elo(scores):
    mean = statistics.fmean(scores) / 4
    return 400*math.log10(mean / (1-mean)) if 0 < mean < 1 else None


def verify_matches(tag):
    games = list(rows(OUT / f"active-{tag}.jsonl"))
    if [(g["deal"], g["a_team"], g["B"]) for g in games] != matches(tag):
        raise ValueError("incomplete panel")
    for g in games:
        verify_game(g)
        if len(g["turns"]) != g["plies"] or any(t["ply"] != i for i, t in enumerate(g["turns"])):
            raise ValueError("bad event sequence")
        if any(g[k] != metadata()[k] for k in ("rules_hash", "observation_hash", "config_hash", "layout_hash", "program")):
            raise ValueError("panel fingerprint mismatch")
    return games


def aa_result():
    games = verify_matches("aa")
    pairs = bins(games)
    identical = all(a["turns"] == b["turns"] and a["result"] == b["result"]
                    for a, b in zip(games[::2], games[1::2]))
    return dict(games=len(games), identical=identical, delta=statistics.mean(pairs)/4-.5,
                S=sequential("S", pairs), C=sequential("C", pairs))


def simulate():
    records = iter(invoke("simulate"))
    reps = C["simulation"]["repeats"]
    for stage in ("S", "C"):
        spec = C[stage]
        for elo_value in C["simulation"]["elos"]:
            v = next(records)
            if v["elo"] != elo_value or v["H0"] + v["H1"] + v["open"] != reps:
                raise ValueError("simulation order or count")
            error = limit = None
            if elo_value <= spec["elo0"]:
                error, limit = v["H1"]/reps, spec["alpha_percent"] * .015
            elif elo_value >= spec["elo1"]:
                error, limit = v["H0"]/reps, spec["beta_percent"] * .015
            yield dict(v, stage=stage, repeats=reps, error=error, limit=limit,
                       pass_error=error is None or error <= limit, vs_fixed=v["mean"]-C["simulation"]["fixed_pairs"])
    if next(records, None) is not None:
        raise ValueError("unexpected simulation rows")


def evidence():
    games = verify_matches("reproduction")
    v4 = [g for g in games if g["B"] == "v4"]
    anchor = {}
    for b in ("v4", "v3"):
        full = bins(references(b).values())
        anchor[b] = dict(pairs=len(full), elo=elo(full), bins=[full.count(i) for i in range(5)])
    pairs = bins(references("v4").values())
    S = sequential("S", pairs)
    if S != sequential("S", bins(v4)):
        raise ValueError("S failed to replicate")
    aa = aa_result()
    sim = list(simulate())
    return dict(aa=aa, anchors=anchor, simulations=sim, games=len(games),
                S=S, C_replay=sequential("C", pairs), recall=recall(), precision=precision(),
                game_plies=sum(g["plies"] for g in games),
                outcomes={b: dict(Counter(g["result"] for g in games if g["B"] == b)) for b in ("v3", "v4")})


if __name__ == "__main__":
    summary = evidence()
    append(OUT / "measurement.jsonl", [dict(summary, seed=C["simulation"]["seed"], event=0)])
    print({k: v for k, v in summary.items() if k not in ("recall", "precision", "simulations")})
