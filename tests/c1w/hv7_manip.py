"""Manipulation check for the HV7-protocol games: every row of both teams in chosen.txt, four distinct rows per
game, both games of a pair carry the same rows by seat, chooser rows actually used. Row ids only (no layouts).
usage: python tests/c1w/hv7_manip.py <games.jsonl> <chosen.txt>"""
import json
import sys

rows = [json.loads(line) for line in open(sys.argv[1]) if line.startswith("{")]
chosen = {int(x) for x in open(sys.argv[2]).read().split()}
assert len(chosen) == 89
pairs = {}
for r in rows:
    pairs.setdefault(r["pair"], []).append(r)
ok_in = all(set(r["rows"]) <= chosen for r in rows)
ok_distinct = all(len(set(r["rows"])) == 4 for r in rows)
ok_pair = all(len(v) == 2 and v[0]["rows"] == v[1]["rows"] and {x["swap"] for x in v} == {0, 1} for v in pairs.values())
used = {i for r in rows for i in r["rows"]}
out = dict(games=len(rows), pairs=len(pairs), all_rows_in_chosen=ok_in, four_distinct=ok_distinct,
           same_rows_by_seat_in_pair=ok_pair, distinct_rows_used=len(used),
           fallbacks=sum(r["fallbacks"] for r in rows), mode={r["mode"] for r in rows} == {"chosen_both"})
print(json.dumps(out))
sys.exit(0 if ok_in and ok_distinct and ok_pair and out["mode"] and not out["fallbacks"] else 1)
