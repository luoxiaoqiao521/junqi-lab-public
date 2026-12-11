"""Produce the local BL calibration and review library under cpu_lock."""

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from itertools import batched, islice
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tests"), str(ROOT / "tools"), str(ROOT / "tests/d1")]

from j1_bench import intervals, WORK as J1
from run_job import seals
from arena import T1
from pe.run import inputs, verify_inputs, wire, RULES

WORK = ROOT / "build/bl"
EVIDENCE_DIR = WORK / "hb"
NATIVE = ROOT / "build/bl_library.exe"
OBS = (ROOT / "config/observation.json", ROOT / "config/observation-reveal.json")
CATEGORIES = tuple(f"C{i}" for i in range(1,9))
EVIDENCE = ("immediate-team-win", "public-enter-loss", "public-stronger-reply", "public-contact-support",
            "public-team-inventory", "r2-public-swing", "public-hq-route")
VERSION = 3
FIRST_FULL_SEED, FULL_GAMES, FULL_BLOCK = 1830000, 200, 4


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def read_sealed(folder, metadata, choice=False):
    manifest = J1 / folder / "manifest.jsonl"
    artifacts, _ = seals(manifest, 33)
    if set(artifacts) != set(range(33)):
        raise ValueError("incomplete J1 block seal")
    output = defaultdict(dict)
    for index, expected in artifacts.items():
        path = manifest.parent / f"block-{index:06d}.bin"
        if digest(path) != expected:
            raise ValueError("J1 block seal differs")
        for line in path.read_bytes().splitlines():
            if line.startswith(b"D "):
                continue
            game, ply, result, actual, *payload = map(int, line.split())
            if not 20 <= ply < metadata[str(game)][3] or metadata[str(game)][2] != result or ply in output[game]:
                raise ValueError("J1 sealed root metadata differs")
            output[game][ply] = (actual, payload[0]) if choice else sealed_label(actual,payload)
    return output


def sealed_label(actual, labels):
    proof, depth, nodes, exhausted, count, *rows = labels
    if (proof not in (-1,1) or not 0<depth<=6 or not 0<nodes<=500000 or
            exhausted not in (0,1) or len(rows)!=4*count):
        raise ValueError("invalid sealed J1 root")
    marks = {}
    for action, mark, visited, capped in batched(rows,4):
        if action in marks or mark not in (-1,0,1,2) or not 0<visited<=200000 or capped not in (0,1):
            raise ValueError("invalid sealed J1 child")
        marks[action] = mark
    return actual, marks[actual], next((action for action,mark in marks.items() if action!=actual and mark>0),-1)


def cases():
    verify_inputs()
    metadata = json.loads((J1 / "panel.json").read_bytes())["games"]
    labels = read_sealed("label", metadata)
    choices = read_sealed("policy-2", metadata, choice=True)
    replay = list(inputs())
    if len(replay)!=1545:
        raise ValueError("PE replay count differs")
    order = [*range(632,1545), *range(632)]
    for game, index in enumerate(order):
        tag, family, focal, result, plies, body = replay[index]
        group = {"D":"dark","R":"reveal","G":"human"}[tag]
        if metadata[str(game)] != [group, family, result, plies]:
            raise ValueError("PE replay order differs from J1")
        if tag!="G":
            for ply, (action, _, _) in labels[game].items():
                position = 3 + ply*8
                if action != body[position+2]*129 + body[position+3]:
                    raise ValueError("J1 panel action differs")
        selected = sorted(labels[game].items())
        witnesses = (value for ply,values in selected for value in (ply,*values))
        yield (group, family, focal, game, plies, choices[game] if tag=="G" else None,
               wire((tag, game, result, plies, len(selected), *witnesses, *body)))


