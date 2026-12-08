"""Run the repository's frozen executable gates without changing baselines."""

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from frozen_gates import frozen_gates


if __name__ == "__main__":
    results = frozen_gates()
    print(json.dumps(results, sort_keys=True))
    sys.exit(0 if all(item["pass"] for item in results.values()) else 1)
