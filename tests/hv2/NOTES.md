# HV2 working notes

Generation 1: HV1 search and beliefs unchanged; leaf evaluation = HV1 evaluation + k·(g(them) − g(us)),
g = learned discounted flag-loss risk (γ = 0.93) from observation-only features of the searched belief Position.

## Consultation (Gemini, agent-cast plan, 2026-12-14)

Adopted: smooth discounted target instead of a hard horizon; scale calibrated on fitting data by a win
logistic (λ_cal = β_risk / β_hand) before any development game; development screens only multiples of
λ_cal; HV2 self-play data only (640 weaker-teacher games excluded); offline gate before any match.
Not adopted now: auxiliary multi-head network and TD targets (one component per generation); root
exploration noise in self-play. Deferred to generation 2 if this fails: a learned reply/leader prior,
Gemini's strongest objection (width≈2 leaders may never reach the dangerous lines).
Model form (MLP vs trees): decided by out-of-fold loss below, not in advance.

## Preregistered before fitting (written while generation ran, no fit seen)

- Data: HV1 self-play, split 0, indices 2000–2499 per mode (g1). Folds: 5, grouped by game.
- Offline gate per mode: λ_cal > 0 and the risk term lowers out-of-fold win cross-entropy by at least
  0.5% overall or at least 2% on positions within ~30 plies of an own flag loss. Otherwise no match is
  played for that mode; next step is generation 2 (leader prior), not retuning features.
- Model kind per mode: lower out-of-fold risk cross-entropy among {gbdt, mlp}.
- Development (split 1, deals 0–63, both team assignments): k ∈ {0.5, 1.0, 1.5} × λ_cal. Pick the highest
  pair score; ties go to the smaller k. Held-out test only if the best development score ≥ 0.52.
- Held-out test: as in the ticket (split 2, deals from 2000, GSPRT 0/+60, α=β=0.05, looks every 8, cap 200).

## Checks so far

- k=0 parity with frozen HV1: 240/240 identical choices (double-open smoke model).
- Isolation with the learned term active: all cases identical (double-open; trees and MLP smoke models).

## Generation 1 data and offline gate

- Double-open: 500 HV1 self-play games (split 0, 2000–2499) in 849 s on 10 workers; 147,850 rows
  (side to move at every ply, both perspectives). Out-of-fold risk cross-entropy: trees 0.20656, MLP 0.20770,
  constant 0.26595. Win cross-entropy with HV1 evaluation alone 0.52509, plus risk term 0.52196 (−0.60%);
  within ~30 plies of an own flag loss −0.08%. λ_cal = 39.90 (trees). Gate: passes on the overall criterion
  (0.60% ≥ 0.5%), narrowly; the near-loss gain is small. Kind: trees. Development k (centi): 1995, 3990, 5986.
- Four-dark: 500 games in 1,107 s; 142,358 rows. Out-of-fold risk cross-entropy: trees 0.21063, MLP 0.21318,
  constant 0.27575. Win cross-entropy 0.52641 → 0.52004 with the risk term (−1.21%); near own flag loss −0.34%.
  λ_cal = 60.44 (trees). Gate passes. Kind: trees. Development k (centi): 3022, 6044, 9066.
- Isolation with the real models: 36/36 cases per mode, each with a collision prefix; k=0 parity 240 (double-open)
  and 225 (four-dark) identical choices.
- Speed: the first development run measured 164 vs 94 ms per move (under contention). both_features() now builds
  each side once per leaf; equality with the earlier binary is checked by replaying development deals.

## Development and held-out results (generation 1)

- Double-open development (64 deals each): k 0.5λ 0.5625, 1.0λ 0.4961, 1.5λ 0.5078 → k=19.95 frozen.
  Held-out (split 2 from 2000): H0 accepted at 144 deals, LLR −3.256; score 0.5226 (+15.7 Elo), W/D/L 134/33/121;
  144.0 vs 90.7 ms per move (1.59×, flagged).
- Four-dark development: 0.5λ 0.5234, 1.0λ 0.4648, 1.5λ 0.5000 → k=30.22 frozen.
- In both modes a stronger term did worse: the search exploits or amplifies the learned term's noise.

## Diagnosis after the double-open verdict (truth used for diagnosis only)

- Flag-loss autopsy on the 1,000 HV1 self-play games: only 9% (59/661, double-open) and 7% (44/659, four-dark)
  of flag captures were preventable at the losing team's last decision; 63–68% had the capturing piece within
  two steps of the HQ for 2–4 of the losing team's decisions. Losses are decided several decisions earlier.
- Oracle headroom (development deals 100–131): HV1 searching with true identities against HV1 scores 96.1%
  (60/3/1, ≈+556) double-open and 98.4% (63/0/1, ≈+720) four-dark, at 18–26 ms per move. Belief accuracy,
  not leaf evaluation, is the binding limit. Generation 2 should target beliefs, measured first offline
  (log-loss of true ranks under the root belief on held-out families), then in games.