def d1_cases():
    seal = json.loads((WORK / "d1-rebuilt.json").read_bytes())
    for offset in range(0,200,20):
        name = f"t1-prior-{offset:03d}.jsonl"
        path = WORK / "d1-first" / name
        if digest(path)!=seal["blocks"][name]:
            raise ValueError("D1 regenerated trajectory seal differs")
        for row in map(json.loads,path.read_bytes().splitlines()):
            if row["policies"] != [T1]*4:
                raise ValueError("D1 locked arm policy differs")
            seed, plies = int(row["seed"]), row["plies"]
            stream = (field for sequence, action in enumerate(row["actions"],1) for field in (sequence,*action[:6]))
            yield ("d1", seed, None, seed, plies, row["rules_hash"],
                   wire(("A", seed, row["result"], plies, -1, seed, 0, row["first"], *stream)))


def native(block, w1b_only=False):
    command = [NATIVE, *RULES, *(["--w1b-only"] if w1b_only else [])]
    process = subprocess.run(command, input=b"".join(case[-1] for case in block),
                             capture_output=True,timeout=1100)
    if process.returncode:
        raise ValueError(process.stderr.decode("ascii",errors="replace").strip())
    return list(map(json.loads,process.stdout.splitlines()))


def c8_choices(game, choices):
    return [{"game":game, "ply":ply+1, "category":8}
            for ply, (actual, selected) in sorted(choices.items()) if actual!=selected]


class Aggregate:
    def __init__(self, library):
        self.library = library
        self.families = defaultdict(lambda: defaultdict(lambda: [[0,0,0] for _ in CATEGORIES]))
        self.dark_c1 = defaultdict(lambda: defaultdict(lambda: [0,0,0]))
        self.transitions = {name: defaultdict(Counter) for name in ("c2", "w1b")}
        self.games = Counter()

    def count(self, source, family, category, evaluated, hits, unknown):
        tally = self.families[source][family][category]
        tally[0] += evaluated
        tally[1] += hits
        tally[2] += unknown

    def save(self, source, row, game, rules_hash):
        if source == "human":
            if set(row) != {"game","ply","category"}:
                raise ValueError("private replay card contains unapproved fields")
        else:
            obs = OBS[source.startswith("reveal")]
            row.update(format=VERSION, rules_hash=rules_hash, observation_sha256=digest(obs),
                       program_sha256=self.program, seed=game["family"], layout_family=game["family"],
                       evidence=EVIDENCE[row["category"]-1])
            if source == "full":
                row["layout_family"] = FIRST_FULL_SEED + (row["seed"] - FIRST_FULL_SEED)//FULL_BLOCK*FULL_BLOCK
                row["visibility"] = "all"
        self.library.write(json.dumps(dict(row, source=source),sort_keys=True)+"\n")

    def ingest(self, block, outputs):
        offset = 0
        for case in block:
            group, family, focal, game_id, plies, extra, _ = case
            rows = []
            while offset<len(outputs) and "summary" not in outputs[offset]:
                rows.append(outputs[offset])
                offset+=1
            stats = outputs[offset]
            offset+=1
            if (stats["summary"],stats["plies"]) != (game_id,plies):
                raise ValueError("native replay coverage differs")
            if group == "d1" and int(stats["rules_hash"]) != extra:
                raise ValueError("D1 native rule configuration differs")
            bucket = lambda seat: group if focal is None else group+("/t1" if seat==focal else "/v3")
            for seat, categories in enumerate(stats["counts"]):
                source = bucket(seat)
                for name, table in self.transitions.items():
                    cells = stats[f"{name}_hindsight_to_public"][seat]
                    if len(cells) != 9 or any(type(n) is not int or n < 0 for n in cells):
                        raise ValueError("BL invalid transition counts")
                    table[source].update(dict(enumerate(cells)))
                    if group == "human":
                        visibility = "reveal" if stats["flag_reveal"] else "dark"
                        table[f"human/{visibility}"].update(dict(enumerate(cells)))
                self.families[source][family]
                _, clear, hits, unknown = stats["dark_c1"][seat]
                dark_counts = self.dark_c1[source][family]
                dark_counts[0] += clear+hits
                dark_counts[1] += hits
                dark_counts[2] += unknown
                for category, (_, clear, hits, unknown) in enumerate(categories):
                    self.count(source, family, category, clear+hits, hits, unknown)
            for name in self.transitions:
                if sum(map(sum, stats[f"{name}_hindsight_to_public"])) != plies:
                    raise ValueError("BL transition coverage differs")
            if group == "human":
                more = c8_choices(game_id,extra)
                self.count(group, family, 7, len(extra), len(more), plies-len(extra))
                rows.extend(more)
            for row in rows:
                if row["game"]!=game_id or not 0<row["ply"]<=plies:
                    raise ValueError("invalid replay locator")
                self.save(bucket(row.get("seat",0)),row,{"family":family},stats["rules_hash"])
            self.games[group]+=1
        if offset!=len(outputs):
            raise ValueError("surplus BL replay rows")

    def stats(self):
        return {source: {category: intervals({family: block[index] for family,block in families.items()})
                         for index,category in enumerate(CATEGORIES)}
                for source,families in self.families.items()}

    def dark_summary(self):
        return {source:intervals(families) for source,families in self.dark_c1.items()}


