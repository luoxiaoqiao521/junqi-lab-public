"""Render aggregate evidence; never expose a held-out deal, move, layout or trajectory."""
from collections import Counter, defaultdict
from math import sqrt
from statistics import median
from study import load, cases, split, S, ARMS, soundness, OUT, HERE, digest, EXPECTED

NAMES = {"rail":"封铁路","recapture":"回吃","bomb":"调炸弹","engineer":"调工兵",
         "capture":"其他吃换","guard":"向旗调防","other":"其他着"}
BOARD = {"guard_lost":"近卫被换","rail_open":"铁路新通","partner_away":"搭档远离",
         "moved_away":"本席远离","attacker_advanced":"攻方迫近","other_tempo":"其他节奏","bomb_elsewhere":"炸弹他用"}


def wilson(p,n,z=1.96):
    mid = p+z*z/2/n
    half = z*sqrt((p*(1-p)+z*z/4/n)/n)
    return max(0,(mid-half)/(1+z*z/n)),min(1,(mid+half)/(1+z*z/n))


def percent(k,n,effective=None):
    if not n:
        return "—"
    p = k/n
    lo,hi = wilson(p,effective or n)
    return f"{k}/{n} · {100*p:.1f} [{100*lo:.1f}, {100*hi:.1f}]"


def rate(data,fn):
    # Worst within-game correlation (1) for the effective sample size, also at the boundaries.
    freq = Counter(x["game"] for x in data)
    return percent(sum(bool(fn(x)) for x in data),len(data),len(data)**2/sum(v*v for v in freq.values()))


def estimate(data,fn,den=lambda x:1):
    # Ratio estimate with cluster-robust influence functions and finite-cluster correction.
    total = sum(den(x) for x in data)
    point = sum(fn(x) for x in data)/total
    scores = defaultdict(float)
    for x in data:
        scores[x["game"]] += fn(x)-point*den(x)
    n = len(scores)
    err = 1.96*sqrt(n/(n-1)*sum(t*t for t in scores.values()))/total
    return point,point-err,point+err


def metric(data,fn,den=lambda x:1):
    if len({x["game"] for x in data})<2:
        return "—"
    return "{:.2f} [{:.2f}, {:.2f}]".format(*estimate(data,fn,den))


def ref(x):
    return f"{x['seed']}/{x['team']}/{x['ply']}/{x['hash']}"


def examples(data):
    held = split()
    return "、".join([ref(x) for x in sorted(data,key=lambda r:r["event"]) if x["seed"] not in held][:3])


def gap(x):
    if 0<x["depth"]<=len(x["gaps"]):
        return x["gaps"][x["depth"]-1]
    return next((r["gap"] for r in load("probe") if r["event"]==x["event"]),None)


def motifs(data):
    out = ["|主类|占比 %|分差均值|比实搜更深才追平 %|复放例|","|---|---|---|---|---|"]
    for key,label in NAMES.items():
        group = [x for x in data if x["motif"]==key]
        valid = [x for x in group if gap(x) is not None]
        out.append(f"|{label}|{rate(data,lambda x:x['motif']==key)}|{metric(valid,gap)}|"
                   f"{rate(group,lambda x:x['seen']>x['depth'])}|{examples(group)}|")
    valid = [x for x in data if gap(x) is not None]
    out += ["",f"取到同深分差 {len(valid)}/{len(data)}，中位 {median(map(gap,valid)):.2f} 分。"
            f"正分差 {rate(valid,lambda x:gap(x)>1e-5)}%，深度内曾追平 {rate(data,lambda x:0<x['seen']<=x['depth'])}%，"
            f"超过实搜才追平 {rate(data,lambda x:x['seen']>x['depth'])}%，未见追平 {rate(data,lambda x:not x['seen'])}%。",
            f"搭档出手 {rate(data,lambda x:x['partner'])}%，旗已亮 {rate(data,lambda x:x['revealed'])}%，"
            f"落点有雷 {rate(data,lambda x:x['mine'])}%，更晚根未决 {rate(data,lambda x:x['later_unknown'])}%。",
            f"比旧档首次证据更晚找到 {sum(x['ply']>cases()[x['event']]['first'] for x in data)} 例。"
            f"20k 复选吻合历史 {rate(data,lambda x:x['recorded'])}%。",""]
    return out


