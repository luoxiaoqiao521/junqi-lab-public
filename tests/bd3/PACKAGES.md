# BD3 belief packages

## D1 interface

Include `tests/bd3/package.h` for B. For L also add `tests/bd3` and the
controller-provisioned local `data/derived/bd3` directory to the include
path, and include `weights.h`. The generated arrays are local only. Both
arms use C++17 and require no Python or LightGBM at play time.

```cpp
bd3::History history(initial_view);
// For each completed public move, using the same viewer throughout:
history.advance(before, after, move, public_outcome, rules);
// false selects double-open. Use true for four-dark.
bd3::BeliefPackage b{prior, rules, false, nullptr};
bd3::BeliefPackage l{prior, rules, false, &bd3::weights::learned};
auto forecast = l.predict(view, history, announced_contact);
```

Keep the rules and prior alive for both packages. The input prefix starts at
ply zero. The final public event is a proposed or announced collision by
the seat to move, **before** observing its result. Do not advance history
for that contact until its result is public. Its endpoints and route evidence
are features of all three heads. The packages do not invent an attack for
a quiet position. A hypothetical contact uses a separate history copy.

- `ranks[node][rank]` follows `jq::Rank`. Empty nodes have zero mass, visible
  pieces are certain. In four-dark each partner piece is modeled separately
  from both enemy seats. A double-open partner is visible.
- `outcome` uses BD1 order (win, loss, both removed, mine, bomb, flag).
  A bomb encounter takes precedence over mine or flag. B combines joint
  seat marginals with the existing combat resolver. L predicts the six-way
  head separately.
- `left[seat]` gives P(flag in HQ 0), with complement for HQ 1. It is
  exactly zero or one for a visible or revealed flag, and −1 for an absent
  seat. The learned HQ head is separate from rank marginals. There is no
  cache or sampling.

B uses the public seat inventory and the layout prior. L applies the BD2
trees, temperatures, stock projection, group calibration, a second projection
and finally the same mixture on all heads. The B weight is
**0.5467381402038765**. It was fitted on 209,162 predictions from 300
four-dark practice games (848 certain endpoints included). These games
are an in-sample transfer diagnostic. Reserve their seeds from D1.

For D1, construct the same family-held-out `OpeningPrior` for both arms
**before** play and record its fingerprint. BD3's measurement prior excludes
overlap with the archival panel only. The BD2 trees were trained against
that fixed margin. A D1-specific prior changes the input distribution and
both fingerprints. No D1 data or match results were used here.

### Frozen measurement identities

| Item | SHA-256 |
| --- | --- |
| B | `456ca4e99206c8c437a149b6fc07f20c84a8df0bec15147173cc3f6a175133a1` |
| L | `87d03089cc08353af8b33fb0b9ca6a2d898509ae4c8b5691793d10156192a9ab` |
| BD2 library prior | `3167c534ce44af2cec4f4d0210b3811fec0ad066d955521dcf347f0a2b7fc4f1` |
| Local weights.h | `f15b14626fe08d0623fe50f47618a48cd7480facc7a9e7c764701638b358299b` |
| Local maps.json | `7531878879fe3ed5fb1179fc8cfdcc9af189c125f3b6cb598124c023b853d7fe` |
| Local freeze.json | `8394b8672bbdf94da0e7da54e500bf1df8cfcd03972312af0534453b9629120f` |

`native_check.package_hashes` defines the code and prior digest for B,
then incorporates the generated weights digest for L. Rule and observation
fingerprints are recorded separately. A different rule profile requires
separate validation.

## Original pilot protocol

Reuse BD2's frozen full trees, first-stage temperatures and fixed library prior.
Verify the seal and the BD2 source digest (LF line endings), reproduce its
population and split, then use **only** its former pilot fold for development.
The full model never trained or fitted a temperature on these games. They were
previously scored by the smaller BD2 pilot model. Split the linked components
in seeded order, taking the first exact subset of 50 games per mode for fitting
and the other 50 per mode for validation. No proxy token or layout family may
span the halves. Count high-confidence enemy bomb endpoints after BD2's
projection in both halves before fitting.

Use the BD1 endpoints, heads and strict >0.7 confidence boundary. At each head
separate the low band, the high band and (where applicable) high bomb and high
flag calls. Keep the two modes separate when the development double-open bomb
group has at least 50 events. Fit only on contacts for rank, and exclude partners
from fitting and pooled scoring. Preserve certain predictions and zero support.
Compare a temperature on the top-vs-rest log odds (binary log loss) with
increasing isotonic regression on the same scores. Select isotonic only for
more than 0.005 lower ten-bin ECE on held-out predictions within the fitting
half (five folds by game, seeded order modulo five). Refit the chosen map on
that half. Rescale other probabilities proportionally and reapply BD2 stock
projection. Missing groups keep their original probabilities.

Fit one pooled shrinkage coefficient on the same 300 four-dark practice games
as BD2, seeds 62026001 through 62026300. Minimize log loss of
`(1 - alpha) calibrated + alpha B` by BD2's derivative bisection. No D1
evaluation game enters this fit. The pilot uses the fitted mixture on the
validation half. Also measure the unshrunk result to distinguish calibration
from changes in the number of calls above 0.7.