def run_group(aggregate, cases, workers=8):
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for batch in batched(batched(cases, 2), workers):
            for block, output in zip(batch,pool.map(native,batch),strict=True):
                aggregate.ingest(block,output)
            if sum(aggregate.games.values())%64==0:
                print("BL validated games",sum(aggregate.games.values()),flush=True)


REFEREE_PROVABLE = {"C1"}  # decisions 2026-12-09: referee-provable categories are regression gates, never human-calibrated


def calibration(data, category):
    """Classification per the corrected rule (decisions 2026-12-09, BL-1 merge)."""
    if category=="C8":
        return "信息项"
    if category in REFEREE_PROVABLE:
        return "回归门（裁判可证，T1 须为 0）"
    if category=="C2":
        return "见按亮旗档拆分的公开判定转移表"
    human = data["human"][category]
    # Human rates are four-dark: compare only with four-dark T1 sources (never the all-visible
    # "full" arm or the flag-reveal panel), using the largest of them.
    source, t1 = max(((s, data.get(s, {}).get(category, {})) for s in ("d1", "dark/t1")),
                     key=lambda item: item[1].get("n", 0))
    if not t1.get("hits") and not human.get("hits"):
        return f"判定待改：从不触发（对照 {source}）"
    if human.get("ci95") is None or t1.get("ci95") is None:
        return f"判定待改：样本不足（对照 {source}）"
    (h_low, h_high), (t_low, t_high) = human["ci95"], t1["ci95"]
    if h_high < t_low:
        return f"真实差距：T1 更常犯（对照 {source}）"
    if h_low > t_high:
        return f"判定不成立：高手更常（对照 {source}）"
    return f"判定待改：样本不足或无差异（对照 {source}）"


def report(data):
    columns = ("human","dark/t1","dark/v3","reveal/t1","reveal/v3","d1","full")
    lines = ["# BL 触发率", "", "括号内为触发率，方括号为 2,000 次布局族 bootstrap 的 95% 区间。",
             "C2 按亮旗档位的校准见公开判定转移表。",
             "", "| 类别 | " + " | ".join(columns) + " | 校准 |", "|" + "---|"*(len(columns)+2)]
    for category in CATEGORIES:
        rows = [data.get(source,{}).get(category,{}) for source in columns]
        cells = []
        for row in rows:
            if row.get("ci95") is None:
                cells.append("无已判定机会")
                continue
            low, high = row["ci95"]
            cells.append(f'{row["hits"]}/{row["n"]} ({row["rate"]:.2%}) [{low:.2%}, {high:.2%}]')
        lines.append("| " + " | ".join((category,*cells,calibration(data,category))) + " |")
    return "\n".join(lines)+"\n"