def tactics():
    a = load("dev-audit")+load("sealed-audit")
    b = load("delay")
    out = ["## A1 可守与 A1b 挡原路线","",
           "按表中顺序取首个命中类。封铁路要求落位后对方一条通向旗旁两格内的长铁路合法着消失，排除落点自身。"
           "回吃要求上一手在该点有接触且当手吃掉对手。调防指存活并缩短到旗的公路距离。雷、亮旗和搭档另计，可交叉。",
           "分差为冠军选着减防着，V5 各分支独立全窗，静搜同原版，每支每深上限 120k，查至 6 层或实搜深度较大者。"
           "首次差 ≤ 1e−5 算追平，不等于全局最优，之后可能反转。A1b 中断的两例实搜层另以 480k、最高 3.2M 补算分差，"
           "首次追平深度只用原预算已完成层，未见含截尾。","",
           "### A1 原档可守 153 例","",*motifs(a),
           f"原夺旗手后再守一手，800k 裁判证成 {rate(a,lambda x:x['deeper']==1)}%，"
           f"证伪 {rate(a,lambda x:x['deeper']==-1)}%，未知 {rate(a,lambda x:not x['deeper'])}%。"
           "只收证成且无更晚未决根的题。先分发牌再过滤，两半无相同发牌。",""]
    for name in ("dev","sealed"):
        group = load(name)
        out.append(f"- {name} 从 {len(load(name+'-audit'))} 例留下 {len(group)} 题、"
                   f"{len({x['seed'] for x in group})} 次发牌。SHA-256 \x60{digest(OUT/(name+'.jsonl'))}\x60。")
    out += ["","### A1b 原档挡路线 383 例","",*motifs(b),
            "在最后可复核根，守方任选合法着，攻方有即夺就夺，否则按原线，偏离或原线结束后沿用旧档排序首着。"
            "逐层求最大延迟，上限 4 手，终局仍在席按存活计。这里的下界只对这个受限攻方成立。","",
            "|多撑手数|占比 %|","|---|---|"]
    for n in range(1,S["delay_cap"]+1):
        out.append(f"|{n if n<S['delay_cap'] else '≥4'}|{rate(b,lambda x:x['gain']==n)}|")
    out += ["",f"延迟下界均值 {metric(b,lambda x:x['gain'])} 手，其中预算耗尽 {sum(x['bound']==0 for x in b)} 例。"
            f"同一防着放开攻方重判原期限，能守 {rate(b,lambda x:x['free']==1)}%，"
            f"守不住 {rate(b,lambda x:x['free']<0)}%，未知 {rate(b,lambda x:x['free']==0)}%。"
            "保留旧分层，全部排除出题库。",""]
    return out


