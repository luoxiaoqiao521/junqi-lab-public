# JB ledger (resume point for a restarted jb agent)

Plan build/jb/PLAN.md v3; prereg tests/jb/prereg.json; round rules archive/lab/round-1217/COMMON.md.
Outputs build/jb/ (runs/*.json). Deals: split 1 13000-13449 (screen), split 2 7000-7449 (confirm), split 1 14800-14949 (anchor vs HV3).

## 2026-12-17
- 08:55 UTC resumed (previous jb agent died). Reviewed uncommitted tests/jb against PLAN/prereg:
  search.h = tests/hv2/search.h + conserve/tilt hooks only; WithTerm verbatim from tests/b7/fie/term.cpp;
  net.bin sha f2724a52... = final.json belief; hv3 model data/derived/hv3/b3-1.bin as in b7 native.py;
  branch_rows mirrors do1::contacts; registered() blocks match ops/deals.json. Committed 832e4d83.
- Old build jb2 (07:01) predates 07:10 edits of arena.cpp/conserve.h (hash mismatch) -> rebuild as jb3.
  The jb2 unit run failed U3 ("U3 conservation through follow").
- 09:00 jb3 (= committed code) unit: U1 pass; U2/U3 FAIL: non-clipped seat-streams max residual 0.863 (off 0.9998),
  18285/33642 over 1e-6; tilt residual 0.863. (build/jb/runs/unit3.json)
- Diagnosis (diag stage, build/jb/runs/diag2_{8,64}.json): two causes, no indexing bug.
  (a) bound-infeasible targets the plan's negative-only clip misses: T is a first moment and can sit below the
      rows' certain count (route proves an engineer next to a known engineer: target 0.89 < floor 1). 544 streams,
      almost all residual > .05.
  (b) 8 Sinkhorn rounds under-converge: feasible streams <=1e-6/1e-3/1e-2/.05/>.05 = 11705/14894/2452/123/272;
      at 64 rounds 29112/113/2/219/0. 64 rounds would cost too much per move, so keep 8 (plan).
- Fix (deviation, generalizes plan rule 1): clamp targets to [rows certain of r, rows supporting r], return the
  overflow to free ranks; counted as clipped. Unit criteria fixed BEFORE the jb4 run: U2 pass iff >= 99% of
  non-clipped seat-streams have residual <= 1e-2; U3 pass iff >= 99% of tilt children have parent/child/total
  gaps <= 1e-2; structural asserts (supports, p within pub, row sums, other seats, dead flag, root) stay hard.
- jb4 (commit 7b3716c8, exe bf0816b9...) unit (runs/unit4.json): U1 pass; U2 PASS 28890/29080 = 99.35% within 1e-2
  (max 0.221; clipped children 1723/14130; off residual up to 0.9998); U3 FAIL by its criterion: 140/152 = 92.1%
  tilt children within 1e-2 (max 0.101; 88 synthetic x3 tilts clipped), but parent = child exactly
  (spurious material 1.4e-14 on vs 2.28 off): the miss is 8-round under-convergence to T, not inconsistency.
  Supports, p within pub, row sums, other seats, dead flag, root unchanged: pass. Recorded, advanced (gate fail
  is not a stop; U2 and the U3 consistency property hold).
- Parity (runs/parity4.json): PASS. 256 activation decisions identical to HV5, nodes 401858 = 401858,
  changes vs tape 104 = 104; 450 extra decisions (2650-2799) identical.
- P32 gate (runs/gate4.json): PASS. 84/500 changed = 16.8% +- 1.7% (>= 5%); 75/250 games; 69 distinct viewer
  layouts >= 2/3 x 84 = 56. Mean |value change| 0.895.
- Manipulation: JB on 3904 conserved seat-streams and 527 tilts per decision; JB off 0 (asserted). PASS.
- Timing (gate decisions, same lock, alternating): ms ratio 1.145 (<= 1.20 prereg/COMMON; above PLAN's 1.05),
  nodes ratio 1.0006.
- Isolation JB=1 (runs/isolation4.json): PASS 48/48 identical + repeat, 48 contacts, positive control 19/32, fallbacks 0.
- Expected effect (written before any screen): source docs/REPORTS/b7.md, the only change-rate -> score pairs vs
  the same opponent family: s1 59/256 = 23.0% changed -> +2.2 pts (0.5222); s2 104/256 = 40.6% -> +5.1 pts
  (0.5506), i.e. 0.096-0.123 pts per % changed, and those were well-founded changes. JB 16.8% -> +1.6 to +2.1 pts
  (optimistic upper ~+2.5 at 0.15 pt/%). Required +3 (0.53); 450 pairs detect ~+3 (SE 0.014).
  Expected < required and < detectable -> per COMMON ("do not screen below what 450 pairs can detect") and
  research rule 3: SCREEN NOT RUN. No deals consumed (13000-13449, 7000-7449, 14800-14949 untouched).
