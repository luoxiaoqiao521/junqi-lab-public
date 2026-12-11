"""Build and validate the local MR case cards and focused replay pages."""

from collections import Counter, defaultdict
from html import escape
from pathlib import Path
from time import monotonic
import json
import random
import shutil
import subprocess

from cases import CONFIG, EXE, LINEUPS, OUT, ROOT, WORK, arms, digest, key, paired, qualifies_right
from cases import read, rows, save, scan_gain, selection, validate_row, validate_source


LIBRARY = OUT / "library"
RANKS = ("军旗","地雷","炸弹","工兵","排长","连长","营长","团长","旅长","师长","军长","司令")
SEATS = ("南","东","北","西")
CAUSES = {
    "rank_blind_exchange_value": "换子价值未区分军衔",
    "no_recapture_check": "未检查回吃",
    "positional_weight_dominating": "位置项压过交战项",
    "missed_tactic": "漏掉可证战术",
    "other": "其他或证据不足",
}


def outcome_counts(outcomes):
    counts = Counter(code for code,_ in outcomes)
    return {label:counts[code] for code,label in enumerate(("loss","draw","win","truncated"))}


def evidence(lineup):
    return [dict(arm=arm["arm"], outcomes=arm["outcomes"], counts=outcome_counts(arm["outcomes"]),
                 difference=paired(lineup[0]["outcomes"],arm["outcomes"]),
                 simultaneous=paired(lineup[0]["outcomes"],arm["outcomes"],family=True))
            for arm in lineup[1:]]


def confirmed_lineup(original, comparisons):
    passing = [i for i, arms in enumerate(comparisons) if arms and arms[0]["simultaneous"]
               and arms[0]["simultaneous"]["interval_pp"][0]>0]
    return max(passing,key=lambda i:(scan_gain(original["lineups"][i]),-i)) if passing else None


def cause(played, better):
    old, new = played["score"],better["score"]
    if better["forced"] and not played["forced"]:
        return "missed_tactic","更佳着进入原生证明器证胜的子局面，原着未取得同一视界的证胜结果"
    if played["recapture"] and not better["recapture"]:
        return "no_recapture_check","紧接的敌席可以吃掉原着落点的子，更佳着避开该回吃"
    if (played["collision"]==better["collision"]==1 and played["target"]>=3
            and better["target"]>played["target"] and old["objective"]==new["objective"]):
        return "rank_blind_exchange_value","两着均吃子存活且目标分相同，更佳着吃到更高军衔"
    if (played["collision"]==3 and played["target"]==2 and played["rank"]>=8
            and better["collision"] in (0,1) and not better["recapture"]):
        return "rank_blind_exchange_value","原着以旅长以上与炸弹同消，目标分只按同消结果计"
    if old["position"]>new["position"] and old["objective"]+old["exposure"]<new["objective"]+new["exposure"]:
        if old["total"]>=new["total"]:
            return "positional_weight_dominating","位置加分抵消了更佳着的交战分优势"
    return "other","分项与紧接应手不足以归因"


def card(row, original, kind):
    comparisons = list(map(evidence,row["lineups"]))
    selected = confirmed_lineup(original,comparisons) if kind=="confirm" else None
    if selected is None and kind=="confirm":
        return None
    primary = comparisons[selected][0] if selected is not None else None
    played = row["actions"][0]
    better = row["actions"][primary["arm"]] if primary else played
    label, reason = cause(played,better) if primary else ("right","所有所测候选在两阵容的配对均差均未超过 1pp")
    return dict(schema="mr-case-v1",seed=row["seed"],ply=row["ply"],seat=row["seat"],layout=row["layout"],
                piece=RANKS[played["rank"]],played_move=played["move"],better_move=better["move"],
                played=played,better=better,category=row["category"],label=label,label_evidence=reason,
                candidate_actions=row["actions"],
                confirmed_lineup=LINEUPS[selected] if primary else None,primary=primary,
                playouts={name:dict(played=lineup[0]["outcomes"],played_counts=outcome_counts(lineup[0]["outcomes"]),
                                   alternatives=result)
                          for name,lineup,result in zip(LINEUPS,row["lineups"],comparisons,strict=True)})