def horizon():
    d = load("horizon")
    panel = load("refine")
    rise = load("rise")
    suffix = {x["event"]:x["capture"]-x["boundary"] for x in d}
    def late(x,k):
        return x[k]<=suffix[x["event"]]
    out = ["## A2 警报时间与失守边界","",
           "从开局逐个检查防守两席的回合。只从冠军估值隐去该旗对最近旗距、压迫与可直取的贡献，棋盘和终局规则不变。"
           "以隐去后己方分数提高 ≥4 分首次出现为警报，静评与两次 20k 搜索的共同完整深度分别算。"
           "它度量对该旗的估值敏感度，未涵盖共同出现的终局损失，也可能把开局压力当作危险。"
           "搜索共查 "+str(sum(x["search_roots"] for x in d))+" 根，无共同深度 "+str(sum(x["missing"] for x in d))+" 根。","",
           "|信号|有警报 %|有警报时平均提前手数|未报或只提前至多 2 手 %|","|---|---|---|---|"]
    for data,label in ((d,"绝对"),(rise,"突增")):
        for k in ("static","search"):
            some = [x for x in data if x[k]>0]
            out.append(f"|{label} {k}|{rate(data,lambda x:x[k]>0)}|{metric(some,lambda x:x[k])}|{rate(data,lambda x:x[k]<=2)}|")
    out += ["",f"绝对阈值在 232/232 例首个本队回合就报警，不能定位危险。探索性补测改看同一指标较前八手内"
            f"任一次己方观测上升 ≥4 分，查 {sum(x['roots'] for x in rise)} 根，深度缺失 {sum(x['missing'] for x in rise)} 根。"
            "两者均没有匹配胜局对照，不能宣称有预测力。",
            f"以 12 手深裁已证必失区间为参照，进入区间才首次突增或始终没报，静评 {rate(rise,lambda x:late(x,'static'))}%，"
            f"搜索 {rate(rise,lambda x:late(x,'search'))}%，同局配对差（搜索减静评）"
            f"{metric(rise,lambda x:100*(late(x,'search')-late(x,'static')))} 个百分点。真正来不及的比例可能更高。"]
    out += ["",f"深裁查 232 例，每例均耗 {metric(d,lambda x:x['judge_seconds'])} 秒，合计 "
            f"{sum(x['judge_seconds'] for x in d):.1f} 进程秒。原期限不变，向前看 12 手、每根每次 800k。"
            "先尝试受限攻击击穿全部守着，否则自由攻守重判。自夺旗向前找连续必失后缀。"
            "前一根证实可守才有精确转折，否则所列为已证后缀前一手，真实转折可能更早。"
            f"全量精确 {rate(d,lambda x:x['exact'])}%。均匀抽 30 例，把窗口拉至 16 手、每根每次 3.2M，"
            f"沿已证后缀继续回查，精确 {rate(panel,lambda x:x['exact'])}%。",
            "","|边界处可见变化|样本占比 %|其中精确|复放例|","|---|---|---|---|"]
    for key,name in BOARD.items():
        group = [x for x in panel if x["board"]==key]
        out.append(f"|{name}|{rate(panel,lambda x:x['board']==key)}|{sum(x['exact'] for x in group)}|{examples(group)}|")
    out += ["","近卫指距旗两格内的防子。铁路新通指对方新增通往该圈的长线合法着。"
            "远离和迫近按公路距离，炸弹他用指己方炸弹走到圈外，剩余归其他节奏。"
            "这些是边界处的现象，不能单凭它归因。30 例逐案表在本机 refine.jsonl。","",
            "|复放键|已证连续必失手数|前一根|棋盘变化|","|---|---|---|---|"]
    held = split()
    for x in panel:
        name = "留出同发牌，隐去标识" if x["seed"] in held else ref(x)
        label = "可守" if x["exact"] else "窗口外" if x["boundary"]==x["start"] else "预算不明"
        out.append(f"|{name}|{x['capture']-x['boundary']}|{label}|{BOARD[x['board']]}|")
    out.append("")
    return out


def comparison(d,a):
    if a=="plain":
        return 0,0,0
    # Rare discordant games: simultaneous score bounds avoid a spurious zero-width interval.
    eff = len(d)**2/sum(v*v for v in Counter(x["game"] for x in d).values())
    p = sum(bool(x[a]["v"]) and not x["plain"]["v"] for x in d)/len(d)
    q = sum(bool(x["plain"]["v"]) and not x[a]["v"] for x in d)/len(d)
    l1,h1 = wilson(p,eff,2.241403)
    l2,h2 = wilson(q,eff,2.241403)
    return 100*(p-q),100*(l1-h2),100*(h1-l2)


