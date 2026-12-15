"""Native package harness. Only aggregate comparisons leave the process."""
from ctypes import POINTER, c_int, c_void_p
from hashlib import sha256
from pathlib import Path
import subprocess
import tempfile
import numpy as np

from bridge import Bridge, Double, FIELDS, ROOT, ptr
from calibration import calibrated, mixture
from compare_qq_rules import VC
from development import OUT
from fit import batch_logits, normalize
from intake import require


def package_hashes(prior, weights):
    code = sha256()
    for name in ("tests/bd3/package.h", "tests/bd3/model.h", "tests/bd2/projection.h",
                 "tests/bd2/features.h", "tests/bd1/predict.h", "belief/seat_posterior.h"):
        code.update((ROOT / name).read_bytes().replace(b"\r\n", b"\n"))
    b = sha256((code.hexdigest()+prior).encode()).hexdigest()
    return dict(B=b, L=sha256((b+weights).encode()).hexdigest())


def build():
    require(OUT.resolve() == OUT, "redirected compiler scratch")
    folder = Path(tempfile.mkdtemp(prefix="native-", dir=OUT))
    sources = [ROOT / name for name in ("core/board.cpp", "core/rules.cpp", "core/state.cpp",
               "core/layout.cpp", "tests/c3_layout_native.cpp", "tests/bd3/probe.cpp")]
    sources.extend(sorted((ROOT / "private/v3_native").glob("*.cpp")))
    inputs = " ".join(f'"{p}"' for p in sources)
    command = (f'call "{VC}" >nul && cl /nologo /std:c++17 /EHsc /W4 /WX /O2 /MT /utf-8 /LD '
               f'/DBD3_WEIGHTS /I"{ROOT / "core"}" /I"{ROOT / "tests/bd3"}" /I"{OUT}" '
               f'/MP4 {inputs} /Fe:bd3.dll')
    subprocess.run(f'cmd.exe /d /s /c "{command}"', cwd=folder, check=True, timeout=180)
    native = Bridge(folder / "bd3.dll")
    native.dll.bd3_fixture.argtypes = (c_void_p, POINTER(c_int), c_int, c_int, Double, Double)
    native.dll.bd3_infer.argtypes = (c_void_p, Double)
    return native


def flat(ps):
    return np.concatenate([p.ravel() for p in ps])


def parity(batch, probabilities):
    reference = flat(probabilities)
    result = np.empty_like(reference)
    require(batch.dll.bd3_infer(batch.handle, ptr(result)) == 1, "native replay inference")
    return float(np.max(np.abs(result-reference), initial=0.))


def fixtures(native, models, temperatures, maps, alpha):
    games = [native.extract(mode=m, fixture=i) for m in range(2) for i in range(32)]
    scores = batch_logits(games, models)
    error, checked = 0., 0
    for i, (game, z) in enumerate(zip(games, scores, strict=True)):
        mode, variant = divmod(i, 32)
        ps = [normalize(a, t) for a, t in zip(z, temperatures, strict=True)]
        game.project(ps, 0)
        reference = flat(mixture(game, calibrated(game, ps, maps), alpha))
        predictions = np.empty((2, len(reference)))
        require(native.dll.bd3_fixture(game.handle, native.priors[-1], variant//2, mode,
                                       ptr(predictions[0]), ptr(predictions[1])) == 1, "fixture")
        error = max(error, float(np.abs(predictions[1]-reference).max()))
        checked += len(reference)
        if i % 2:
            require(previous.rows[0][0, 0] != game.rows[0][0, 0], "unchanged truth")
            for a, b in zip(previous.rows, game.rows, strict=True):
                require(np.array_equal(a[:, FIELDS:], b[:, FIELDS:]), "feature isolation")
            require(np.array_equal(first, predictions), "B/L isolation")
            previous.close()
            game.close()
        else:
            first, previous = predictions, game
    require(error <= 1e-6, "package agreement")
    return dict(pairs_per_package=32, modes=2, repeated=True, reveal=True, values=checked, max_error=error)
