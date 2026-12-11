"""Read the raw SA records, check collection gates and render the format R receipt."""

from collections import Counter
from html import escape
from pathlib import Path
import json
import subprocess

from evidence import discover, pilot, read_panel, summarize
from run import BASE, FROZEN, ROOT, WORK, digest, fingerprints, rows, settings
from score_audit import LINEUPS, SEATS, TERMS, contrasts, legs, np, scores

RECEIPT = ROOT / "docs/REPORTS/sa-score-audit.md"
LINEUP_NAMES = {"v3": "v3-native", "heuristic": "heuristic-3-all"}
SEAT_NAMES = ("本席", "敌方下家", "对家", "敌方上家", "4 手内无接触")


def lock_evidence():
    common = Path(subprocess.check_output(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                                         cwd=ROOT, text=True).strip())
    locks = [row for row in rows(common/"cpu_lock_holds.jsonl") if Path(row["cwd"]) == ROOT]
    commands = ("tools/fast_check.py build", "tests/sa/run.py build", "tests/sa/run.py pilot ",
                "tests/sa/run.py parity")
    pilot_lock = [next(r for r in reversed(locks) if cmd in r["command"]) for cmd in commands]
    formal = [r for r in locks if "tools/run_job.py" in r["command"] and "build" in r["command"] and
              any(f"{phase}-{i}.json" in r["command"] for phase in ("discovery", "confirmation") for i in range(2))]
    freeze = [r for r in locks if "tests/sa/evidence.py freeze" in r["command"]]
    return dict(step1_seconds=sum(r["seconds"] for r in pilot_lock),
                formal_seconds=sum(r["seconds"] for r in formal+freeze),
                formal_blocks=[r["seconds"] for r in formal], freeze_runs=len(freeze))


def parity_results(cfg):
    games = rows(WORK/"parity.jsonl")
    modes = {}
    for mode in ("full", "dark"):
        panel = [g for g in games if g["mode"] == mode]
        assert [g["seed"] for g in panel] == list(range(cfg[f"{mode}_seed"], cfg[f"{mode}_seed"]+cfg["parity_games"]))
        for g in panel:
            assert g["reference"] and g["reference"] == g["candidate"] and not g["mismatches"]
            pins = g["fingerprints"]
            assert pins["engine"] == digest(WORK/"measured-engine.exe")
            if mode == "full":
                assert len(g["logs"]) == 2 and len(set(g["logs"])) == 1 and pins["baseline"] == digest(BASE)
            else:
                assert pins["python"] == FROZEN and pins["protocol"] == digest(WORK/"measured-protocol.exe")
        modes[mode] = dict(games=len(panel), moves=sum(len(g["reference"]) for g in panel))
    return modes


def check_panel(games, cfg, stage, count, repeats):
    assert [g["seed"] for g in games] == list(range(cfg[f"{stage}_seed"], cfg[f"{stage}_seed"]+count))
    pins = fingerprints(cfg)
    for game in games:
        assert game["schema"] == "SA0001" and game["stage"] == stage and game["fingerprints"] == pins
        assert game["repeats"] == repeats and game["audited"] == len(game["roots"]) <= 2
        assert len({r["ply"] for r in game["roots"]}) == game["audited"]
        assert len(game["excluded"]) == 4 and all(n >= 0 for n in game["excluded"])
        for root in game["roots"]:
            candidates = root["candidates"]
            assert root["legal"] >= 2 and root["actor"] in range(4)
            assert len(candidates) == min(7,root["legal"]) and candidates[0]["in_shortlist"]
            assert len({tuple(c["move"]) for c in candidates}) == len(candidates)
            assert len({c["static_rank"] for c in candidates}) == len(candidates)
            assert [c["static_rank"] for c in candidates[1:5]] == [i for i in range(min(5,root["legal"]))
                                                                   if i != candidates[0]["static_rank"]][:4]
            for candidate in candidates:
                assert 0 <= candidate["static_rank"] < root["legal"] and len(candidate["terms"]) == len(TERMS)
                assert abs(sum(candidate["terms"][:-1])-candidate["static"]) < 1e-9
                assert all(np.isfinite(v) for v in candidate["terms"]) and len(candidate["heuristic"]) == repeats
                for lineup in LINEUPS:
                    for result, ply, contact in legs(candidate,lineup):
                        assert result in (1,2,3,4) and ply > root["ply"] and contact in range(5)
    families = {g["family"] for g in games}
    assert len(families) == len(games)
    return families


