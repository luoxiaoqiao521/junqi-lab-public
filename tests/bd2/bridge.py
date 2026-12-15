"""Export private rows to the training process, never to stdout or a service."""
from ctypes import POINTER, c_char_p, c_double, c_float, c_int, c_void_p
from pathlib import Path
import subprocess
import tempfile
import numpy as np

from compare_qq_rules import VC
from intake import ROOT, LIB, MODES, require
from native import Native, RULES

OUT = ROOT / "data/derived/bd2"
PROOF = ROOT / "config/dp-practice.json"
HEADS = ("attack", "piece", "headquarters")
CLASSES = (6, 12, 2)
FIELDS = 5
Double = POINTER(c_double)
Float = POINTER(c_float)


def build():
    require(OUT.resolve() == OUT, "redirected output")
    OUT.mkdir(exist_ok=True, parents=True)
    folder = Path(tempfile.mkdtemp(prefix="native-", dir=OUT))
    sources = [ROOT / name for name in ("core/board.cpp", "core/rules.cpp", "core/state.cpp",
               "core/layout.cpp", "tests/c3_layout_native.cpp", "tests/bd2/replay.cpp")]
    sources.extend(sorted((ROOT / "private/v3_native").glob("*.cpp")))
    inputs = " ".join(f'"{p}"' for p in sources)
    command = (f'call "{VC}" >nul && cl /nologo /std:c++17 /EHsc /W4 /WX /O2 /MT /utf-8 /LD '
               f'/I"{ROOT / "core"}" /MP4 {inputs} /Fe:bd2.dll')
    subprocess.run(f'cmd.exe /d /s /c "{command}"', cwd=folder, check=True, timeout=150)
    return folder / "bd2.dll"


def ptr(a):
    require(a.flags.c_contiguous and a.dtype == np.float64, "non-contiguous probability buffer")
    return a.ctypes.data_as(Double)


class Bridge(Native):
    def __init__(self, path):
        super().__init__(path)
        dll = self.dll
        dll.bd2_rows.argtypes = (c_char_p, c_int, c_int, POINTER(c_int), POINTER(c_int), Double,
                                 c_int, c_char_p, c_char_p, c_char_p, POINTER(c_int), POINTER(Float))
        dll.bd2_rows.restype = c_void_p
        dll.bd2_free.argtypes = (c_void_p,)
        dll.bd2_free.restype = None
        dll.bd2_score.argtypes = (c_void_p, Double, Double, Double, Double)
        dll.bd2_project.argtypes = (c_void_p, Double, Double, c_int, Double)

    def extract(self, game=None, *, mode=0, fixture=0, seed=None):
        tape, fold, model = b"", 0, 5
        if game is not None:
            tape, fold, model, mode = game.tape, game.fold, game.model, MODES.index(game.mode)
            require(0 <= fold < 9 and 0 <= model < 6, "unheld prior")
        shape, data = (c_int*6)(), (Float*3)()
        handle = self.dll.bd2_rows(tape, len(tape), mode, self.priors[fold], self.priors[-1], self.models[model],
                                   fixture if seed is None else seed, RULES.read_bytes(),
                                   None if seed is None else bytes(LIB), bytes(PROOF), shape, data)
        require(handle, "native replay")
        rows = [np.ctypeslib.as_array(data[h], shape=tuple(shape[2*h:2*h+2])) if shape[2*h]
                else np.empty((0, 0), np.float32) for h in range(3)]
        if game is not None:
            require(len(rows[0]) == 4*game.contacts, "contact coverage")
        return Batch(self.dll, handle, rows, MODES[mode])


class Batch:
    def __init__(self, dll, handle, rows, mode):
        self.dll, self.handle, self.rows, self.mode = dll, handle, rows, mode

    def close(self):
        if self.handle:
            self.dll.bd2_free(self.handle)
            self.handle = None
            self.rows = []

    def project(self, p, draws):
        stats = np.zeros(12)
        require(self.dll.bd2_project(self.handle, ptr(p[1]), ptr(p[2]), draws, ptr(stats)) == 1, "IPF")
        return stats

    def score(self, probabilities):
        cells = np.empty((3, 6, 18, 15))
        require(self.dll.bd2_score(self.handle, *map(ptr, probabilities), ptr(cells)) == 1, "scoring")
        require(np.isfinite(cells).all(), "invalid score")
        n = len(self.rows[0])
        totals = cells.sum(axis=0)[:, :, 0]
        require((totals[:, 0] == n).all() and (totals[:, [1, 3]] == n/2).all(), "viewer/seat coverage")
        require((totals[:, 2] == (n/2 if self.mode == "dark" else 0)).all(), "partner coverage")
        require((totals[:, 16] == 2*n+totals[:, 4]+totals[:, 6]).all(), "pooled coverage")
        return cells
