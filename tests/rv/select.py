"""Pick 5 instructive games per mode from build/rv/summary.jsonl (public-level fields) and print aggregates only.
Private ranks are read only to count aggregate patterns (marshal trades), never printed per game."""
import json
import statistics as st
from collections import Counter

S = [json.loads(l) for l in open('D:/junqi-lab/build/rv/summary.jsonl')]
P = {(r['index'], r['dark']): r for r in map(json.loads, open('D:/junqi-lab/build/rv/private.jsonl'))}


def winner(r):
    return 0 if r['result'] == 1 else 1 if r['result'] == 2 else None


def pick(dark):
    g = [r for r in S if r['dark'] == dark]
    dec = [r for r in g if winner(r) is not None]
    pure = [r for r in dec if not r['mixed']]
    med = st.median(r['plies'] for r in pure)
    out = {}
    out['A 速胜（纯冠军自对弈，最短的正常胜局）'] = min((r for r in pure if r['plies'] >= 80), key=lambda r: r['plies'])
    def behind(r):  # winner's material deficit at ply 100 (team0 - team1 diff, signed for the winner)
        d = r['diff'][1]
        return d if winner(r) == 0 else -d
    out['B 逆转（100 手时子力落后最多仍获胜）'] = min((r for r in pure if r['plies'] > 120), key=behind)
    draws = [r for r in g if r['result'] == 3 and r['end'] == 'no_progress_draw']
    out['C 长残局和棋（无进展判和中最长）'] = max(draws, key=lambda r: r['plies'])
    pool = [r for r in pure if (r['mode'] == 1 or dark == 0)]
    out['D 标准局（胜局中位长度）'] = min(pool, key=lambda r: (abs(r['plies'] - med), r['index']))
    if dark == 1:
        ups = []
        for r in dec:
            pl = P[(r['index'], 1)]['players']
            if any(pl) and winner(r) is not None:
                nb_team = [s % 2 for s in range(4) if pl[s]][0]
                if winner(r) == nb_team:
                    ups.append(r)
        out['E 混池爆冷（较弱一方获胜）'] = max(ups, key=lambda r: r['plies']) if ups else None
    else:
        def lead_lost(r):
            return abs(r['diff'][1])
        out['E 领先未转化（100 手时子力领先最大却和棋）'] = max((r for r in g if r['result'] == 3), key=lead_lost)
    return g, out


for dark, name in ((1, '四暗 HV8 自对弈 j1'), (0, '双明 HV6 自对弈 j2')):
    g, out = pick(dark)
    res = Counter(r['result'] for r in g)
    first_rev = [min(r['flag_reveal']) for r in g if r['flag_reveal']]
    # aggregate pattern: how marshals leave the game (private ranks, aggregate count only)
    mm = Counter()
    for r in g:
        for e in P[(r['index'], dark)]['events']:
            if 11 in (e['a'], e['d']) and e['out'] != 0:
                other = e['d'] if e['a'] == 11 else e['a']
                lost = (e['a'] == 11 and e['out'] in (2, 3)) or (e['d'] == 11 and e['out'] in (1, 3))
                if lost:
                    mm['对司令' if other == 11 else '被炸弹' if other == 2 else '踩地雷' if other == 1 else '其他'] += 1
    print(f"\n== {name}: {len(g)} 局；胜负和 {res[1]+res[2]}/{res[3]}（截断 {res[4]}）；中位 {st.median(r['plies'] for r in g):.0f} 手；"
          f"首次亮旗中位第 {st.median(first_rev):.0f} 手（{len(first_rev)} 局有亮旗）；司令出局方式 {dict(mm)}")
    for k, r in out.items():
        if r is None:
            print(k, '无')
            continue
        print(f"{k}: 局号 {r['index']}，{'选布器' if r['mode']==1 else '库发牌'}{'，混池' if r['mixed'] else ''}，结果 {r['result']}，"
              f"{r['end']}，{r['plies']} 手，碰撞 {r['collisions']}，出局手 {r['elim']}，亮旗手 {r['flag_reveal']}，"
              f"子力差(0队-1队) 40/100/180/终 {r['diff']}")
