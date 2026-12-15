"""Render only aggregate, game-clustered measurements."""
from metrics import CLASSES, PHASE, RANKS, HEADS
from study import read

LABELS = ("旗","雷","炸弹","工兵","排长","连长","营长","团长","旅长","师长","军长","司令")
CONTACTS = ("攻胜","攻负","同消","雷","炸弹","旗")
BUCKETS = ("无低先验或硬排除","低先验","硬排除","低先验且硬排除")
SOURCES = {"engine":"DO1 引擎","human":"双明人谱留出"}
TITLES = ("实战敌子端点","实战碰撞","实战未亮敌旗","实战已亮敌旗","行动席实选攻击目标","行动席未选攻击目标",
          "候选接触全部敌子","候选碰撞","候选未亮敌旗","按根着敏感度加权","无条件根敌子（仅 B）",
          "事后差分","候选已亮敌旗")


def ci(value):
    if value is None:
        return "—"
    v,lo,hi = value
    return f"{v:.4f} [{lo:.4f}, {hi:.4f}]" if lo is not None else f"{v:.4f} [—]"


def row(cells, key, label):
    if key not in cells:
        return f"| {label} | 0 | — | — | — | — |"
    c = cells[key]
    end = "— | —" if key=="root" else f"{ci(c['L'])} | {ci(c['delta'])}"
    return f"| {label} | {c['n']} | {c['games']} | {ci(c['B'])} | {end} |"


def ceiling():
    yield "## B0 事后诊断专栏"
    yield ""
    yield "| 神谕臂对手 | 副 | 胜/和/负/截 | 神谕得分 | 首次越界 LLR | 神谕/对手 ms 每手 | 神谕/对手节点峰值 |"
    yield "|---|---:|---:|---:|---:|---:|---:|"
    for name,label in (("practice","练习引擎"),("B","D1+B")):
        r = read("screen-"+name)
        a,b = (r["stats"][k]["avg_ms"] for k in ("d1","gate"))
        wdl = "/".join(map(str,r["wdl"]))
        yield (f"| {label} | {r['n']} | {wdl} | {100*r['score'][0]:.2f}% | {r['llr'][0]:.4f} | "
               f"{a:.2f}/{b:.2f} | {r['stats']['max_nodes']}/{r['B_peak'] or '—'} |")
    yield ""
    yield "按副首次停界。神谕只用于这个事后实验，不输出逐着裁决、棋手或训练标签。"


def ordinary(c):
    yield "### B1 预测账本"
    yield ""
    yield "| 预测组 | 次数 | 有效局 | B | L | 配对 L−B |"
    yield "|---|---:|---:|---:|---:|---:|"
    yield row(c,"combined","实战三头合计")
    for i,key in enumerate(HEADS):
        if key not in ("weighted","pair"):
            yield row(c,key,TITLES[i])
    for head in ("endpoint","outcome","hidden","chosen","declined","ranks"):
        title = TITLES[HEADS.index(head)]
        for phase,label in enumerate(PHASE):
            yield row(c,f"{head}/phase/{phase}",f"{title} · {label}")
        for seat in (1,3):
            yield row(c,f"{head}/seat/{seat}",f"{title} · 相对席 +{seat}")
    for key,label in zip(CLASSES,CONTACTS,strict=True):
        yield row(c,f"outcome/class/{key}",f"实战碰撞 · {label}")
    for key,label in zip(RANKS,LABELS,strict=True):
        yield row(c,f"endpoint/rank/{key}",f"实战端点 · {label}")
        yield row(c,f"ranks/rank/{key}",f"候选全部敌子 · {label}")
    for head in ("endpoint","ranks","chosen","declined"):
        for tag,title in (("low","先验 <5%"),("narrowed","硬排除"),("stale-B","B 未响应"),("stale-L","L 未响应")):
            yield row(c,f"{head}/tag/{tag}",f"{TITLES[HEADS.index(head)]} · {title}")
    yield ""
    yield "#### 实战端点分时段与棋种"
    yield ""
    yield "| 时段 · 棋种 | 次数 | 有效局 | B | L | 配对 L−B |"
    yield "|---|---:|---:|---:|---:|---:|"
    for i,p in enumerate(PHASE):
        for rank,label in zip(RANKS,LABELS,strict=True):
            yield row(c,f"endpoint/phase/{i}/{rank}",f"{p} · {label}")


def ordered(c):
    return sorted((key for key in c if key.startswith("cluster/")), key=lambda k:-c[k]["share"][0])


def weighted(c):
    yield "### B2a 固定 B 根着的敏感度"
    yield ""
    yield "| 组别 | 不确定棋子数 | 有效局 | 加权 B | 加权 L | 配对 L−B |"
    yield "|---|---:|---:|---:|---:|---:|"
    yield row(c,"weighted","全部")
    for i,label in enumerate(PHASE):
        yield row(c,f"weighted/phase/{i}",label)
    for rank,name in zip(RANKS,LABELS,strict=True):
        yield row(c,f"weighted/rank/{rank}",name)
    yield ""
    yield "按 L 加权损失总量占比排序，前十组。频率和损失占比均以该来源的不确定棋子为分母，单位为比例。"
    yield ""
    yield "| 时段 · 真值类 · 证据分组 | 次数 | 有效局 | 频率 | L 加权损失占比 | 加权 L−B |"
    yield "|---|---:|---:|---:|---:|---:|"
    for key in ordered(c)[:10]:
        x = c[key]
        _,phase,rank,bits = key.split("/")
        label = f"{PHASE[int(phase)]} · {LABELS[RANKS.index(rank)]} · {BUCKETS[int(bits)]}"
        yield (f"| {label} | {x['n']} | {x['games']} | {ci(x['frequency'])} | "
               f"{ci(x['share'])} | {ci(x['delta'])} |")


def differences(c):
    yield "### B2b 事后专栏 · 两个实际选择在真值局面的差"
    yield ""
    yield "| 根决策 | 个数 | 有效局 | Q(L)−Q(B) | 绝对差均值 |"
    yield "|---|---:|---:|---:|---:|"
    keys = [("pair","全部"),("pair/change/0","同着"),("pair/change/1","改着")]
    keys += [(f"pair/phase/{i}",p) for i,p in enumerate(PHASE)]
    keys += [(f"pair/move/{i}",p) for i,p in zip(("00","01","10","11"),("静→静","静→攻","攻→静","攻→攻"))]
    for key,label in keys:
        x = c.get(key)
        if x:
            yield f"| {label} | {x['n']} | {x['games']} | {ci(x['delta'])} | {ci(x['absolute'])} |"
        else:
            yield f"| {label} | 0 | 0 | — | — |"


def render(data):
    lines = ["# BL10 双明测量表", "", "定义、分母和复跑步骤见 [方法](METHOD.md)。", "", *ceiling()]
    for key,label in SOURCES.items():
        result = data[key]
        t,c = result["totals"],result["cells"]
        lines += ["",f"## {label}","",f"{result['games']} 局，{t['plies']} 手，{t['contacts']} 次碰撞，"
                  f"{t['roots']} 个根，{t['queries']} 个候选碰撞，抽中 {t['sampled']+sum(result['missing'])} 个根。","",
                  f"B2 有效 {t['sampled']} 根。按 B 选着、L 选着、敏感度、事后估值顺序，模拟库存冲突为 "
                  f"{'/'.join(map(str,result['missing'][:4]))} 根，旗位端点冲突为 "
                  f"{'/'.join(map(str,result['missing'][4:]))} 根。全部 B1 预测保留。","",
                  *ordinary(c),"",*weighted(c),"",*differences(c)]
    return "\n".join(lines)+"\n"
