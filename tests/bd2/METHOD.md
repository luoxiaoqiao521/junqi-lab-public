# BD2 measurement protocol

Run each command once, in order, in the provisioned worktree. The last command validates the sealed results and runs synthetic isolation cases without rescoring the test fold. The test seal is exclusive. A failed or inconclusive pilot stops the sequence.

```powershell
python tools/cpu_lock.py -- python tests/verify/bd2-learned-belief.py --stage pilot
python tools/cpu_lock.py -- python tests/verify/bd2-learned-belief.py --stage full
python tools/cpu_lock.py -- python tests/verify/bd2-learned-belief.py --stage transfer
python tools/cpu_lock.py -- python tests/verify/bd2-learned-belief.py
```

The entry point relaunches under the training venv with Python isolation and bytecode output disabled. Only private scratch files, model weights and aggregate evidence live under `data/derived/bd2/`. Replay rows with labels cross the native boundary in process memory. They are freed after each batch. Worker count is six, with a lock budget of 1,200 seconds per command and a 1,100-second guard before the next batch.

## Freeze and split

- Reuse BD1's v2 archival adapter, complete trajectory census, weak H1 mode tags, arm definitions and common, overlap-purged library. The residual is learned on **B library** so all games use a fixed margin independent of their human source fold. A, both human-prior arms, B library and C library retain BD1's original folds for comparison only. No truth-based selection of features or model weights occurs in inference.
- Deduplicate by H1 trajectory, then link games by H1 rotation/reflection family, C3 mirror/permutation family, or a shared opaque player token. For every copy of a trajectory, hash each nonempty NUL-delimited seat name and nonzero four-byte account candidate separately with a process-only random salt. Only equality is used. These fields are grouping proxies. Aliases and collisions cannot be ruled out. No tokens enter learner inputs or output files.
- Reserve pilot (100 dark, 100 double-open), test (250, 60) and calibration (75, 20), in that order. For each mode choose the game adding the fewest new neighbours in the remaining pool, preferring the current boundary on ties, then seeded random order (20261213). Remove all conflicting neighbours before the next fold. Check every cross-fold intersection. This selects less connected players first. The estimate applies to those held-out games. Report all purges. Take the first rounded 30% of seeded training order for the pilot. Keep pilot and test disjoint. The full training pool excludes both.
- Freeze the three models, calibration temperatures and source fingerprint before opening the test fold. Reuse the same trained full models for the 300 four-dark engine games. Deal with the existing library dealer, seeds 62026001–62026300. Use the v2 live rule file and the practice proof configuration with wall-clock timeout disabled. Only the existing practice player chooses moves. The learned predictor cannot influence play.
- The engine games have no human source fold. In the fixed-width BD1 transfer export the two human-prior columns are aliases of the library-prior columns. Use B library for all transfer comparisons. Human-game tables retain distinct source-fold priors.

## Inputs and fit

Compute the four BD1 prefixes separately. Take the announced endpoints and public route restriction before consuming the outcome or reveals. For surviving pieces track origin, coordinates, move count, first move, time since moving, never-moved duration, engineer-only turns, camps, collisions and approach or retreat within two grid steps of a bounded army rank. For each HQ use arrivals, departures, adjacent blocks, threats, current neighbours, whether the occupant moved and distances to the endpoints. HQ movement is structurally constant under the current rules. Include mode, ply, quiet counter, relative seats and B probabilities.

For each attack, estimate the six BD1 outcomes, all hidden ranks and the first-HQ probability for each hidden live unrevealed flag. Fit 40 rounds of multiclass LightGBM with B log probabilities as initial scores. Retain all contact pieces and every eighth background row in each game's stream for rank fitting. Normalize each game's weight separately per head. Inference evaluates all hidden pieces. The first five row fields hold label, ply, relative seat, event tag and node or seat for scoring. Exclude all five from model inputs. Restore B's exact zero support before normalizing predictions. Only the finite training implementation substitutes −100 for a zero-probability logit.

Select one shared temperature per head from 17 logarithmically spaced values between 0.65 and 1.8 plus 1.0 by minimum mean per-game calibration loss. Use BD1's pooled targets and project all hidden rank rows before evaluating the rank objective. Use the native iterative proportional fitting routine with hard lower and upper stock limits after subtracting observed pieces. If it fails to converge, use the native supported-matching mixture and count every fallback.

For the joint diagnostic sample 64 complete assignments per seat at each contact, seed 20261215. Fill observed and removed slots under public masks. Apply the learned flag side weights to the two flag entries. Visit narrow supports first and propose by remaining stock times the row weight divided by remaining column demand. Accumulate the exact product of target/proposal ratios. Discard dead ends with zero weight. Report empty groups, effective sample size and paired binary Briers on supported enemy endpoint and pre-reveal HQ predictions. These finite-sample comparisons are diagnostics.

## Scoring and limits

Use BD1's native scoring, phases, relative-seat, partner, reveal and 10-bin confidence tables. Retain its top-label ECE and strict >0.7 subgroups. For the separate outright-loss diagnostic, add the mine class times B's conditional probability of losing given a mine. The six-way model does not identify this split by itself. Check the five old arms for exact equality with BD1 on one training game per mode, and the library margin against the reconstructed scores.

The primary pooled denominator is one collision, one enemy endpoint and each unrevealed enemy HQ per viewer. Partner and reveal subsets remain separate. Gains use 1 − learned loss / reference loss. Apply point thresholds to pooled estimates and provide two-sided 95% percentile intervals from 2,000 paired whole-game draws within mode, seed 20261214. Report per-mode and phase intervals, including the count of nonempty draws. Missing cells have no estimate. Record the bomb and flag collision groups, enemy rank groups and high-confidence HQ group separately. No approval is inferred from an empty group.

Project the pilot pooled gain over A at the planned test counts using BD1's stratified square-root deviation scaling. Continue if the projected 95% interval excludes 0.15 or lies inside [0.075, 0.225]. Report the engine-only optimum of (1 − α) learned + α B for each head and the pooled denominator by bisection on the derivative of log loss. This α is descriptive and fitted on those same games.

## Isolated dependencies

The Windows x64 Python 3.12 venv already contained NumPy 2.5.5. The wheels below were fetched from PyPI, checked against release hashes and internal RECORD digests, inspected for unsafe paths, startup hooks, entry points and binary contents in `build/venv-train/bd2-review/`, then installed offline into `build/venv-train` only. The venv is controller-provisioned and shared between worktrees. Pip's dependency check passed. Neither dependency is shipped.

| Package | Source | SHA-256 |
| --- | --- | --- |
| LightGBM 4.6.0 | [PyPI wheel](https://files.pythonhosted.org/packages/5e/23/f8b28ca248bb629b9e08f877dd2965d1994e1674a03d67cd10c5246da248/lightgbm-4.6.0-py3-none-win_amd64.whl) | `37089ee95664b6550a7189d887dbf098e3eadab03537e411f52c63c121e3ba4b` |
| SciPy 1.17.1 | [PyPI wheel](https://files.pythonhosted.org/packages/a2/84/dc08d77fbf3d87d3ee27f6a0c6dcce1de5829a64f2eae85a0ecc1f0daa73/scipy-1.17.1-cp312-cp312-win_amd64.whl) | `41b71f4a3a4cab9d366cd9065b288efc4d4f3c0b37a91a8e0947fb5bd7f31d87` |
