"""Generate one separately gated player per modification, preserving the frozen parent."""
from wave7_candidate import PLAYER,pinned,replace_once
from wave8_geometry import WORK
from serial_worker import ROOT,read
from wave4_arena_runtime import fingerprint

BASE_HASH="b75418ba0fff0b500a9612db40ceb38e6672bb3a8dc49bc34d99ebdc2aa5f419"
PLAYERS=WORK/"players"


def build(label):
    source=pinned(PLAYER,BASE_HASH)
    if label in ("camp","both"):
        old="if any(occ[n]<0 for n in self.road[t]) or any(occ[n]<0 for n in self.direct_contact(t,occ)):"
        source=replace_once(source,old,old.replace("occ[n]<0","occ[n]<0 and self.kind[n]!=1"))
    if label in ("mine","both","mine-joint"):
        prior=read(WORK/"prior.json")
        body=(ROOT/"tools/wave8_mines.txt").read_text(encoding="utf8").replace("__FIT_PRIOR__",repr(prior))
        mark="def run(reader, writer,"
        source=replace_once(source,mark,body+"\n\nGrandmasterV5=MinePlayer\n\n"+mark)
        if label=="mine-joint":
            lo=source.index("        for a, b in canon_legal:")
            hi=source.index("        scored.sort",lo)
            part=source[lo:hi]
            if part.count("self.belief.get(v, ())")!=4:raise ValueError("root consumers changed")
            part=part.replace("                v_dist = self.belief.get(v, ())\n","").replace("self.belief.get(v, ())","v_dist")
            part=replace_once(part,"            is_contact = v >= 0","            is_contact = v >= 0\n"
                "            v_dist = self.posterior_contact(a,b,v,self.belief.get(v,()),own_counts) if is_contact else ()")
            source=source[:lo]+part+source[hi:]
        else:
            mark="                v_dist = self.belief.get(v, ())"
            source=replace_once(source,mark,mark+"\n                v_dist = self.posterior_contact(a,b,v,v_dist,own_counts)")
    PLAYERS.mkdir(exist_ok=True)
    path=PLAYERS/{"camp":"grandmaster_v5_camp.py","mine":"grandmaster_v5_mine168_trade_only.py","mine-joint":"grandmaster_v5_mine168.py","both":"grandmaster_v5_camp_mine168.py"}[label]
    compile(source,str(path),"exec")
    path.write_text(source,encoding="utf8",newline="\n")
    return path
