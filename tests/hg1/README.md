# HG1 local policy rows

Run from this worktree in PowerShell with Python 3.12 and the existing MSVC toolchain.
The default run audits the full census and validates a temporary export. `--fixtures`
only runs synthetic checks. `--write` creates the data once, and `--verify` rebuilds
the rows from the sources and compares both the summary and the digest on disk.

```powershell
$py = (Get-Command python).Source
$run = (Resolve-Path tests/hg1/run.py).Path
python D:/junqi-lab/tools/cpu_lock.py -- $py -I -B -X utf8 $run --write
python D:/junqi-lab/tools/cpu_lock.py -- $py -I -B -X utf8 $run --verify
```

## Denominators

The H1 reader scans its four local roots under the main checkout, including bounded
ZIP and RAR members. File counts include copies. Each byte-distinct, decoded JGS
and JQH goes through native replay. The final game counts collapse identical
deployments and move paths under the H1 rotations and reflections. A complete
copy can represent a group. No partial copies are joined. JQR has no verified
action decoder and is counted separately. JQG alignment, layouts and companion
records contribute only to the inventory.

Mode labels use H1 directory hints. A four-seat deployment does not establish
which ranks were visible in the room. All exports use the conservative
`OwnAndPublic` projection, even for weak double-open labels.

The replay profile is HV1's `ruleset-selfplay-cw-v2.json` with
`observation-reveal.json`. JGS has two simultaneous checks. ArchiveReview
validates recorded collisions, reveals, controls and the recorded end.
The training state advances only through `apply_checked`. It must agree on
occupancy, retirements, turn and the final result. An externally imposed draw
before a native terminal state is excluded. JQH supplies coordinates only.
Unknown controls are rejected and the last move must reach a native win or draw.
The first exclusion is counted once per trajectory. Unresolved controls and
missing ends are evidence gaps, not proof of a rules defect.

## Local files

`D:/junqi-lab/data/derived/human/summary.json` contains aggregate counts, schema
and SHA-256 digests. `positions.bin` has no header. Each record is exactly 282
bytes in Python `struct` format `<16sHHBB129b129bBB`. Fields are in native board
order. The observation is taken immediately before the recorded move.

| Offset | Type | Field |
| ---: | --- | --- |
| 0 | 16 bytes | Opaque game ID for grouping only |
| 16 | uint16 | Zero-based ply |
| 18 | uint16 | Quiet clock |
| 20 | uint8 | Viewer, also the seat to move |
| 21 | uint8 | Publicly revealed flag mask |
| 22 | int8[129] | Occupying seat, −1 for empty |
| 151 | int8[129] | Own and public ranks, −1 for unknown or empty |
| 280 | uint8[2] | Played move from and to, the policy label |

Only bytes 16–279 are model inputs. The match kind is always four seats.
Keep the ID out of the model, split by whole games at minimum, and never
combine other movers' private views into an input. Rows, IDs and all source
materials stay local. Share only aggregates.