def layout_split(confirmed, seed):
    groups = defaultdict(list)
    for row in confirmed:
        groups[row["layout"]].append(row)
    order = list(groups)
    random.Random(seed).shuffle(order)
    order.sort(key=lambda layout:-len(groups[layout]))
    counts = dict(fix=0,holdout=0)
    for layout in order:
        bucket = min(counts,key=counts.get)
        for row in groups[layout]:
            row["split"] = bucket
        counts[bucket]+=len(groups[layout])
    return counts


def move_text(info):
    (x,y),(a,b) = info["coords"]
    return f"{RANKS[info['rank']]} ({x},{y})→({a},{b})"


def position_id(row):
    return f"{row['seed']}-{row['ply']}"


def location(row, suffix):
    return LIBRARY / row["split"] / (position_id(row)+suffix)


def verify_native(path):
    result = subprocess.run([EXE,"verify",path],capture_output=True,check=False,timeout=30)
    if result.returncode or b"REPLAY PASS" not in result.stdout:
        raise ValueError(result.stderr.decode(errors="replace").strip() or "native replay verification failed")


def publish_replay(seed):
    path = LIBRARY / "replays" / f"{seed}.jsonl"
    path.parent.mkdir(exist_ok=True)
    shutil.copyfile(OUT / "replays" / path.name,path)
    verify_native(path)
    (path.with_suffix(".js")).write_text("window.JUNQI_LOG="+json.dumps(path.read_text(encoding="utf-8"))+";\n",
                                       encoding="utf-8")
    return digest(path)


def case_page(template, row):
    key_text = position_id(row)
    seed,ply = row["seed"],row["ply"]
    description = f"{SEATS[row['seat']]}方 · {move_text(row['played'])}"
    if row["primary"]:
        estimate = row["primary"]["difference"]
        lo,hi = estimate["interval_pp"]
        description+=(f" · 备选 {move_text(row['better'])} · {row['confirmed_lineup']} · "
                      f"{estimate['mean_pp']:.2f} [{lo:.2f}, {hi:.2f}]pp · {CAUSES[row['label']]}")
    actions = [("原着",row["played"])]
    if row["primary"]:
        actions.append(("备选",row["better"]))
    scores = []
    for label,action in actions:
        value = action["score"]
        scores.append(f"{label}目标 {value['objective']}，位置 {value['position']}，暴露 {value['exposure']}")
    caption = (f'<p><a href="../index.html">案例目录</a> · <a href="{key_text}.json">案例卡</a> · '
               f'<a href="../replays/{seed}.jsonl">完整棋谱</a></p><p>{escape(description)}</p>'
               f'<p>{escape(" · ".join(scores))}</p>')
    return (template.replace('href="style.css"','href="../assets/style.css"')
            .replace('</header>',caption+'</header>')
            .replace('src="demo.js"',f'src="../replays/{seed}.js"')
            .replace('src="review.js"','src="../assets/review.js"')
            .replace('src="app.js"','src="../assets/app.js"')
            .replace('</html>',f"<script>if(frames.length>{ply}) {{ $('view').value='4'; move({ply}); }}</script></html>"))


def case_table(cases, link):
    lines=[]
    for row in cases:
        main = row["primary"]["difference"]
        lo,hi = main["interval_pp"]
        fields = [link(row),move_text(row["played"]),move_text(row["better"]),row["confirmed_lineup"],
                  f"{main['mean_pp']:.2f} [{lo:.2f}, {hi:.2f}]",CAUSES[row["label"]]]
        lines.append("<tr>"+"".join(f"<td>{field}</td>" for field in fields)+"</tr>")
    columns = "<th>案例</th><th>原着</th><th>备选</th><th>续局阵容</th><th>扣分及 95% 区间（pp）</th><th>初拟归因</th>"
    return "<table><thead><tr>"+columns+"</tr></thead><tbody>"+"".join(lines)+"</tbody></table>"


