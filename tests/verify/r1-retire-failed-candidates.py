"""Verify retired strategy names and learned replay metadata are rejected."""

from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[2]
ENGINE = ROOT / 'build/junqi.exe'
RULES = ROOT / 'config/ruleset.json'
OBSERVATION = ROOT / 'config/observation.json'


def run(*args):
    return subprocess.run([ENGINE, *args], capture_output=True, cwd=ROOT)


def rejected(result, reason):
    return result.returncode == 1 and not result.stdout and reason in result.stderr


def main():
    gates = {}
    with TemporaryDirectory(prefix='junqi-r1-') as folder:
        log = Path(folder) / 'synthetic.jsonl'
        simulation = ('simulate', '42', log, RULES, OBSERVATION)
        for name in ('flag-route-learned', 'flag-route-bomb-value'):
            gates[name] = rejected(run(*simulation, name), b'unsupported policy') and not log.exists()
        run(*simulation).check_returncode()
        original = log.read_bytes()
        digest = sha256(original).hexdigest()
        gates['golden_seed42'] = digest == (ROOT / 'tests/golden_seed42.sha256').read_text().strip()
        gates['ordinary_replay'] = run('replay', log).returncode == 0
        header, tail = original.split(b'\n', 1)
        log.write_bytes(header[:-1] + b',"learned_policy_hash":"retired"}\n' + tail)
        gates['learned_metadata_rejected'] = rejected(run('replay', log), b'retired learned policy log')
    print(json.dumps(dict(gates=gates, golden_sha256=digest), sort_keys=True))
    return 0 if all(gates.values()) else 1


if __name__ == '__main__':
    raise SystemExit(main())