def human_stage():
    EVIDENCE_DIR.mkdir(parents=True,exist_ok=True)
    output = EVIDENCE_DIR / "human-cards.jsonl"
    summary = EVIDENCE_DIR / "human-calibration.json"
    if summary.exists():
        sealed = json.loads(summary.read_bytes())
        if digest(output)!=sealed["cards_sha256"] or digest(NATIVE)!=sealed["program_sha256"]:
            raise ValueError("BL sealed human output differs")
        return sealed
    with TemporaryDirectory(dir=EVIDENCE_DIR) as temporary:
        staged = Path(temporary) / "cards.jsonl"
        with staged.open("x",encoding="ascii",newline="\n") as library:
            aggregate = Aggregate(library)
            aggregate.program = digest(NATIVE)
            run_group(aggregate,islice(cases(),913))
        if aggregate.games!=dict(human=913):
            raise ValueError("BL human replay coverage differs")
        rates = aggregate.stats()["human"]
        sealed = dict(rates=rates,C1_dark=aggregate.dark_summary()["human"],
                      hindsight_to_public=aggregate.transitions,
                      cards_sha256=digest(staged),program_sha256=aggregate.program)
        staged.rename(output)
        with summary.open("x",encoding="ascii") as stream:
            json.dump(sealed,stream,sort_keys=True)
    print("BL human calibration",json.dumps(rates,sort_keys=True),flush=True)
    return sealed


def study():
    human = human_stage()
    if not (WORK / "d1-rebuilt.json").is_file():
        raise FileNotFoundError("D1 regeneration proof is missing")
    output = EVIDENCE_DIR / "cards.jsonl"
    temporary = output.with_suffix(".partial")
    if output.exists():
        raise FileExistsError("frozen BL library already exists")
    with temporary.open("x",encoding="ascii",newline="\n") as library:
        aggregate = Aggregate(library)
        aggregate.program = digest(NATIVE)
        with (EVIDENCE_DIR / "human-cards.jsonl").open("r",encoding="ascii") as archive:
            for line in archive:
                library.write(line)
        run_group(aggregate,islice(cases(),913,None))
        run_group(aggregate,d1_cases())
        offsets=range(0,FULL_GAMES,FULL_BLOCK)
        with ThreadPoolExecutor(max_workers=6) as pool:
            for offset, rows in zip(offsets,pool.map(full_block,offsets),strict=True):
                aggregate_full(aggregate,offset,rows)
                if aggregate.games["full"]%40==0:
                    print("BL full-visibility games",aggregate.games["full"],flush=True)
    if aggregate.games!=dict(dark=316,reveal=316,d1=200,full=200):
        raise ValueError("BL source coverage differs")
    result = dict(human=human["rates"],**aggregate.stats())
    with (EVIDENCE_DIR / "aggregate.json").open("x",encoding="ascii") as stream:
        json.dump(dict(format=VERSION, games=dict(human=913,**aggregate.games), rates=result,
                       C1_dark=dict(human=human["C1_dark"],**aggregate.dark_summary()),
                       hindsight_to_public={name: {**human["hindsight_to_public"][name], **table}
                                            for name, table in aggregate.transitions.items()},
                       calibration={category:calibration(result,category) for category in CATEGORIES},
                       cards_sha256=digest(temporary)),
                  stream,sort_keys=True)
    temporary.rename(output)
    table=report(result)
    with (EVIDENCE_DIR / "rates.md").open("x",encoding="utf-8") as stream:
        stream.write(table)
    print(table,end="")


def full_block(offset):
    first = FIRST_FULL_SEED+offset
    command = [NATIVE,"selfplay-arena",str(first),str(FULL_BLOCK),RULES[1],OBS[0],*[T1]*4,
               "--visibility","all","--prior","none"]
    return subprocess.check_output(command,stderr=subprocess.DEVNULL,timeout=1100)


