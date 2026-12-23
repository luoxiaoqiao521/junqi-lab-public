# Library deduction as network input (2026-12-23)

After every move a seat strikes out each library formation that no longer fits what it has seen itself, and gives the network the shorter list of possible kinds. One network look per move, network weights unchanged (n1223).

| Test (score, draw = half) | plain n1223 | with deduction |
|---|---|---|
| 8,000 fresh games, all formations from the library, opponents gen18118 / HV16 / djh1 / gen11916 | 0.580 | 0.853 (+0.273 +- 0.006) |
| 1,800 games, enemies play formations the player does not know | 0.566 | 0.451 |
| the same, library trusted at 90% certainty (`+doubt90`) | 0.566 | 0.556 |
| 1,800 games with library formations, trusted at 90% | 0.575 | 0.788 |

Limits: the opponents do not deduce. The 90% setting was picked among several on these games and is not confirmed on fresh ones. The main session's own replication is still open.

- `core.py`, `core2.py`: games with each seat's own knowledge, matching, player. `core2.py` adds the cautious modes; `core.py` is the version of the 8,000 games.
- `exam.py`, `exam2.py`, `rounds.py`, `table.py`: fast games and comparison on the same deals.
- `isolation.py`: exchanging hidden pieces must not change knowledge or answers. `domtest.py`: a true kind is never struck out.
- `doubt.py`: calibrates whether an enemy's formation is in the library.
- `learn2.py`, `ppo.py`, `guess.py`: training experiments, no proven gain yet.

Needs the DeepJunqi fork, network weights and formation files, which are not in this repository. Paths are those of the development machine.
