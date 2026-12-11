"""Return success only when all FV gates have recorded evidence."""

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "fv"))
from verify import verify

try:
    sys.exit(verify())
except (OSError, KeyError, IndexError, ValueError, StopIteration) as error:
    print(json.dumps(dict(gates={"evidence": False}, error=str(error))))
    sys.exit(1)
