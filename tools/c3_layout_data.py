"""Read and count private local archives without emitting record identifiers."""

from collections import Counter, defaultdict
from ctypes import CDLL, POINTER, c_char_p, c_int, c_int8, c_uint, c_uint8
from pathlib import Path
import subprocess
from tempfile import mkdtemp

from audit_qq_archive import LIMIT, ROOT, decode
from fast_check import VCVARS as VC

SLOTS, RANKS = 25, 12
OUTPUT = ROOT / "data/derived/c3-human-layout-prior"
SCANNED_REASONS = {"signature", "four_complete_layouts", "event_length", "seat_codes"}


def build_native():
    folder = ROOT / "build/c3-human-layout-prior"
    folder.mkdir(parents=True, exist_ok=True)
    work = Path(mkdtemp(prefix="native-",dir=folder))
    sources = ("core/board.cpp", "core/layout.cpp", "core/rules.cpp", "core/state.cpp", "tests/c3_layout_native.cpp")
    inputs = " ".join(f'"{ROOT / src}"' for src in sources)
    command = (f'call "{VC}" >nul && cl /nologo /std:c++17 /EHsc /W4 /WX /O2 /MT /utf-8 /LD '
               f'{inputs} /Fe:c3_layout_native.dll')
    subprocess.run(f'cmd.exe /d /s /c "{command}"', cwd=work, check=True, timeout=120)
    return work / "c3_layout_native.dll"


class Native:
    def __init__(self, path):
        self.dll = CDLL(str(path))
        self.dll.c3_configure.argtypes = (c_char_p,)
        self.dll.c3_inspect.argtypes = (c_char_p, c_int, POINTER(c_int8))
        self.dll.c3_mirror.argtypes = (POINTER(c_uint8),)
        self.dll.c3_query.argtypes = (POINTER(c_int8), POINTER(c_uint), POINTER(c_int))
        if self.dll.c3_configure((ROOT/"config/ruleset.json").read_bytes()) != 1:
            raise RuntimeError("C3 native configuration failed")
        mirror = (c_uint8*SLOTS)(*[255]*SLOTS)
        if self.dll.c3_mirror(mirror) != SLOTS or set(mirror) != set(range(SLOTS)):
            raise RuntimeError("invalid native mirror mapping")
        self.mirror = tuple(mirror)
        if any(self.mirror[b] != a for a, b in enumerate(self.mirror)):
            raise RuntimeError("native mirror is not an involution")
        self._labels = (c_int8*(4*SLOTS))()
        self._masks = (c_uint*SLOTS)()
        self._stock = (c_int*RANKS)()

    def inspect(self, raw):
        status = self.dll.c3_inspect(raw, len(raw), self._labels)
        if status not in (1, 2, 3, 4):
            raise RuntimeError("unexpected C3 native response")
        layouts = tuple(bytes(self._labels[s:s+SLOTS]) for s in range(0,4*SLOTS,SLOTS)) if status < 3 else ()
        return status, layouts

    def query(self, visible):
        ranks = (c_int8*SLOTS)(*visible)
        if self.dll.c3_query(ranks, self._masks, self._stock) != 1:
            raise ValueError("native public opening has no feasible inventory")
        return tuple(self._masks), tuple(self._stock)


def reflected(row, mirror):
    return bytes(row[i] for i in mirror)


def template_key(row, mirror):
    return min(row, reflected(row, mirror))


def rotated(table):
    return min(table[i:]+table[:i] for i in range(4))


def family_key(table, mirror):
    return min(tuple(sorted(table)), tuple(sorted(reflected(row, mirror) for row in table)))