def index(confirmed, right):
    def link(row):
        item = position_id(row)
        return f'<a href="{row["split"]}/{item}.html">{item}</a>'

    fix = [row for row in confirmed if row["split"]=="fix"]
    holdout = [row for row in confirmed if row["split"]=="holdout"]
    control = "".join(f'<li>{link(row)} {escape(move_text(row["played"]))}</li>' for row in right)
    return ("<!doctype html><meta charset=utf-8><title>MR 全明复盘案例库</title>"
            "<h1>MR 全明复盘案例库</h1><p>棋谱从目标着前一帧打开。"
            "坐标为棋盘左上原点的列、行，从 0 计。归因是待验证的假设。</p>"
            f"<h2>修复组 · {len(fix)}</h2>"+case_table(fix,link)+
            "<details><summary>总扣分前 20 个案例（含留出组）</summary>"+
            case_table(confirmed[:20],link)+"</details>"+
            f"<details><summary>按初始布局封存 · {len(holdout)}</summary>"+case_table(holdout,link)+
            f"</details><details><summary>原着对照 · {len(right)}</summary><ol>"+control+"</ol></details>")


def assemble(config):
    validate_source(config)
    roots = rows(WORK / "scan/roots.jsonl")
    confirm_candidates, right_candidates = selection(roots,config)
    measured = rows(OUT / "trials.jsonl")
    actual = {key(row):row for row in measured}
    if len(measured)!=len(actual):
        raise ValueError("duplicate case measurements")
    legal = {key(row) for row in (*confirm_candidates,*right_candidates)}
    if set(actual)-legal:
        raise ValueError("case measurements outside planned panels")
    confirmed,right = [],[]
    for stage,panel in (("confirm",confirm_candidates),("right",right_candidates)):
        for original in panel:
            row = actual.get(key(original))
            if row is None:
                continue
            expected = [arms(line) if stage=="confirm" else list(range(len(original["moves"])))
                        for line in original["lineups"]]
            validate_row(row,original,{"arms":expected})
            if row["layout"]!=original["layout"] or row["stage"]!=stage:
                raise ValueError("case source identity mismatch")
            if stage=="confirm":
                accepted = card(row,original,stage)
                if accepted:
                    confirmed.append(accepted)
            elif qualifies_right(row) and len(right)<config["right_roots"]:
                right.append(dict(card(row,original,stage),split="right"))
    counts = layout_split(confirmed,config["split_seed"])
    confirmed.sort(key=lambda row:(-row["primary"]["difference"]["mean_pp"],*key(row)))
    return confirmed,right,counts,sum(key(row) in actual for row in confirm_candidates)


def publish():
    start = monotonic()
    config = read(CONFIG)
    confirmed,right,counts,measured = assemble(config)
    LIBRARY.mkdir(exist_ok=True)
    assets = LIBRARY / "assets"
    assets.mkdir(exist_ok=True)
    for name in ("app.js","review.js","style.css"):
        shutil.copyfile(ROOT / "web" / name,assets / name)
    template = (ROOT / "web/index.html").read_text(encoding="utf-8")
    fingerprints = {seed:publish_replay(seed) for seed in sorted({row["seed"] for row in (*confirmed,*right)})}
    for row in (*confirmed,*right):
        row["replay_sha256"] = fingerprints[row["seed"]]
        row["replay"] = f"../replays/{row['seed']}.jsonl"
        row["viewer_ply"] = row["ply"]
        save(location(row,".json"),row)
        location(row,".html").write_text(case_page(template,row),encoding="utf-8")
    (LIBRARY / "index.html").write_text(index(confirmed,right),encoding="utf-8")
    stats = dict(measured=measured,confirmed=len(confirmed),splits=counts,right=len(right),
                 labels=dict(Counter(row["label"] for row in confirmed)),layouts=len(fingerprints),
                 top20=[row for row in confirmed if row["split"]=="fix"][:20])
    save(LIBRARY / "summary.json",stats)
    subprocess.run(["node",str(Path(__file__).with_name("case_viewer.cjs")),str(LIBRARY)],check=True,timeout=100)
    save(OUT / "publish.json",dict(seconds=monotonic()-start))
    passed = measured==config["confirmation_roots"] and len(right)==config["right_roots"] and min(counts.values())>0
    print(json.dumps(dict(passed=passed,**{k:v for k,v in stats.items() if k!="top20"})))
    return passed


if __name__=="__main__":
    raise SystemExit(0 if publish() else 1)
