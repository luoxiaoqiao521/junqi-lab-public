"""Expected-value order of open items in docs/BACKLOG.md (section "## EV 排序").

usage: python tools/ev_rank.py          print the order; exit 1 if the rules below are broken

Table columns: 号 | 类 | 项 | 效果若过（分） | 通过概率 | 时 | 零新局探针 | 状态 | 越序理由 | 杠杆
  EV = effect x probability (points), EV/h = EV / hours. 状态: 现在 / 待 / 暂停 / 完成 / 关闭.
Rules (choke point for starting work; the session-start hook and tools/check.ps1 run this):
  R1 every 现在/待 row has numeric effect, probability (0-1) and hours > 0;
  R2 exactly one row is 现在, and it has the highest EV/h among 现在/待 rows unless 越序理由 is filled;
  R3 a row whose 零新局探针 column starts with 未做 cannot be 现在 (run the zero-new-game probe row first);
  R4 a candidate's probability may not differ from its lever's measured pass rate (ops/ladder.jsonl: promoted /
     compared) by more than 0.25 unless 越序理由 contains "p:" with the evidence. Probability comes from history,
     not from a guess. Effect calibration (predicted vs observed points) is in ops/calibration.jsonl.
Forecast ledger ops/forecasts.jsonl: every probe/candidate gets p_pass before it runs, outcome 0/1 after; the Brier
score and the gap between mean forecast and hit rate are printed (the controller's own calibration). Probe rows should
name competing hypotheses and the killing outcome ("假设") — printed as a reminder, not an error.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OPEN = ("现在", "待")


def rows(text):
    m = re.search(r"^## EV 排序.*?\n(.*?)(?:\n## |\Z)", text, re.S | re.M)
    if not m:
        raise SystemExit("ev_rank: section '## EV 排序' missing in docs/BACKLOG.md")
    out, started = [], False
    for line in m.group(1).splitlines():
        if not line.startswith("|"):
            if started:
                break  # the table ends at its first non-table line
            continue
        started = True
        if line.startswith("|---") or line.startswith("| 号"):
            continue
        c = [x.strip() for x in line.strip().strip("|").split("|")]
        if len(c) != 10:
            raise SystemExit(f"ev_rank: row needs 10 columns: {line}")
        out.append(dict(id=c[0], kind=c[1], item=c[2], effect=c[3], p=c[4], hours=c[5], probe=c[6], state=c[7],
                        reason=c[8], lever=c[9]))
    return out


def num(s):
    try:
        return float(re.match(r"[-+]?\d+(\.\d+)?", s).group(0))
    except (AttributeError, ValueError):
        return None


def base_rates():
    import json
    rates = {}
    for line in (ROOT / "ops/ladder.jsonl").read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        n, k = rates.get(r["lever"], (0, 0))
        rates[r["lever"]] = (n + 1, k + bool(r["promoted"]))
    return rates


def forecasts():
    import json
    path = ROOT / "ops/forecasts.jsonl"
    if not path.exists():
        return
    done = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
    done = [r for r in done if r.get("outcome") in (0, 1)]
    if not done:
        return
    n = len(done)
    brier = sum((r["p_pass"] - r["outcome"]) ** 2 for r in done) / n
    mean_p = sum(r["p_pass"] for r in done) / n
    hit = sum(r["outcome"] for r in done) / n
    ref = sum((hit - r["outcome"]) ** 2 for r in done) / n
    print(f"forecast ledger: n {n}, Brier {brier:.3f} (constant hit-rate reference {ref:.3f}), mean forecast {mean_p:.2f} vs hit rate {hit:.2f}")


def probe_share(hours=24):
    """Share of locked CPU time in the last `hours` spent on probe rows (类 starts with 探针) vs everything else.
    Standing build track rule (user 2026-12-18): probes and diagnostics take at most about 20%."""
    import json, sys
    from datetime import datetime, timedelta, timezone
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        import cpu_lock
        log = cpu_lock.lock_dir().parent / "cpu_lock_holds.jsonl"
    except Exception:
        return
    if not log.exists():
        return
    kinds = {r["id"]: r["kind"] for r in rows((ROOT / "docs/BACKLOG.md").read_text(encoding="utf-8"))}
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    probe = other = 0.0
    for line in log.read_text(encoding="utf-8").splitlines():
        try:
            h = json.loads(line)
            if datetime.fromisoformat(h["start"]) < since or not h.get("ev_row") or h["ev_row"] in ("infra", "test"):
                continue
        except (ValueError, KeyError):
            continue
        if kinds.get(h["ev_row"], "").startswith("探针"):
            probe += h["seconds"]
        else:
            other += h["seconds"]
    if probe + other > 0:
        share = probe / (probe + other)
        flag = "  ABOVE 20% CAP: next CPU goes to the build track" if share > .2 else ""
        print(f"probe share of locked CPU (last {hours} h): {share:.0%} of {(probe + other) / 3600:.1f} h{flag}")


def main():
    probe_share()
    forecasts()
    rates = base_rates()
    print("lever pass rates (ops/ladder.jsonl promoted/compared): " +
          ", ".join(f"{k} {v[1]}/{v[0]}" for k, v in rates.items()))
    items = rows((ROOT / "docs/BACKLOG.md").read_text(encoding="utf-8"))
    errors, ranked = [], []
    for r in items:
        if r["state"] not in OPEN:
            continue
        e, p, h = num(r["effect"]), num(r["p"]), num(r["hours"])
        if e is None or p is None or h is None or not 0 <= p <= 1 or h <= 0:
            errors.append(f"R1 {r['id']}: effect/probability/hours missing or invalid")
            continue
        ranked.append((e * p / h, e * p, r))
        lv = rates.get(r["lever"])
        if r["kind"].startswith("候选") and lv and abs(p - lv[1] / lv[0]) > .25 and "p:" not in r["reason"]:
            errors.append(f"R4 {r['id']}: probability {p} vs lever '{r['lever']}' rate {lv[1]}/{lv[0]} without 'p:' evidence")
    ranked.sort(key=lambda t: -t[0])
    for rate, ev, r in ranked:
        print(f"{r['id']:>5} {r['state']:<2} EV {ev:4.2f} pts  EV/h {rate:4.2f}  {r['item'][:60]}")
    now = [t for t in ranked if t[2]["state"] == "现在"]
    if len(now) != 1:
        errors.append(f"R2 exactly one 现在 row required, found {len(now)}")
    elif ranked and now[0] is not ranked[0] and now[0][0] < ranked[0][0] and not now[0][2]["reason"]:
        errors.append(f"R2 现在 {now[0][2]['id']} is below {ranked[0][2]['id']} in EV/h and has no 越序理由")
    for _, _, r in now:
        if r["probe"].startswith("未做"):
            errors.append(f"R3 {r['id']} is 现在 but its zero-new-game probe is not done ({r['probe']})")
    for _, _, r in ranked:
        if r["kind"].startswith("探针") and "假设" not in r["item"]:
            print(f"reminder: probe {r['id']} has no competing hypotheses (假设) / killing outcome written")
    for e in errors:
        print("EV RULE:", e)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
