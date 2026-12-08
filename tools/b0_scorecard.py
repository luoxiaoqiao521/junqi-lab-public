"""Score only the locked B0 panel. Attribute descriptive events to their actual actor."""
from collections import Counter, defaultdict
from math import ceil
from statistics import mean, median

from serial_b0_anchor import CANDIDATE, EXE, OLD, PLAN, PLAYER, PROFILES, ROOT, TRIAL, WORK, digest, read, write_receipt
from serial_public_value_calibration import paired_interval


def recurrence(states, moves):
    offsets = defaultdict(list)
    teams = set()
    first = None
    for i, (seat, board) in enumerate(states):
        prev = offsets[seat, board]
        for j in reversed(prev):
            a = 2*j-i
            if a < 0:
                break
            if a in prev and moves[a:j] == moves[j:i]:
                teams.update(actor % 2 for actor, _, _ in moves[a:j])
                if first is None:
                    first = (a, i-j)
                break
        prev.append(i)
    return teams, first


def behavior(row):
    board = {n:n for n in range(120) if n % 30 not in (6, 8, 12, 16, 18)}
    prev, defended = {}, {}
    counts = [Counter(), Counter()]
    states, sequence, cycles = [], [], []
    def finish():
        sides, example = recurrence(states, sequence)
        if example is not None:
            cycles.append([start+example[0], example[1]])
        for side in sides:
            counts[side]["cycle_game"] = 1
        states.clear()
        sequence.clear()
    start = 0
    for ply, seat, a, b, outcome, reveal, retire, skip in row["events"]:
        side = seat % 2
        token = board[a]
        assert token//30 == seat and (b in board) == (outcome != 0)
        c = counts[side]
        c["actions"] += 1
        c["comparable"] += seat in prev
        c["return"] += prev.get(seat) == (token, b, a)
        prev[seat] = (token, a, b)
        states.append((seat, tuple(sorted(board.items()))))
        if outcome or retire or reveal:
            finish()
            start = ply
        else:
            sequence.append((seat, a, b))
        defended.pop(a, None)
        if outcome == 2:
            hit = defended.setdefault(b, set())
            c["repeat_loss"] += seat in hit
            hit.add(seat)
        else:
            defended.pop(b, None)
        del board[a]
        if outcome in (0, 1):
            board[b] = token
        if outcome == 3:
            del board[b]
        if retire:
            for square in [n for n,t in board.items() if (1 << (t//30)) & retire]:
                del board[square]
                defended.pop(square, None)
    finish()
    return dict(m1=counts[row["team"]], v3=counts[1-row["team"]], cycles=cycles)


def percentiles(values):
    xs = sorted(values)
    return dict(n=len(xs), p50=median(xs), p95=xs[ceil(.95*len(xs))-1],
                p99=xs[ceil(.99*len(xs))-1], maximum=xs[-1], over_1000=sum(x>1000 for x in xs))


def first_exit(row, team):
    exits = [(p, row["causes"][s]) for s,p in enumerate(row["exits"]) if p and s%2==team]
    if not exits:
        return None
    earliest = min(p for p,_ in exits)
    return [earliest, [reason for p,reason in exits if p==earliest]]


def summarize_role(rows, role):
    counts = Counter()
    ms, exits = [], []
    first_causes = Counter()
    for row in rows:
        counts.update(row["behavior"][role])
        team = row["team"] if role == "m1" else 1-row["team"]
        for s in (team, team+2):
            ms.extend(row["latency_ms"][s])
        e = first_exit(row,team)
        if e:
            exits.append(e[0])
            first_causes.update(e[1])
    return dict(counts=counts, return_pct=100*counts["return"]/counts["comparable"],
                latency_ms=percentiles(ms), first_exits=exits, first_exit_median=median(exits) if exits else None,
                first_exit_none=len(rows)-len(exits), first_causes=first_causes,
                repeat_loss_games=sum(r["behavior"][role]["repeat_loss"]>0 for r in rows))


def profile_result(rows, profile, legacy):
    assert len(rows)==16 and sum(len(r["events"]) for r in rows)==sum(r["plies"] for r in rows)
    scores = Counter(r["score"] for r in rows)
    assert sum(scores[z] for z in (0,1,2))==16 and all(not r["technical"] for r in rows)
    grouped = {}
    for seed in range(1112200,1112208):
        legs=[r for r in rows if r["seed"]==seed]
        assert sorted(r["team"] for r in legs)==[0,1] and len({r["opening"] for r in legs})==1
        grouped[seed]=mean(r["score"]*50 for r in legs)
    comparisons={}
    for arm in ("bare","search"):
        ref=legacy["anchor"]["rules"][profile][arm]
        diff=[v-ref["families"][str(seed)] for seed,v in grouped.items()]
        comparisons[arm]=dict(points=mean(diff),ci95=paired_interval(diff),by_family=diff)
    return dict(wdl=[scores[2],scores[1],scores[0]],win_pct=scores[2]*100/16,score_pct=mean(grouped.values()),
                score_ci95=paired_interval(list(grouped.values())),family_points=grouped,vs_gen0=comparisons,
                cycle_games=sum(bool(r["behavior"]["cycles"]) for r in rows),
                timing_and_behavior={role:summarize_role(rows,role) for role in ("m1","v3")},
                natural=16,technical=0,truncated=0,ends=Counter(r["end"] for r in rows),
                wall_seconds=sum(r["seconds"] for r in rows))


def inventory():
    rows=[]
    roots=[ROOT/"tools",ROOT/"ops/research-plans"]
    sources={p:p.read_text(encoding="utf8",errors="replace") for base in roots for p in base.glob("*")
             if p.suffix in (".py",".md") and not p.name.startswith(("b0_","serial_b0"))}
    markers={"wave6/v3_fortress.py","wave6/route_race_gcc.py"}
    for wave in range(4,10):
        for p in sorted((ROOT/f"build/wave{wave}/players").glob("*.py")):
            key=f"wave{wave}/{p.name}"
            role="stateful_benchmark" if key in markers else "historical"
            refs=[f.relative_to(ROOT).as_posix() for f,body in sources.items() if p.name in body]
            rows.append(dict(path=p.relative_to(ROOT).as_posix(),sha256=digest(p),role=role,b0_eligible=False,
                             practice=False,literal_filename_mentions=refs))
    return dict(files=rows,archived_gen0_sha=digest(ROOT/"build/wave11a/generation0.bin"),
                practice_entry="start-mvp.ps1",default_practice="flag-route",b0_players=[digest(CANDIDATE),digest(PLAYER)])


def summarize():
    legacy=read(OLD)
    reports={}
    journal=[]
    hashes={}
    for profile in PROFILES:
        rows=[]
        for p in sorted(WORK.glob(f"match-{profile}-*.json")):
            row=read(p)
            assert row["binary"]==digest(EXE)
            row["behavior"]=behavior(row)
            row["first_exit"]={role:first_exit(row,side) for role,side in (("m1",row["team"]),("v3",1-row["team"]))}
            journal.append({k:row[k] for k in ("profile","seed","team","score","opening","plies","first_exit","behavior")})
            rows.append(row)
            hashes[p.name]=digest(p)
        reports[profile]=profile_result(rows,profile,legacy)
    assert len(hashes)==32 and not list(WORK.glob("fault-*.json"))
    write_receipt(WORK/"evidence.json",dict(rules=reports,gate=read(WORK/"gate.json"),matches=journal,receipts=hashes,
        archived_control=digest(OLD),inventory=inventory(),plan=digest(PLAN)))
