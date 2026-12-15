"""Build one local report per game, never export the full-visibility traces."""
from collections import defaultdict, Counter
import statistics
from records import OUT, C, append, rows
from library import analyze, game_id


def package(game, findings):
    annotated = []
    groups = defaultdict(list)
    tags = Counter()
    by_ply = {r["ply"]: r for r in findings}
    for row in game["turns"]:
        after = dict(row["hindsight"])
        tags[after["tag"]] += 1
        if "slice" in after:
            start, end = after["slice"]
            after["moves_before_loss"] = [r["decision"]["move"] for r in game["turns"][start:end]]
        judge = by_ply.get(row["ply"])
        if judge and judge["strict"]:
            groups[judge["lost_rank"]].append(judge["loss"])
        annotated.append(dict(ply=row["ply"], decision={**row["decision"], "judge": judge}, hindsight=after))
    ranking = [dict(lost_rank=k, frequency=len(values), mean_loss=statistics.fmean(values),
                    total_loss=sum(values)) for k, values in groups.items()]
    return dict(game, turns=annotated, tags=tags, judged=len(by_ply),
                ranking=sorted(ranking, key=lambda r: -r["total_loss"]))


def diagnose(game):
    g = dict(game, moves=[t["decision"]["move"] for t in game["turns"]])
    return package(g, analyze(g, both=True))


def example():
    path = OUT / "diagnostic.jsonl"
    if path.exists():
        raise FileExistsError("sample already emitted")
    games = list(rows(OUT / "active-reproduction.jsonl"))
    judged = {game_id(g): sum(r["strict"] for r in g["findings"]) for g in rows(OUT / "judgments.jsonl")}
    candidates = [g for g in games if g["B"] == "v4" and any(
        t["hindsight"]["tag"] in ("flag_taken", "bomb_flag") for t in g["turns"])]
    example_game = max(candidates, key=lambda g: judged[game_id(g)])
    diagnostic = diagnose(example_game)
    append(path, [diagnostic])
    print("example", example_game["deal"], example_game["a_team"], diagnostic["judged"], "decisions",
          sum(r["frequency"] for r in diagnostic["ranking"]), "strict")


if __name__ == "__main__":
    example()
