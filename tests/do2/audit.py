"""Replay aggregate counters from a matching local journal where available."""
import json
from run import PLAN, WORK, LIBRARY, digest, require, stamp
from measure import probe, pilot
from probe import counters


def local(stage, batch):
    for path in WORK.glob(f"{stage}-*.jsonl"):
        if digest(path) == batch["ledger"]:
            header,*rows = map(json.loads,path.read_bytes().splitlines())
            require(all(batch[k] == v for k,v in header.items()), "ledger header")
            require([r["seq"] for r in rows] == list(range(len(rows))), "ledger order")
            return rows
    require(not list(WORK.glob(f"{stage}-*.jsonl")), "local ledger digest mismatch")
    return None


def check_trigger(batch):
    require(batch["source"] == stamp("trigger") and batch["library"] == digest(LIBRARY)
            and batch["visibility"] == "OwnAndPublic", "trigger fingerprint")
    games = batch["practice"]
    require(games["games"] == PLAN["trigger_games"] and games["proof_calls"] >= games["proof_moves"] > 0,
            "practice coverage")
    require(0 < batch["archive"]["games"] <= batch["archive"]["groups"], "archive coverage")
    for source in (games,batch["archive"]):
        require(0 < source["recapture"] <= source["either"] <= source["partners"] <= source["plies"]
                and max(source["attack"],source["defend"]) <= source["either"] <= source["attack"]+source["defend"]
                and 0 <= source["one"] <= source["partners"], "response counts")
    rows = local("trigger",batch)
    if rows:
        require([r["seed"] for r in rows] == list(range(PLAN["trigger_seed"],PLAN["trigger_seed"]+300)),
                "practice deal sequence")
        require(all(sum(r[k] for r in rows)==games[k] for k in games if k not in ("truncated","avg_ms")),
                "practice replay")
        require(sum(r["result"]==4 for r in rows)==games["truncated"] and
                sum(r["gate"]["ms"] for r in rows)/games["plies"]==games["avg_ms"], "practice work")
    return bool(rows)


def check_work(stage,batch,meta):
    trial=stage=="pilot"
    stats=batch["pilot" if trial else "probe"]
    require(batch["metadata"]==dict(meta,uniform=int(stage=="prototype")), "runtime fingerprint")
    require(0 < stats["d1"]["avg_ms"] <= stats["d1"]["max_ms"] <= PLAN["max_ms"]
            and 0 < stats["max_nodes"] <= PLAN["nodes"] and 0 < stats["extensions"] <= stats["nodes"]
            and 0 < stats["partner_active"] <= stats["d1"]["n"] and stats["partner_children"] > 0,
            "work and partner coverage")
    if not trial:
        require(stats["depth2"]==stats["d1"]["n"]==200 and stats["vs_zero_changed"]>0, "probe")
    rows=local(stage,batch)
    if rows:
        first=PLAN["pilot_seed" if trial else "probe_seed"]
        require([r["seed"] for r in rows]==[first+i//(2 if trial else 1) for i in range(len(rows))],
                "probe or pair seed")
        replay=(pilot if trial else probe)(rows,PLAN)
        replay.update(counters(rows))
        require(replay==stats, "statistics replay")
    return bool(rows)
