"""Fit frozen bomb exchange coefficients from sealed archive material at ply 80."""

from collections import Counter
from hashlib import sha256
import json
from math import sqrt
from statistics import mean
from time import perf_counter

from chain_h_factors import HUMAN_STATS, ROOT, human_games, native_rows, peak_memory
from c2_paired_evidence import save

WORK = ROOT / "build/b1-bomb-value"
RANKS = ("Flag", "Mine", "Bomb", "Engineer", "Platoon", "Company", "Battalion",
         "Regiment", "Brigade", "Division", "Corps", "Marshal")
TARGET = {1: .5, 2: -.5, 3: 0}


def samples():
    training, holdout = [], []
    counts = Counter()
    for index, (line, game) in enumerate(native_rows(list(human_games()), "--material")):
        seq, result, plies, *material = map(int, line.split())
        if (seq, result, plies) != (index, game.result, game.plies) or len(material) not in (0, len(RANKS)):
            raise ValueError("material snapshot does not match sealed archive")
        if bool(material) != (plies > 80):
            raise ValueError("material snapshot is missing or misplaced")
        counts["games"] += 1
        if not material:
            counts["before_node"] += 1
        elif result not in TARGET:
            counts["non_natural"] += 1
        else:
            family = sha256(str(game.family).encode("ascii")).digest()
            (holdout if family[0] < 51 else training).append((material, TARGET[result]))
    if counts["games"] != 913 or not training or not holdout:
        raise ValueError("incomplete archive or material split")
    return training, holdout, counts


def regression(samples):
    """Solve the positive-definite normal equations with Cholesky factorization."""
    width = len(RANKS)
    normal = [[float(i == j) for j in range(width)] for i in range(width)]
    target = [0.] * width
    for features, y in samples:
        for i, x in enumerate(features):
            target[i] += x*y
            for j, z in enumerate(features):
                normal[i][j] += x*z
    lower = [[0.] * width for _ in range(width)]
    for i in range(width):
        for j in range(i+1):
            residual = normal[i][j]-sum(lower[i][k]*lower[j][k] for k in range(j))
            lower[i][j] = sqrt(residual) if i == j else residual/lower[j][j]
    intermediate = [0.] * width
    for i in range(width):
        intermediate[i] = (target[i]-sum(lower[i][j]*intermediate[j] for j in range(i)))/lower[i][i]
    fitted = [0.] * width
    for i in reversed(range(width)):
        fitted[i] = (intermediate[i]-sum(lower[j][i]*fitted[j] for j in range(i+1, width)))/lower[i][i]
    return fitted


def fit():
    started = perf_counter()
    training, holdout, counts = samples()
    fitted = regression(training)
    mse = mean((y-sum(x*w for x, w in zip(features, fitted, strict=True)))**2 for features, y in holdout)
    details = dict(archive_seal=json.loads(HUMAN_STATS.read_bytes())["seal"], ply=80, l2=1,
                   counts=dict(counts), training=len(training), holdout=len(holdout),
                   values=dict(zip(RANKS, (round(100*w, 9) for w in fitted), strict=True)),
                   holdout_mse=mse, constant_mse=mean(y*y for _, y in holdout))
    details.update(seconds=perf_counter()-started, python_peak_working_set_bytes=peak_memory())
    return details


if __name__ == "__main__":
    try:
        WORK.mkdir(parents=True, exist_ok=True)
        result = fit()
        save(WORK / "fit.json", result)
        print(json.dumps(result))
    except Exception as error:
        raise SystemExit(f"B1 material estimation failed ({type(error).__name__})") from None
