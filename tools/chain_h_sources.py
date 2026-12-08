"""Read bounded local files and archive members without exposing source labels."""

from ctypes import CDLL, POINTER, byref, c_char_p, c_int, c_int64, c_size_t, c_ssize_t, c_void_p, c_wchar_p, create_string_buffer
from dataclasses import dataclass
from functools import lru_cache
from io import BytesIO
from pathlib import PurePosixPath
from zipfile import BadZipFile, ZipFile

from audit_qq_archive import LIMIT, ROOT
from chain_h_formats import FORMATS


ROOTS = tuple(ROOT / name for name in ("QIPAN", "junq", "Layout library", "data/raw"))
MAX_CONTAINER = 64 * 1024 * 1024
MODES = {"四暗": "dark", "双明": "double_open", "两人": "two", "二人": "two",
         "两国": "two", "全明": "other"}


@dataclass(frozen=True)
class Source:
    bucket: int
    extension: str
    packed: bool
    mode: frozenset[str]
    expert: bool
    companion: bool
    raw: bytes


def bounded(path, cap):
    with path.open("rb") as stream:
        return stream.read(cap + 1)


def linked(path):
    return path.is_symlink() or path.is_junction()


def source(bucket, suffix, labels, raw, *, packed, companion=False):
    mode = frozenset(mode for marker, mode in MODES.items() if any(marker in part for part in labels))
    expert = any("铁人" in part or "指微" in part for part in labels)
    return Source(bucket, suffix, packed, mode, expert, companion, raw)


def zip_sources(stream, bucket, labels, accounting, depth):
    if depth > 3:
        accounting["nested_limit"] += 1
        return
    try:
        with ZipFile(stream) as archive:
            entries = archive.infolist()
            names = {member.filename for member in entries}
            for member in entries:
                if member.is_dir():
                    continue
                path = PurePosixPath(member.filename)
                suffix = path.suffix.casefold()
                if suffix not in FORMATS | {".zip", ".rar"}:
                    continue
                cap = MAX_CONTAINER if suffix in {".zip", ".rar"} else LIMIT
                tag = (*labels, *path.parts[:-1])
                if member.file_size > cap:
                    accounting["member_size_limit"] += 1
                    if suffix in FORMATS:
                        yield source(bucket, suffix, tag, b"", packed=True)
                    continue
                with archive.open(member) as item:
                    raw = item.read(cap + 1)
                if suffix == ".zip":
                    yield from zip_sources(BytesIO(raw), bucket, (*tag, path.stem), accounting, depth+1)
                elif suffix == ".rar":
                    yield from rar_sources(raw, bucket, (*tag, path.stem), accounting)
                else:
                    companion = str(path.with_suffix(".jqs")) in names
                    yield source(bucket, suffix, tag, raw, packed=True, companion=companion)
    except (BadZipFile, OSError, RuntimeError, ValueError, NotImplementedError):
        accounting["zip_read_failed"] += 1


@lru_cache(maxsize=1)
def archive_library():
    dll = CDLL("archiveint.dll")
    api = {
        "archive_read_new": (c_void_p, ()),
        "archive_read_support_format_rar": (c_int, (c_void_p,)),
        "archive_read_support_format_rar5": (c_int, (c_void_p,)),
        "archive_read_open_memory": (c_int, (c_void_p, c_char_p, c_size_t)),
        "archive_read_next_header": (c_int, (c_void_p, POINTER(c_void_p))),
        "archive_entry_pathname_w": (c_wchar_p, (c_void_p,)),
        "archive_entry_filetype": (c_int, (c_void_p,)),
        "archive_entry_size": (c_int64, (c_void_p,)),
        "archive_read_data": (c_ssize_t, (c_void_p, c_void_p, c_size_t)),
        "archive_read_free": (c_int, (c_void_p,)),
    }
    for name, (result, arguments) in api.items():
        function = getattr(dll, name)
        function.restype = result
        function.argtypes = arguments
    return dll


def read_rar_data(dll, handle, size):
    data = create_string_buffer(size)
    offset = 0
    while offset < size:
        count = dll.archive_read_data(handle, byref(data, offset), size-offset)
        if count <= 0:
            raise ValueError("RAR member data")
        offset += count
    return data.raw


def rar_sources(raw, bucket, labels, accounting):
    try:
        dll = archive_library()
        handle = dll.archive_read_new()
        if not handle:
            raise ValueError("RAR allocation")
        try:
            dll.archive_read_support_format_rar(handle)
            dll.archive_read_support_format_rar5(handle)
            if dll.archive_read_open_memory(handle, raw, len(raw)) != 0:
                raise ValueError("RAR open")
            entries = list(rar_entries(dll, handle, accounting))
        finally:
            dll.archive_read_free(handle)
    except (OSError, AttributeError, ValueError):
        accounting["rar_read_failed"] += 1
        return
    names = {path for path, _ in entries}
    for path, data in entries:
        yield source(bucket, path.suffix.casefold(), (*labels, *path.parts[:-1]), data, packed=True,
                     companion=path.with_suffix(".jqs") in names)


def rar_entries(dll, handle, accounting):
    entry = c_void_p()
    while (status := dll.archive_read_next_header(handle, byref(entry))) != 1:
        if status < -20 or not entry:
            raise ValueError("RAR header")
        name = dll.archive_entry_pathname_w(entry)
        if not name or dll.archive_entry_filetype(entry) != 0o100000:
            continue
        path = PurePosixPath(name)
        if path.suffix.casefold() not in FORMATS:
            continue
        size = dll.archive_entry_size(entry)
        if not 0 <= size <= LIMIT:
            accounting["member_size_limit"] += 1
            yield path, b""
        else:
            yield path, read_rar_data(dll, handle, size)


def walk_root(root, root_index, buckets, accounting):
    for folder, dirs, files in root.walk(on_error=lambda _: accounting.update(["walk_error"])):
        dirs[:] = sorted(name for name in dirs if not linked(folder / name))
        relative = folder.relative_to(root).parts
        for name in sorted(files):
            path = folder / name
            suffix = path.suffix.casefold()
            if suffix not in FORMATS | {".zip", ".rar"} or linked(path) or not path.is_file():
                continue
            key = root_index, relative[:1] or ((path.stem,) if suffix in {".zip", ".rar"} else ())
            bucket = buckets.setdefault(key, len(buckets)+1)
            if suffix in {".zip", ".rar"}:
                tags = (*relative, path.stem)
                if path.stat().st_size > MAX_CONTAINER:
                    accounting["container_size_limit"] += 1
                elif suffix == ".zip":
                    yield from zip_sources(path, bucket, tags, accounting, 1)
                else:
                    yield from rar_sources(bounded(path, MAX_CONTAINER), bucket, tags, accounting)
            else:
                partner = path.with_suffix(".jqs")
                yield source(bucket, suffix, relative, bounded(path, LIMIT), packed=False,
                             companion=not linked(partner) and partner.is_file())


def sources(accounting):
    buckets = {}
    for index, root in enumerate(ROOTS):
        if root.is_dir() and not linked(root):
            accounting["roots_present"] += 1
            yield from walk_root(root, index, buckets, accounting)
        else:
            accounting["roots_missing"] += 1