def coverage(games):
    counts = {name: Counter() for name in LINEUPS}
    presence = {"quiet": Counter(), "contact": Counter()}
    for game in games:
        for root in game["roots"]:
            for candidate in root["candidates"]:
                kind = "contact" if candidate["contact"] else "quiet"
                presence[kind]["candidates"] += 1
                for name, score in zip(TERMS,candidate["terms"]):
                    presence[kind][name] += abs(score) > 1e-10
                for lineup in LINEUPS:
                    counts[lineup].update("win" if result == 1+root["actor"]%2 else "draw" if result == 3 else
                                          "truncated" if result == 4 else "loss"
                                          for result, _, _ in legs(candidate,lineup))
    x, _, _, families = contrasts(games,"v3")
    support = {term: len(set(families[abs(x[:,i]) > 1e-10])) for i,term in enumerate(TERMS)}
    return dict(roots=sum(g["audited"] for g in games), layouts=len(games), term_layouts=support,
                active_layouts=sum(g["audited"] > 0 for g in games),
                excluded=[sum(g["excluded"][i] for g in games) for i in range(4)],
                results={name: {k: counts[name][k] for k in ("win","draw","loss","truncated")} for name in LINEUPS},
                terms={kind: dict(items) for kind, items in presence.items()})


def pilot_noise(games, k):
    samples = {name: [] for name in ("chosen", "static", "random")}
    for game in games:
        for root in game["roots"]:
            for i, candidate in enumerate(root["candidates"]):
                name = "chosen" if i == 0 else "static" if i < 5 else "random"
                samples[name].append(float(scores(candidate["heuristic"],root["actor"]).var(ddof=1)))
    return {name: float(np.sqrt(np.mean(v)/k)) for name,v in samples.items()}


def checks():
    results = {}
    for name in ("fast","full"):
        path = WORK/f"check-{name}.log"
        log = path.read_text(encoding="utf-8-sig")
        exit_code = int((WORK/f"check-{name}.exit").read_text(encoding="utf-8-sig"))
        assert exit_code == 0 and "CHECK PASS elapsed_seconds=" in log
        results[name] = dict(exit=exit_code, sha256=digest(path))
    golden = next(line.split("=",1)[1].strip() for line in log.splitlines() if "golden_seed42_sha256=" in line)
    c1 = next(line.split("sha256=",1)[1].split()[0] for line in log.splitlines() if "PASS C1 decision audits byte-identical" in line)
    assert golden == (ROOT/"tests/golden_seed42.sha256").read_text().strip()
    return results | dict(golden=golden,c1=c1)


def derive():
    cfg = settings()
    small = rows(WORK/"pilot.jsonl")
    plan = pilot(small,cfg)
    discovery, confirmation = (read_panel(name) for name in ("discovery","confirmation"))
    assert json.loads((WORK/"plan.json").read_bytes()) == json.loads(json.dumps(plan))
    pilot_ids = check_panel(small,cfg,"pilot",cfg["pilot_layouts"],cfg["pilot_repeats"])
    discovery_ids = check_panel(discovery,cfg,"discovery",plan["per_stage"],plan["k"])
    confirmation_ids = check_panel(confirmation,cfg,"confirmation",plan["per_stage"],plan["k"])
    assert len(pilot_ids | discovery_ids | confirmation_ids) == sum(map(len,(pilot_ids, discovery_ids, confirmation_ids)))
    frozen_path = WORK/"nominations.json"
    frozen = discover(discovery,cfg)
    assert json.loads(frozen_path.read_bytes()) == frozen
    for block in range(2):
        path = WORK/f"confirmation-{block}.json"
        assert json.loads(path.read_bytes())["pins"]["build/sa/nominations.json"] == digest(frozen_path)
        assert (WORK/f"discovery-{block}/manifest.jsonl").stat().st_mtime_ns <= frozen_path.stat().st_mtime_ns <= path.stat().st_mtime_ns
    locks = lock_evidence()
    assert locks["step1_seconds"] <= cfg["pilot_seconds"] and locks["formal_seconds"] <= cfg["formal_seconds"]
    assert len(locks["formal_blocks"]) == 4 and locks["freeze_runs"] == 1
    assert max(locks["formal_blocks"]) <= cfg["block_seconds"]
    panel_counts = {name: coverage(games) for name,games in zip(("pilot","discovery","confirmation"),
                                                               (small,discovery,confirmation))}
    assert panel_counts["pilot"]["roots"] == 50
    result = summarize(plan, confirmation, discovery, frozen, cfg)
    result.update(coverage=panel_counts, pilot_noise=pilot_noise(small,plan["k"]), locks=locks,
                  parity=parity_results(cfg), checks=checks(), numpy_version=np.__version__,
                  gates=dict(parity=True, raw_contract=True, layout_split=True, discovery_frozen=True,
                             budgets=True, ticketed_fast=True, ticketed_full=True, golden_and_c1=True))
    return result


