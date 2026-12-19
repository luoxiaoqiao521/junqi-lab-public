# Search findings

## Current best values
| Item | Value | Evidence |
|---|---|---|
| Speed | DJ search on the GPU with rocBLAS + bf16: 0.5-0.95 s per search (shared GPU) | a5 probe 2026-12-19 |
| Play | greedy (no search) | no search setting has shown a gain yet |

## Tried and failed, and why
- A5 position probe (HV14, uniform rule-sampled worlds, scored by net-greedy continuation on true layouts): changed moves scored worse (4x16 -0.37+-0.10; 8x8 -0.17+-0.08). No positive control, and the scoring favours the net's own move, so this does NOT close search.
- scr1 (30-pair whole-game match on CPU): too slow (>15 min per pair) and too small to resolve; stopped.

## Open questions
- True-world search as positive control: does search help with perfect worlds? If yes, belief quality is the bottleneck (try DJ belief v4).
