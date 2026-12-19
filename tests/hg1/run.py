"""HG1 local census and strict, mover-only policy rows. Run under cpu_lock with python -I -B."""
from collections import Counter, defaultdict
from hashlib import file_digest, sha256
from io import BytesIO
from itertools import batched
import json
from pathlib import Path
import shutil
from struct import Struct
import subprocess
import sys
from tempfile import NamedTemporaryFile
from time import perf_counter

if not sys.flags.isolated:
    raise SystemExit("Use python -I -B")
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
MAIN = Path("D:/junqi-lab")
OUT = MAIN / "data/derived/human"
BUILD = ROOT / "build/hg1"
EXE = BUILD / "replay.exe"
ROW = Struct("<16sHHBB129b129bBB")
PARSE_REASONS = frozenset("""
    signature four_complete_layouts event_length seat_codes event_type coordinate
    envelope move_count rank_code starting_population table_version table_layout
    table_actions duplicate_structural_field snapshot_layout qq_layout unknown_structure
""".split())
sys.path.insert(0, str(ROOT / "tools"))
import chain_h_intake as intake
import chain_h_sources as sources
from c3_human_layout_prior import peak_memory
from chain_h_formats import classify
from fast_check import CORE, FLAGS, compiler_env


def build():
    BUILD.mkdir(parents=True, exist_ok=True)
    env = {k.upper(): v for k, v in compiler_env().items()}
    compiler = shutil.which("cl.exe", path=env["PATH"])
    subprocess.run([compiler, *FLAGS, "/O2", "/MT", "/MP5", f"/I{ROOT/'core'}",
                    *CORE, HERE / "replay.cpp", f"/Fe:{EXE}"],
                   cwd=BUILD, check=True, env=env, timeout=180)
    subprocess.run([EXE, "--fixtures"], cwd=ROOT, check=True, timeout=30)


def records(account):
    buckets = {}
    for index, local in enumerate(sources.ROOTS):
        root = MAIN / local.relative_to(ROOT)
        if not root.is_dir():
            account["missing_roots"] += 1
            continue
        if root.resolve() != root or sources.linked(root):
            raise ValueError("redirected input")
        account["roots"] += 1
        yield from sources.walk_root(root, index, buckets, account)


def census():
    account, files, copies, unique = Counter(), defaultdict(Counter), Counter(), {}
    file_hints = defaultdict(Counter)
    for src in records(account):
        totals = files[src.extension[1:]]
        totals["files"] += 1
        totals["packed" if src.packed else "loose"] += 1
        label = next(iter(src.mode)) if len(src.mode) == 1 else "conflict" if src.mode else "unknown"
        file_hints[src.extension[1:]][label] += 1
        if not src.raw or len(src.raw) > sources.LIMIT:
            totals["size_or_read_failure"] += 1
            continue
        digest = sha256(src.raw).digest()
        if digest not in unique:
            try:
                parsed = classify(src.raw, src.extension, src.companion)
                unique[digest] = intake.candidate(parsed, src, len(unique)+1)
            except (ValueError, KeyError) as exc:
                unique[digest] = str(exc) if str(exc) in PARSE_REASONS else "other"
        item = unique[digest]
        if isinstance(item, str):
            totals["unparsed"] += 1
            totals["rejected_"+item] += 1
            continue
        if item.format != src.extension[1:]:
            raise ValueError("extension disagrees with structure")
        totals[item.shape] += 1
        totals["byte_unique_recognized"] += not copies[item.seq]
        copies[item.seq] += 1
        item.add_source(src)
    if not account["roots"] or any(account[k] for k in account.keys()-{"roots", "missing_roots"}):
        raise ValueError("incomplete scan")
    items = [x for x in unique.values() if not isinstance(x, str)]
    groups = list(intake.groups(items))
    return groups, copies, dict(files=files, containers=account, file_hints=file_hints)


def replay(batch):
    items = [item for group in batch for item in group]
    payload = "".join(item.wire+"\n" for item in items).encode("ascii")
    run = subprocess.run([EXE, "--pipe"], input=payload, capture_output=True, timeout=90, cwd=ROOT)
    if run.returncode:
        raise ValueError("native replay failed")
    stream, replies = BytesIO(run.stdout), {}
    for item in items:
        seq, status, archive, count = stream.readline(80).decode("ascii").split()
        n = int(count)
        if (int(seq) != item.seq or item.seq in replies or archive not in ("0", "1")
                or not status.replace("_", "").isalpha() or not 0 <= n <= sources.LIMIT//10
                or (status == "legal") != bool(n)):
            raise ValueError("invalid reply")
        data = stream.read(n*(ROW.size-16))
        if len(data) != n*(ROW.size-16):
            raise ValueError("truncated packet")
        replies[item.seq] = (status, int(archive), data)
    if stream.read(1):
        raise ValueError("unaccounted response")
    return replies


def write_game(output, game_id, data):
    size = ROW.size-16
    for i in range(0, len(data), size):
        output.write(game_id)
        output.write(data[i:i+size])
    return len(data)//size