Use paired game bootstrap with 2,000 draws, seed 20261214, stratified by mode
and retaining all viewers of each game. For the forecast draw 250 dark and
60 double-open games with replacement from the validation halves. Use
percentile 95% intervals. The pilot is clear only when the projected pooled
enemy bomb identity ECE interval of the mixture lies strictly on one side of
0.01. Empty groups are unmeasured. Stop on an inconclusive pilot. No test
scoring or package freeze precedes this decision.

Report the binary left-HQ Brier before reveal by completed plies (0–30,
31–80, 81+) and by adjacency. Classify the announced contact as next to
the left, right, both or neither HQ according to whether either endpoint is
one grid edge away, using BD2's two public flank distance pairs.

## Controller ruling after the pilot

On validation, the high-confidence group fell from 217 calibrated calls
to two shrunk calls from one dark game, with none in double-open. Of 2,000
validation resamples 744 were empty. The nominal projected interval
[0.24240, 0.24240] repeats one game's score and cannot estimate game-to-game
variation. The raw pilot report and its mechanical `clear` bit are preserved.

The controller designated the calibrated **unshrunk** high-confidence
enemy bomb ECE as the decidable item. Its pilot interval was [0.01790,
0.09676], projected [0.02228, 0.06598]. Report the formal interval against
0.01. For shrunk L report only coverage above 0.7, with ECE unavailable,
and measure binary bomb ECE and log loss across **all** probabilities.
Known enemy flags count as correct zero-probability bomb calls. Also report
the pooled multiclass top-label ECE and log loss. Refit on all 200 development
games, then freeze before either formal score. The original BD2 gate stands.

The local entry point is `python tools/cpu_lock.py -- python tests/verify/bd3-belief-package.py`.
Default verification reruns synthetic isolation, reveal, repeatability and
cross-language fixtures and verifies saved evidence without scoring either
panel. The historical stage order was `preflight`, `pilot`, controller ruling,
`freeze`, `transfer`, `full`. The pilot is pinned to its original aggregate
receipt. Exclusive markers guard both scored panels. The formal archival
evaluation is BD2's second test use. No learned coefficients are chosen on it.

## Formal observations at fa03822

Intervals below are game-clustered 95% percentiles. Loss is in nats per
prediction. The same formal panel reproduces BD2's 0.08853 high-confidence
enemy bomb ECE on 577 predictions. Recalibration changes group membership.
The pooled unshrunk estimate is **above the 0.01 target**. In double-open
the mean unshrunk probability was 0.78003 and the frequency was 0.94891.
On practice games the direction reverses (0.86186 versus 0.50448).

| Panel | Unshrunk calls / games contributing | Unshrunk high bomb ECE | Shrunk calls / games contributing |
| --- | ---: | --- | ---: |
| Dark, 250 games | 504 / 182 | 0.01699 [0.00857, 0.05429] | 31 / 17 |
| Double-open, 60 games | 137 / 43 | 0.16887 [0.11602, 0.21583] | 6 / 3 |
| Archival pooled | 641 / 225 | 0.03697 [0.01832, 0.06407] | 37 / 20 |
| Practice, 300 games | 446 / 185 | 0.35738 [0.30352, 0.41536] | 49 / 23 |

Shrunk high-confidence ECE is not estimable under the pilot ruling. The
following estimates include all bins. Overall combines collision, enemy
endpoint and unrevealed enemy HQ predictions, using top-label confidence.

| Shrunk L | Predictions | ECE | Loss |
| --- | ---: | --- | --- |
| Dark bomb identity | 47,884 | 0.01766 [0.01534, 0.02006] | 0.15588 [0.15278, 0.15928] |
| Double-open bomb identity | 11,816 | 0.01801 [0.01363, 0.02298] | 0.15708 [0.15122, 0.16289] |
| Pooled bomb identity | 59,700 | 0.01712 [0.01527, 0.01923] | 0.15612 [0.15343, 0.15910] |
| Practice bomb identity | 62,388 | 0.01933 [0.01785, 0.02110] | 0.12785 [0.12541, 0.13041] |
| Archival overall | 177,458 | 0.02826 [0.02129, 0.03578] | 1.03632 [1.02906, 1.04392] |
| Practice overall | 209,162 | 0.04360 [0.03664, 0.05042] | 0.95853 [0.95096, 0.96573] |

### Pre-reveal L headquarters Brier

| Group | Archival n | Archival Brier | Practice n | Practice Brier |
| --- | ---: | --- | ---: | --- |
| Plies 0–30 | 20,002 | 0.24971 [0.24925, 0.25016] | 34,354 | 0.25074 [0.24977, 0.25175] |
| Plies 31–80 | 21,970 | 0.24566 [0.24352, 0.24766] | 27,276 | 0.22345 [0.21887, 0.22825] |
| Plies 81+ | 16,086 | 0.21449 [0.20824, 0.22046] | 22,756 | 0.15885 [0.15066, 0.16740] |
| Left only | 482 | 0.19908 [0.18310, 0.21512] | 2,208 | 0.15309 [0.14257, 0.16483] |
| NAME-021 only | 552 | 0.21467 [0.19792, 0.23194] | 1,950 | 0.12903 [0.11672, 0.14241] |
| Both | 50 | 0.13041 [0.08646, 0.18389] | 130 | 0.03464 [0.00934, 0.06242] |
| Neither | 56,974 | 0.23908 [0.23675, 0.24120] | 80,098 | 0.22135 [0.21805, 0.22486] |

Late and adjacent contacts have lower Brier on these panels. The groups
overlap in time and vary in size. These comparisons are descriptive.
The local aggregate files include the phase-by-adjacency intersections.