def table(headers, body):
    return "<table><thead>" + markup(headers,"th") + "</thead><tbody>" + "".join(markup(row,"td") for row in body) + "</tbody></table>"


def markup(columns, tag):
    return "<tr>" + "".join(f"<{tag}>{escape(str(cell))}</{tag}>" for cell in columns) + "</tr>"


def number(value):
    return "不可估" if value is None else f"{value:.3g}"


def interval(value):
    return "不可估" if value is None else f"[{number(value[0])}, {number(value[1])}]"


def nominate_table(result):
    body = []
    discovery, confirmation = result["discovery"], result["confirmation"]
    shares = result["coverage"]["confirmation"]["terms"]
    for lineup in LINEUPS:
        dv, cv = (stage[lineup]["all"]["terms"] for stage in (discovery,confirmation))
        for term in dict.fromkeys((*dv, *cv, *TERMS)):
            if term in TERMS and any(term in name.split("+") for name in dv if "+" in name):
                continue
            pre, post = dv.get(term, {}), cv.get(term, {})
            weight = pre.get("weight", .58 if term == "reply" else 1. if term in TERMS else None)
            present = [f"{100*items[term]/items['candidates']:.1f}%" if term in items else "—" for items in shares.values()]
            status = "确认" if term in result["confirmed"][lineup] else "未确认" if term in result["frozen"]["nominations"][lineup] else "—"
            rho = post.get("rho")
            envelope = result["confirmation_unknown_bounds"][lineup]
            capped_ci = interval(envelope["intervals"].get(term)) if envelope else "无截断"
            body.append((LINEUP_NAMES[lineup],term,number(weight),number(rho*weight if rho is not None and weight else None),
                         number(pre.get("rho")),interval(pre.get("interval")),number(pre.get("q")),number(rho),
                         interval(post.get("interval")),capped_ci,*present,status))
    return table(("阵容","分项","现权重","确认相对权重 ρw","发现 ρ","发现 95% CI","发现 q",
                  "确认 ρ","确认 95% CI","确认截断界","静着非零","接触非零","提名"),body)


def subgroup_table(result):
    groups = ("shortlist","quiet","contact",*SEATS)
    body = []
    for stage in ("discovery","confirmation"):
        for lineup in LINEUPS:
            view = result[stage][lineup]
            for term in view["all"]["terms"]:
                values = [view[g]["terms"].get(term,{}) for g in groups]
                body.append((stage,LINEUP_NAMES[lineup],term,*[number(v.get("rho")) for v in values]))
    return table(("分集","阵容","分项","短名单 ρ","静着 ρ","接触 ρ",*SEAT_NAMES),body)


def ledger_table(result):
    body = []
    for lineup, terms in result["confirmed"].items():
        for name, limits in terms.items():
            relation = "上调" if limits[0] > 1 else "下调"
            body.append((f"SA {lineup} {name}",f"全明 v3 {name} 权重",f"SA {LINEUP_NAMES[lineup]} 续局",
                         f"每次损失未测，确认 ρ {interval(limits)}",f"仅检验 {name} 单项{relation}",
                         "未测", "待独立整局配对"))
    return table(("编号","局面与问题","来源","损失（每次出现）","改动","改后（每次出现）","状态"),body) if body else "台账候选 无。"