def walk_sources(roots):
    key_to_bucket = {}
    for number, root in enumerate(roots):
        if not root.is_dir() or root.is_symlink() or root.is_junction():
            raise ValueError("configured input root unavailable")

        def walk_failed(_error):
            raise OSError("input enumeration incomplete")

        for folder, dirs, names in root.walk(on_error=walk_failed):
            dirs[:]=sorted(name for name in dirs if not (folder/name).is_junction()
                           and not (folder/name).is_symlink())
            local = folder.relative_to(root).parts[:1]
            for filename in sorted(names):
                if Path(filename).suffix.lower() != ".jgs":
                    continue
                key = number, local
                if key not in key_to_bucket:
                    key_to_bucket[key] = f"src-{len(key_to_bucket)+1:02d}"
                yield folder/filename, key_to_bucket[key]


def read_record(path):
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size>LIMIT:
            return None, "size_or_link"
        with path.open("rb") as stream:
            raw = stream.read(LIMIT+1)
    except OSError:
        return None, "read_error"
    if len(raw)>LIMIT:
        return None, "size_or_link"
    return raw, None


def collect(roots, native):
    counts, reasons, grades = Counter(), Counter(), Counter()
    buckets = defaultdict(Counter)
    contents, families, exact, accepted = {}, defaultdict(set), set(), set()
    oriented_tables = defaultdict(set)
    for path, bucket in walk_sources(roots):
        counts["files"]+=1
        buckets[bucket]["files"]+=1
        raw, why = read_record(path)
        if why is None:
            try:
                digest, _, _, _ = decode(raw)
            except ValueError as error:
                why = str(error) if str(error) in SCANNED_REASONS else "structural_other"
        if why:
            reasons[why]+=1
            grades["C"]+=1
            buckets[bucket]["decode_failed"]+=1
            continue
        counts["structural_pass"]+=1
        status, layouts = native.inspect(raw)
        if digest in contents:
            counts["content_duplicates"]+=1
        contents[digest]=min(contents.get(digest,status),status)
        grades["ABCC"[status-1]]+=1
        buckets[bucket]["ABCC"[status-1]]+=1
        if status>=3:
            key="native_replay" if status==3 else "native_deployment_or_structure"
            reasons[key]+=1
            continue
        accepted.add(digest)
        exact.add(tuple(sorted(layouts)))
        oriented=rotated(layouts)
        group=family_key(oriented,native.mirror)
        oriented_tables[group].add(oriented)
        families[group].add(bucket)
    counts.update(unique_content=len(contents), accepted_content=len(accepted),
                  unique_exact_tables=len(exact), unique_table_families=len(families),
                  unique_oriented_tables=sum(map(len,oriented_tables.values())))
    counts["single_seat_template_families"]=len({template_key(row,native.mirror)
        for oriented in oriented_tables.values() for table in oriented for row in table})
    return families, oriented_tables, dict(counts=counts, reasons=reasons, grades=grades,
        unique_decoded_grades=Counter("ABCC"[status-1] for status in contents.values()), buckets=buckets)


def source_components(families):
    lookup = {source:{source} for sources in families.values() for source in sources}
    for sources in families.values():
        merged = set().union(*(lookup[s] for s in sources))
        for source in merged:
            lookup[source] = merged
    groups = sorted({tuple(sorted(group)) for group in lookup.values()})
    return groups, {source:i for i, group in enumerate(groups) for source in group}


def seat_templates(families, tables, source_index, size):
    rows=[set() for _ in range(size)]
    for family, sources in families.items():
        group,={source_index[source] for source in sources}
        for oriented in tables[family]:
            rows[group].update(row for row in oriented)
    return tuple(tuple(sorted(block)) for block in rows)


def unique_rows(components, indices):
    seen={}
    for group in sorted(indices):
        for row in components[group]:
            seen.setdefault(row,group)
    return [(group,row) for row,group in seen.items()]


def matched_split(components, development, confirmation, mirror):
    test=unique_rows(components,confirmation)
    holdout={template_key(row,mirror) for _,row in test}
    before=unique_rows(components,development)
    train=[(group,row) for group,row in before if template_key(row,mirror) not in holdout]
    if not train or not test:
        raise ValueError("component split has no independent templates")
    return train,test,len(before)-len(train)