def aggregate_full(aggregate,offset,rows):
    first = FIRST_FULL_SEED+offset
    pending = []
    seen = []
    for row in map(json.loads,rows.splitlines()):
        if "summary" not in row:
            pending.append(row)
            continue
        seed = row["summary"]
        seen.append(seed)
        for seat in row["counts"]:
            _, clear, hits, unknown = seat[0]
            aggregate.count("full",first,0,clear+hits,hits,unknown)
        for card in pending:
            if card["game"]!=seed or card["category"]!=1:
                raise ValueError("invalid full replay card")
            aggregate.save("full",card,{"family":seed},row["rules_hash"])
        pending.clear()
    if seen!=list(range(first,first+FULL_BLOCK)) or pending:
        raise ValueError("full block coverage mismatch")
    aggregate.games["full"] += FULL_BLOCK


def verify():
    result = json.loads((EVIDENCE_DIR / "aggregate.json").read_bytes())
    library = EVIDENCE_DIR / "cards.jsonl"
    if (result["games"]!=dict(human=913,dark=316,reveal=316,d1=200,full=200) or
            result["cards_sha256"]!=digest(library)):
        raise ValueError("BL coverage or library seal differs")
    hits = Counter()
    dark_hits = Counter()
    with library.open("rb") as stream:
        for line in stream:
            row=json.loads(line)
            source=row["source"]
            category=row["category"]
            if source=="human" and set(row)!={"source","game","ply","category"}:
                raise ValueError("BL human card privacy bound violated")
            if source=="full" and category!=1:
                raise ValueError("BL supplementary full Arena includes unrelated category")
            hits[source,f"C{category}"]+=1
            if category==1 and row.get("proof_scope")=="dark":
                dark_hits[source]+=1
    for source, categories in result["rates"].items():
        for category, rate in categories.items():
            if rate["hits"]!=hits[source,category] or not 0<=rate["hits"]<=rate["n"]:
                raise ValueError("BL category rate does not match frozen cards")
    if result["calibration"]!={category:calibration(result["rates"],category) for category in CATEGORIES}:
        raise ValueError("BL calibration decisions differ from frozen counts")
    for source, dark in result["C1_dark"].items():
        combined=result["rates"][source]["C1"]
        if not 0<=dark["hits"]<=combined["hits"] or not 0<=dark["n"]<=combined["n"]:
            raise ValueError("BL four-dark C1 counts exceed total")
        if source!="human" and dark["hits"]!=dark_hits[source]:
            raise ValueError("BL four-dark C1 counts differ from cards")
    print(json.dumps(dict(gates=dict(coverage=True, privacy=True, card_counts=True, calibration=True),
                          games=result["games"],
                          cards_sha256=result["cards_sha256"]),sort_keys=True))


def counterfactual_w1b():
    sources = defaultdict(Counter)
    games = Counter()
    with ThreadPoolExecutor(max_workers=8) as pool:
        for batch in batched(batched(cases(), 2), 8):
            runs = pool.map(lambda block: native(block, w1b_only=True), batch)
            for block, rows in zip(batch, runs, strict=True):
                for (group, _, focal, game, plies, _, _), row in zip(block, rows, strict=True):
                    matrix = row["w1b_hindsight_to_public"]
                    if (row["summary"], row["plies"]) != (game, plies) or sum(map(sum,matrix)) != plies:
                        raise ValueError("BL W1b replay coverage differs")
                    for seat, cells in enumerate(matrix):
                        source = group if focal is None else group+("/t1" if seat==focal else "/v3")
                        sources[source].update(dict(enumerate(cells)))
                    games[group] += 1
    if games != dict(human=913, dark=316, reveal=316):
        raise ValueError("BL W1b source coverage differs")
    result = dict(games=games, w1b_hindsight_to_public=sources, program_sha256=digest(NATIVE))
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        if sys.argv[1:]==["human"]:
            human_stage()
        elif sys.argv[1:]==["verify"]:
            verify()
        elif sys.argv[1:]==["w1b"]:
            counterfactual_w1b()
        else:
            study()
    except Exception as error:
        safe = str(error).strip()
        raise SystemExit(safe if safe.startswith("BL rejected at ") else
                         f"BL failed ({type(error).__name__})") from None
