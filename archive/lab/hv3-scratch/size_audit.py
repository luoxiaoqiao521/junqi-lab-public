"""Codebase audit (aggregates only): tracked size by top-level area and kind, and the transitive
#include closure of the two champions (HV1 double-open, HV3 four-dark) plus the core rules."""
import re
import subprocess
from collections import defaultdict
from pathlib import Path

ROOT = Path("D:/junqi-lab")
files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\n")
files = [f for f in files if f]
CODE = {".h", ".hpp", ".cpp", ".cc", ".py", ".ps1", ".js", ".ts", ".html", ".css"}


def lines(p):
    try:
        return sum(1 for _ in open(ROOT / p, encoding="utf-8", errors="ignore"))
    except OSError:
        return 0


def area(f):
    parts = f.split("/")
    if parts[0] == "tests" and len(parts) > 2:
        return "tests/" + parts[1]
    return parts[0]


by_area = defaultdict(lambda: [0, 0, 0])  # files, code lines, total bytes
kind = defaultdict(lambda: [0, 0])
for f in files:
    p = ROOT / f
    size = p.stat().st_size if p.exists() else 0
    ext = p.suffix.lower()
    n = lines(f) if ext in CODE or ext in {".md", ".json", ".jsonl", ".txt"} else 0
    a = by_area[area(f)]
    a[0] += 1; a[2] += size
    if ext in CODE:
        a[1] += n
    k = "code" if ext in CODE else ("docs" if ext == ".md" else ("data/config" if ext in {".json", ".jsonl", ".txt", ".csv"} else "other"))
    kind[k][0] += size; kind[k][1] += n

INC = re.compile(r'#include\s+"([^"]+)"')


def closure(entries):
    seen, stack = set(), [ROOT / e for e in entries]
    while stack:
        p = stack.pop().resolve()
        if p in seen or not p.exists():
            continue
        seen.add(p)
        for m in INC.finditer(p.read_text(encoding="utf-8", errors="ignore")):
            q = (p.parent / m.group(1))
            if not q.exists():
                q = ROOT / "core" / m.group(1)
            stack.append(q)
    return seen


core_cpp = [f"core/{x}" for x in ("board.cpp", "rules.cpp", "state.cpp", "layout.cpp")]
champ = closure(["tests/hv3/arena.cpp", "tests/hv1/frozen.h"] + core_cpp)
champ_rel = sorted(str(p.relative_to(ROOT)).replace("\\", "/") for p in champ)
champ_lines = sum(lines(x) for x in champ_rel)
code_total = sum(v[1] for v in by_area.values())
cpp_total = sum(lines(f) for f in files if Path(f).suffix in {".h", ".cpp"})
print(f"tracked files {len(files)}, bytes {sum(v[2] for v in by_area.values())/1e6:.1f} MB")
for k, (b, n) in sorted(kind.items(), key=lambda x: -x[1][0]):
    print(f"  kind {k:12s} {b/1e6:6.2f} MB  {n:7d} lines")
print(f"code lines total {code_total}; C++ lines {cpp_total}")
print(f"champion include closure: {len(champ_rel)} files, {champ_lines} lines = {champ_lines/cpp_total:.1%} of C++")
dirs = defaultdict(int)
for x in champ_rel:
    dirs["/".join(x.split("/")[:2]) if x.startswith("tests/") else x.split("/")[0]] += lines(x)
print("  closure by area:", dict(sorted(dirs.items(), key=lambda kv: -kv[1])))
print("largest areas by code lines:")
for a, (n_files, n_code, size) in sorted(by_area.items(), key=lambda kv: -kv[1][1])[:22]:
    print(f"  {a:28s} files {n_files:4d} code lines {n_code:7d} bytes {size/1e6:6.2f} MB")