def convert(output, groups, copies, stats):
    by_format, by_mode = defaultdict(Counter), defaultdict(Counter)
    modes, rejected, seen = defaultdict(Counter), defaultdict(Counter), set()
    playable = []
    for group in groups:
        item = group[0]
        modes[item.format][intake.mode(group)] += 1
        if item.trajectory:
            playable.append(group)
        else:
            by_format[item.format]["unmapped_actions"] += 1
    for batch in batched(playable, 128):
        answers = replay(batch)
        for group in batch:
            # Audit every variant. Use a complete copy only, never splice records.
            chosen = max(group, key=lambda x: (answers[x.seq][0] == "legal", answers[x.seq][1],
                                               x.format == "jgs", x.wire.split(" ", 2)[2]))
            fmt = chosen.format
            counts = by_format[fmt]
            mode = by_mode[intake.mode(group)]
            counts["trajectories"] += 1
            mode["trajectories"] += 1
            for item in group:
                legal = answers[item.seq][0] == "legal"
                by_format[item.format]["byte_unique_legal"] += legal
                by_format[item.format]["files_legal"] += copies[item.seq] * legal
            if fmt == "jgs":
                counts["archive_end"] += any(answers[x.seq][1] for x in group)
            status, _, data = answers[chosen.seq]
            if status != "legal":
                rejected[fmt][status] += 1
                continue
            game_id = sha256(b"HG1/v1\0"+bytes.fromhex(chosen.trajectory)).digest()[:16]
            if game_id in seen:
                raise ValueError("duplicate game")
            seen.add(game_id)
            rows = write_game(output, game_id, data)
            for counter in (counts, mode):
                counter.update(legal=1, rows=rows)
    stats.update(replay=by_format, weak_labels=modes, by_mode=by_mode, first_exclusion=rejected,
                 games=len(seen), rows=sum(t["rows"] for t in by_format.values()))
    if not seen or sum(x.total() for x in rejected.values())+len(seen) != len(playable):
        raise ValueError("incomplete census")


def digest(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def program_hashes():
    # Normalize Git worktree line endings for cross-checkout verification.
    return {p.name: sha256(p.read_text(encoding="utf-8").encode()).hexdigest()
            for p in (HERE/"engine.h", HERE/"fixtures.h", HERE/"replay.cpp", Path(__file__))}


def validate(path, stats):
    """Independently walk the emitted rows. Count only contiguous, zero-based games."""
    ids, current, rows, expected = set(), None, 0, 0
    with path.open("rb") as f:
        while block := f.read(4096 * ROW.size):
            for game, ply, quiet, viewer, flags, *rest in ROW.iter_unpack(block):
                if game != current:
                    if game in ids:
                        raise ValueError("noncontiguous game")
                    ids.add(game)
                    current, expected = game, 0
                seats, ranks, origin, target = rest[:129], rest[129:258], rest[-2], rest[-1]
                if (ply != expected or quiet > ply or viewer >= 4 or flags >= 16
                        or origin >= 129 or target >= 129 or seats[origin] != viewer):
                    raise ValueError("malformed position")
                for seat, rank in zip(seats, ranks, strict=True):
                    if not -1 <= seat < 4 or not -1 <= rank < 12 or (seat == viewer and rank == -1):
                        raise ValueError("rank range")
                    if seat != viewer and rank != -1 and not (seat >= 0 and rank == 0 and flags & (1 << seat)):
                        raise ValueError("hidden identity")
                rows += 1
                expected += 1
    if (len(ids), rows) != (stats["games"], stats["rows"]):
        raise ValueError("row accounting")


def run(action):
    started = perf_counter()
    if OUT.resolve() != OUT:
        raise ValueError("redirected destination")
    OUT.mkdir(parents=True, exist_ok=True)
    rows, summary = OUT / "positions.bin", OUT / "summary.json"
    if any(sources.linked(p) for p in (rows, summary)):
        raise ValueError("redirected files")
    groups, copies, stats = census()
    with NamedTemporaryFile(dir=OUT, delete_on_close=False) as temp:
        candidate = Path(temp.name)
        convert(temp, groups, copies, stats)
        temp.close()
        validate(candidate, stats)
        stats.update(schema="HG1/v1", record=ROW.format, bytes=candidate.stat().st_size,
                     positions_sha256=digest(candidate), rules_sha256=digest(ROOT/"config/ruleset-selfplay-cw-v2.json"),
                     observation_sha256=digest(ROOT/"config/observation-reveal.json"),
                     converter_sha256=program_hashes())
        if action == "--verify":
            if stats != json.loads(summary.read_bytes()) or digest(rows) != stats["positions_sha256"]:
                raise ValueError("reproduction differs")
        elif action == "--write":
            if rows.exists() or summary.exists():
                raise FileExistsError("preserve existing dataset")
            with NamedTemporaryFile(dir=OUT, delete_on_close=False) as meta:
                meta.write((json.dumps(stats, sort_keys=True, indent=2)+"\n").encode("ascii"))
                meta.close()
                candidate.rename(rows)
                Path(meta.name).rename(summary)
    print(json.dumps(dict(**stats, action=action, seconds=round(perf_counter()-started, 3),
                          peak_python_bytes=peak_memory()), sort_keys=True))


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--write"], ["--verify"], ["--fixtures"]):
        raise SystemExit("Use no option for audit, --write, --verify or --fixtures")
    build()
    if sys.argv[1:] != ["--fixtures"]:
        try:
            run(sys.argv[1] if len(sys.argv) > 1 else "audit")
        except Exception as exc:
            # In particular, never print an OS error with a path or a parser payload.
            raise SystemExit(f"HG1 failed ({type(exc).__name__})") from None
