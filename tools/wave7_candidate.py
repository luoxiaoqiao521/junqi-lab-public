"""Build the single-file research player from the pinned v3 and omission implementation."""
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "build/wave7"
BASE = ROOT / "build/private/grandmaster_v3.py"
PURE = ROOT / "build/wave6/players/grandmaster_v5_pure.py"
PLAYER = WORK / "players/grandmaster_v5_atomic.py"


def pinned(path, digest):
    data = path.read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError("frozen player fingerprint mismatch")
    return data.decode("utf-8").replace("\r\n", "\n")


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError("frozen insertion point is ambiguous: " + old[:60])
    return source.replace(old, new)


def build():
    source = pinned(BASE, "3a6bf2501f8f0021affb2b008440924b65286c506c6c3d1c69b8504a39599aad")
    frozen = pinned(PURE, "6417fc66f26a0734088b0f0f681109755f344253af621a1ce78aea41a0261a94")
    omission = frozen[frozen.index("    def update_bias("):frozen.index("    def persona(")]
    subclass = (ROOT / "tools/wave7_operators.txt").read_text(encoding="utf8") + "\n" + omission
    source = replace_once(source, "def run(reader, writer,", subclass + "\n\ndef run(reader, writer,")
    source = replace_once(source, "player = GrandmasterV3(init, config=config)", "player = GrandmasterV5(init, config=config)")
    mark = "        quiet = int(turn[\"quiet\"])"
    source = replace_once(source, mark, mark + "\n        repeat, extinct = self.atomic_context()")
    mark = "                    ev_combat -= 1.6 * p_bm"
    source = replace_once(source, mark, "                    if self.moved[v] and BOMB in extinct.get(def_seat, ()):\n"
                          "                        p_bm = sum(dp for dr, dp in v_dist if dr == MINE and rank != ENGINEER)\n" + mark)
    mark = "            mv = (a, b)\n            scored.append"
    source = replace_once(source, mark, "            if not any(t in ('win','loss') and g=='PROVEN' and w>.999 "
                          "for w,_,_,_,t,_,g in sim_cache):\n"
                          "                score += self.atomic_delta(a,b,rank,v,repeat,team_adv)\n" + mark)
    PLAYER.parent.mkdir(parents=True, exist_ok=True)
    compile(source, str(PLAYER), "exec")
    PLAYER.write_text(source, encoding="utf8", newline="\n")


if __name__ == "__main__":
    build()