def render(result):
    p, counts, locks = (result[key] for key in ("pilot","coverage","locks"))
    par, check = result["parity"], result["checks"]
    confirmed = sum(map(len,result["confirmed"].values()))
    rates = p["collinearity"]["correlation"]
    r = max(abs(x) for i, row in enumerate(rates) for j,x in enumerate(row) if i != j)
    errors = [sum(stage["excluded"][i] for stage in counts.values()) for i in range(4)]
    truncated = [stage["results"][name]["truncated"] for stage in counts.values() for name in LINEUPS]
    intervals = {stage: "/".join(interval(result[stage][name]["all"]["lambda_ci"]) for name in LINEUPS)
                 for stage in ("discovery","confirmation")}
    bound = f"发现 λ 区间 {intervals['discovery']}，确认 {intervals['confirmation']}（v3／heuristic）"
    usable = result["discovery"]["v3"]["all"]["valid_bootstrap"]
    support = counts["discovery"]["term_layouts"]["terminal"]
    lines = [
        f"结论 通过采集、复算和工程门，分支 `codex/sa-score-audit`。{f'确认 {confirmed} 个阵容×分项提名。' if confirmed else '提名结果不确定，无确认项。'}",
        "做了什么 增加可选私有会话评分导出和配对续局审计。回归用候选减实选的差值，分别重估两阵容的 β、λ，按布局族重抽，发现集每阵容 BH 校正。删除 0 项。",
        f"门槛 1 逐着一致通过，冻结 Python v3 四暗 {par['dark']['games']} 局 {par['dark']['moves']} 手，全明前后 {par['full']['games']} 局 {par['full']['moves']} 手、逐字节相同。2 原始记录复算、分集和封存通过。3 带票 Fast／全量各退出 0，黄金日志和 C1 的 240 局逐字节通过。",
        "产物 `build/sa/` 下有原始 JSONL、分块封存、`plan.json`、`nominations.json` 和 `tables.json`。完整日志 `build/sa/check-fast.log`、`build/sa/check-full.log`，重算 `python tests/verify/sa-score-audit.py`。",
        f"未确认 {bound}。发现集的 terminal 差值仅见于 {support} 个布局，两阵容各 {usable}/1999 次布局重抽满秩且尺度可算，低于分析预设的 95% 有效门，发现区间与 BH 提名不可用。峰值内存与 QQ 兼容未测。分层为描述性，首次接触按候选臂实际发生的席位分桶。",
        f"关键数 小试 25 布局每族 2 根，持锁 {locks['step1_seconds']:.2f} 秒。正式发现／确认各 {p['per_stage']} 族，有根布局 {counts['discovery']['active_layouts']}／{counts['confirmation']['active_layouts']}，根数 {counts['discovery']['roots']}／{counts['confirmation']['roots']}，合计持锁 {locks['formal_seconds']:.2f} 秒。探到的单着／同步回退／预算或无对手／可证胜排除 {errors}。黄金 SHA-256 `{check['golden']}`，C1 `{check['c1']}`。",
        f"待决问题 {'确认项各自待另票整局配对。' if confirmed else '目前没有可单独开票的确认项。'}",
        f"试跑 随机阵容小试 K=4，预计正式 K={p['k']} 时续局值 RMS 噪声 {p['candidate_noise_pp']:.2f}pp，配对差 {p['paired_noise_pp']:.2f}pp，实选／静评／随机分别 {'／'.join(f'{v:.2f}' for v in result['pilot_noise'].values())}pp。随机阵容布局间方差 {p['between_layout_pp2']:.2f}pp²，配对差的布局内 Monte Carlo 方差 {p['monte_carlo_pp2']:.2f}pp²。原生阵容 K=1，重复抽样噪声 0，布局间 {p['v3_between_layout_pp2']:.2f}pp²。",
        f"定样 小试最大 |r| {r:.3f}，最大 VIF {max(p['collinearity']['vif']):.3f}。按布局方差估 K，按每布局保守估时 {p['projected_layout_seconds']:.2f} 秒、正式总锁时留 20% 余量定布局数。25% 偏离的功效依分项而异，估算和短名单区间见 `tables.json`。重算使用 NumPy `{result['numpy_version']}`。",
        f"截断 小试、发现、确认的 v3／heuristic 截断数依次为 {truncated}。估计表保留截断，点估计取队分中点 50pp，逐次重抽传播 [0,100]pp 界。确认须连同截断界位于同侧。",
        nominate_table(result), subgroup_table(result), ledger_table(result),
    ]
    if not confirmed:
        lines.append("复盘 疏漏：定样估了总布局数和较常见项的精度，未给稀疏终局项单列所需布局数；不足：发现集重抽秩不足，确认集的 v3 共同尺度区间跨零；改进：下次在小试按分项预登记有效布局支持和 λ 的精度门，再确定分层抽样或稀疏项的适用域。")
    return "\n".join(lines)+"\n"


if __name__ == "__main__":
    result = derive()
    (WORK/"tables.json").write_text(json.dumps(result,indent=2,allow_nan=False)+"\n",encoding="utf8")
    RECEIPT.write_text(render(result),encoding="utf8")