def methods():
    known,unknown = load("known"),load("unknown")
    out = ["## A3 等节点解题","",
           "每例 100k 次核心后继，逆序检查原八手内两席全部防守根。任一根能守即证成，所有根均无解才证伪，"
           "无防守根 2 例单列为平凡无解并留在 232 分母。验证只用实际席位存活，不用静评分数作证明。"
           "三臂复用 V5 生成、排序与记账。延伸臂在浅两层的二值 αβ 中，造威胁或消威胁最多延两手，未决用余额回全深。"
           "竞速臂以原位阻挡下两队最短夺旗和封堵路径调整前两层顺序，限 3 步，按原生移动与碰撞求末次接触。"
           "路径估算不作裁定，成本另计入时延。差值为同根仅目标解出减仅普通解出，"
           "用两组 97.5% 聚类 Wilson 界交叉相减，避免零差零宽。δ=10 pp，区间排除零或落在 ±5 pp 内算明确。","",
           "|方法|误证 / 已失 %|误否 / 可守 %|已知解出 %|待判解出 %|证成 / 证伪|相对普通差 pp|判读|每例毫秒|",
           "|---|---|---|---|---|---|---|---|---|"]
    for a,errors in soundness(known).items():
        pos = [x for x in known if x["status"]=="proved"]
        neg = [x for x in known if x["status"]=="none"]
        line = f"|{a}|{rate(neg,lambda x:x[a]['v']>0)}|{rate(pos,lambda x:x[a]['v']<0)}|{rate(known,lambda x:x[a]['v'])}|"
        if errors["false_proof"]:
            out.append(line+"未准入|—|—|—|—|")
            continue
        p,lo,hi = comparison(unknown,a)
        verdict = "基准" if a=="plain" else "差异明确" if lo>0 or hi<0 else "±5 内" if lo>=-5 and hi<=5 else "未定"
        wins = sum(x[a]["v"]>0 for x in unknown)
        losses = sum(x[a]["v"]<0 for x in unknown)
        out.append(line+f"{rate(unknown,lambda x:x[a]['v'])}|{wins} / {losses}|{p:.2f} [{lo:.2f}, {hi:.2f}]|"
                   f"{verdict}|{metric(unknown,lambda x:1000*x[a]['seconds'])}|")
    out += ["","|同根与普通搜索成对比较|都解出|仅目标|仅普通|都未决|","|---|---|---|---|---|"]
    for a in ARMS[1:]:
        if a not in unknown[0]:
            continue
        pairs = Counter((bool(x[a]["v"]),bool(x["plain"]["v"])) for x in unknown)
        out.append(f"|{a}|{pairs[True,True]}|{pairs[True,False]}|{pairs[False,True]}|{pairs[False,False]}|")
    out += ["","待判例的八手窗口起点可复放于 "+examples(unknown)+"。零误证只适用于已知集，待判集没有外部真值。",""]
    return out


