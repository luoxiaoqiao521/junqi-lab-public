"""Has DeepJunqi published anything new? (user 2026-12-22: also compete with DeepJunqi's strongest algorithm and follow their updates)

usage: python tools/dj_watch.py            exit 1 and list what is new since ops/reference/deepjunqi-upstream.json
       python tools/dj_watch.py accept     after reading the changes: record the current state as known
       python tools/dj_watch.py selftest
Reads public GitHub branch heads and the public Hugging Face file list; sends nothing about us. Never updates D:/junqi-dj. New models matter
most: the strongest published player is the opponent every new version of ours must beat directly (tools/next_steps.py, step 6).
"""
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KNOWN = ROOT / "ops/reference/deepjunqi-upstream.json"
GIT, HF = "https://github.com/JimZhouZZY/DeepJunqi.git", "https://huggingface.co/api/models/jimzhouzzy2006/DeepJunqi"
FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def now():
    out = subprocess.run(["git", "ls-remote", "--heads", GIT], capture_output=True, text=True, timeout=40, creationflags=FLAGS)
    if out.returncode:
        raise OSError(out.stderr.strip()[:200])
    heads = {r.split("refs/heads/")[1]: r.split()[0] for r in out.stdout.splitlines()}
    with urllib.request.urlopen(urllib.request.Request(HF, headers={"User-Agent": "python"}), timeout=40) as f:
        d = json.load(f)
    return dict(branches=heads, models=sorted(s["rfilename"] for s in d["siblings"] if s["rfilename"].endswith(".pt")), hf_commit=d["sha"])


def news(old, new):
    out = [f"NEW MODEL {m}" for m in new["models"] if m not in old["models"]]
    out += [f"branch {b}: {old['branches'].get(b, 'new')[:8]} -> {h[:8]}" for b, h in new["branches"].items() if old["branches"].get(b) != h]
    if new["hf_commit"] != old["hf_commit"] and not out:
        out.append("the model page changed, same file names")
    return out


def main():
    if sys.argv[1:] == ["selftest"]:
        a = dict(branches=dict(main="1" * 40), models=["a.pt"], hf_commit="x")
        assert news(a, a) == []
        assert news(a, dict(a, models=["a.pt", "b.pt"])) == ["NEW MODEL b.pt"]
        assert len(news(a, dict(a, branches=dict(main="2" * 40, dev="3" * 40)))) == 2 and news(a, dict(a, hf_commit="y"))
        return print("selftest ok")
    try:
        cur = now()
    except Exception as e:  # offline is not "nothing new"
        print("DeepJunqi check failed, state unknown:", str(e)[:160])
        return 2
    if sys.argv[1:] == ["accept"]:
        KNOWN.write_text(json.dumps(dict(checked=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **cur), indent=1), encoding="utf-8")
        return print("recorded", len(cur["branches"]), "branches,", len(cur["models"]), "models")
    n = news(json.loads(KNOWN.read_text(encoding="utf-8")), cur)
    print("\n".join(["DeepJunqi has news:", *n]) if n else "DeepJunqi: nothing new")
    return 1 if n else 0


if __name__ == "__main__":
    sys.exit(main())
