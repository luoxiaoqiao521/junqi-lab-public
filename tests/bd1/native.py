"""Private in-process binding. Only aggregate score tensors leave the Python process."""
from ctypes import CDLL, POINTER, c_char_p, c_double, c_int, c_int8, c_uint8, c_uint64
from hashlib import sha256
from pathlib import Path
import subprocess
import tempfile

from audit_human_timing import sanitized_tape
from audit_qq_archive import decode, ROOT
from compare_qq_rules import VC
from intake import require, MODES
import numpy as np

OUT = ROOT / "data/derived/bd1"
RULES = ROOT / "config/ruleset-cw-v2.json"
OBS = ROOT / "config/observation-reveal.json"


def compile_native():
    require(OUT.resolve() == OUT, "redirected output")
    OUT.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(dir=OUT, prefix="native-"))
    sources = ["core/board.cpp", "core/rules.cpp", "core/state.cpp", "core/layout.cpp",
               "tests/c3_layout_native.cpp", "tests/bd1/replay.cpp"]
    inputs = " ".join(f'"{ROOT / file}"' for file in sources)
    command = (f'call "{VC}" >nul && cl /nologo /std:c++17 /EHsc /W4 /WX /O2 /MT /utf-8 /LD '
               f'{inputs} /Fe:bd1.dll')
    subprocess.run(f'cmd.exe /d /s /c "{command}"', cwd=folder, check=True, timeout=120)
    return folder / "bd1.dll"


class Native:
    def __init__(self, path):
        lib = self.dll = CDLL(str(path))
        lib.bd_configure.argtypes = (c_char_p, c_char_p)
        lib.bd_inspect.argtypes = (c_char_p, c_int, POINTER(c_int8), POINTER(c_int))
        lib.bd_valid.argtypes = (c_char_p,)
        lib.bd_score.argtypes = (c_char_p, c_int, c_int, c_int, c_int, POINTER(c_int), POINTER(c_int),
                                 POINTER(c_double), POINTER(c_double), c_int)
        lib.c3_mirror.argtypes = (POINTER(c_uint8),)
        require(lib.bd_configure(RULES.read_bytes(), OBS.read_bytes()) == 1, "rules/observation")
        mirror = (c_uint8 * 25)()
        require(lib.c3_mirror(mirror) == 25 and all(mirror[mirror[i]] == i for i in range(25)), "mirror")
        self.mirror = tuple(mirror)
        self.hashes = {p.name: sha256(p.read_bytes()).hexdigest() for p in (RULES, OBS, path)}

    def fingerprints(self):
        self.dll.bd_hash.argtypes = (c_char_p, c_int)
        self.dll.bd_hash.restype = c_uint64
        values = {name: str(self.dll.bd_hash(OBS.read_bytes(), i))
                  for i, name in enumerate(("archive_rules", "dark", "double_open"), -1)}
        require("0" not in values.values() and values["dark"] != values["double_open"], "config hashes")
        return {**self.hashes, **values}

    def inspect_tape(self, tape):
        labels, result = (c_int8 * 100)(), (c_int * 2)()
        status = self.dll.bd_inspect(tape, len(tape), labels, result)
        layouts = tuple(bytes(labels[i:i+25]) for i in range(0, 100, 25)) if status else ()
        return (status, *result), layouts

    def inspect(self, raw):
        # c3.collect needs only accepted/rejected and the native slot order.
        tape = bytes.fromhex(sanitized_tape(raw, decode(raw)[3]))
        (status, _, _), layouts = self.inspect_tape(tape)
        return 3 - status, layouts

    def setup(self, priors, weights):
        self.priors = [(c_int * 301)(*(v for row in counts for v in row), alpha) for alpha, counts in priors]
        require(len(weights) == 6 and all(len(row) == 624 for row in weights), "BB dimensions")
        self.models = [(c_double * 624)(*row) for row in weights]
        for mode in range(2):
            require(self.dll.bd_score(b"", 0, mode, 0, 0, self.priors[0], self.priors[-1],
                                      self.models[0], None, 0) == 1, "isolation")

    def score(self, game):
        require(0 <= game.fold < 9 and 0 <= game.model < 6, "unheld game")
        out = np.empty((3, 5, 18, 15), dtype=np.float64)
        ok = self.dll.bd_score(game.tape, len(game.tape), MODES.index(game.mode), game.plies, game.contacts,
                               self.priors[game.fold], self.priors[-1], self.models[game.model],
                               out.ctypes.data_as(POINTER(c_double)), out.size)
        require(ok == 1 and np.isfinite(out).all(), "native score")
        require((out[:, :, 0, 0].sum(axis=0) == 4*game.contacts).all(), "viewer coverage")
        require((out[:, :, 1, 0].sum(axis=0) == 2*game.contacts).all() and
                (out[:, :, 3, 0].sum(axis=0) == 2*game.contacts).all(), "enemy coverage")
        partner = 2*game.contacts if game.mode == "dark" else 0
        require((out[:, :, 2, 0].sum(axis=0) == partner).all(), "partner coverage")
        return out