def battery():
    d = load("battery")
    probe = [x for x in load("probe") if x["status"]=="proved"]
    held = [x for x in load("sealed-audit") if x["deeper"]==1 and not x["later_unknown"]]
    out = ["## A4 短板测量与试验功效","",
           f"留出 {len(d)} 根，20k 固定节点吞吐 {metric(d,lambda x:x['nodes'],lambda x:x['seconds'])} 节点/秒，"
           f"平均深度 {metric(d,lambda x:x['depth'])}。45 ms 内最后完整层平均 {metric(d,lambda x:x['clock_depth'])}，"
           f"完成这些层用 {metric(d,lambda x:x['clock_nodes'])} 节点。串行实测，另设 100k 上限，越时迭代丢弃，不作隔离或强度依据。",
           f"静评与 100k 搜索值同号 {rate(d,lambda x:(x['static']>0)==(x['deep']>0) and (x['static']<0)==(x['deep']<0))}%，"
           f"100k 较 20k 更深 {rate(d,lambda x:x['deep_depth']>x['depth'])}%，改着 {rate(d,lambda x:not x['same'])}%。"
           f"20k 实选守旗通过 {rate(held,lambda x:x['pass']==1)}%。"
           "题来自冠军实败，低分有筛选效应，不能外推总体。深搜同属 V5，也不代表真值。",
           f"探索性开发题复查，100k 相对 20k 改着 {rate(probe,lambda x:x['changed'])}%，"
           f"用同一加深一手的裁判验实选，守住 {rate(probe,lambda x:x['pass']==1)}%，"
           f"未决 {rate(probe,lambda x:x['pass']==0)}%。未用留出题调参。","",
           "每格 5,000 次，独立模拟换座两局、和率 4%，沿用五档配对似然及 α=β=5%。"
           "现筛 0/+60 每发牌看一次，上限 150。新确认冻结组合，在独立发牌上累积 0/+20，"
           "每周期 150 对后看一次、最多 8 周期，不清空似然。未决不晋升。"
           "固定组合行直接指定真实 Elo。含筛选行先让三个候选各用独立 50 对，估计为正者打包，"
           "每项真实增益假设为表值的三分之一并相加。全落选跳过，测试不复用筛选局。","",
           "|流程|Elo|H1 %|H0 %|未决 %|跳过 %|均用确认对数|真值 ≥20 时误否 %|","|---|---|---|---|---|---|---|---|"]
    for x in load("power"):
        label = ("现筛","固定组合","含筛选")[x["mode"]]
        n = x["trials"]
        rates = "|".join(percent(x[k],n) for k in ("H1","H0","open","skip"))
        out.append(f"|{label}|{x['elo']}|{rates}|{x['pairs']/n:.1f}|{percent(x['miss'],x['eligible'])}|")
    out += ["","0 Elo 行 H1 为误报。固定组合 +20 行 H0 为误否，未决另列。含筛选的最后一列以实际组合 ≥20 的试验为分母。"
            "现筛的备择是 +60，表内没有达到该备择的格。模拟未覆盖同发牌相关、候选相互抵消或反复挑组合。",""]
    return out


def render():
    census = load("census")
    out = ["# FGR0 测量表","",
           "表中占比为分子/分母、百分比及 95% 区间。按局聚类，同一局多次失旗不独立。比例用组内完全相关下的"
           "有效样本量 (Σm)²/Σm² 做 Wilson 近似，均值和比值用按局聚类的线性化标准误，"
           "模拟按独立重复做 Wilson。小组与零差区间要谨慎解读。复放键依次为发牌、败队、手序、全明观察局面哈希，"
           "均从 0 计手，公开示例排除整批留出发牌。","",
           f"618 局中 {len({x['game'] for x in census})} 局有失旗事件，1,167/1,167 次回放对齐，排除 0。"
           f"探针 {len(load('pilot'))} 例，平均 {metric(load('pilot'),lambda x:x['seconds'])} 秒。","",
           "|原分层|事件占比 %|","|---|---|"]
    out.extend(f"|{key}|{rate(census,lambda x:x['status']==key)}|" for key in EXPECTED)
    out += ["",*tactics(),*horizon(),*methods(),*battery(),
            "## 本机复算","",
            "在备齐前三轮归档、第四轮诊断与同哈希布局库的干净工作树运行。"
            "每段用 `python tools/cpu_lock.py -- python tests/fgr0/study.py <阶段>`，"
            "顺序为 `build`、`census`、`extract`、`horizon`、`solve`、`battery`、`followup`、`probe`。"
            "结果在 `data/derived/fgr0/`，拒绝覆盖旧 JSONL。原档配置、观察文件仅容许 CRLF 与 LF 的字节差，"
            "规则和布局按原哈希逐字节核对。题目以原档事件号定位可重建前缀，题库和审计文件均在本机，留出设只读。",
            "用 `python tests/fgr0/tables.py` 生成本表，再运行 `python tools/cpu_lock.py -- python tests/verify/fgr0-flag-loss-study.py`。"
            "验收会复演所有对局和两半入库题。程序与时延因本机编译而异，题目语义另按固定摘要核对。",
            "复核单个表内示例用 `python tools/cpu_lock.py -- python tests/fgr0/study.py replay 209010/0/60/1313987883365538877`。"
            "替换末参即可验证其他复放键，仅返回核对结果，拒绝留出发牌。",""]
    return "\n".join(out)


if __name__=="__main__":
    (HERE/"RESULTS.md").write_text(render(),encoding="utf8",newline="\n")
