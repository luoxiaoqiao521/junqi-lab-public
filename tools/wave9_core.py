"""One arrival-credit intervention on two frozen belief sources."""
from pathlib import Path
from unittest.mock import patch
from serial_worker import ROOT, read, write_receipt
from wave7_candidate import PLAYER, pinned, replace_once
from wave8_players import BASE_HASH
from wave4_arena_runtime import fingerprint
import wave8_gate

WORK=ROOT/"build/wave9"
PLAYERS=WORK/"players"
POST=PLAYERS/"grandmaster_v5_poststate.py"
JOINT=PLAYERS/"grandmaster_v5_poststate_mine168.py"
MINE=ROOT/"build/wave8/players/grandmaster_v5_mine168.py"


def build(label):
    joint=label=="joint"
    source=pinned(MINE,read(ROOT/"build/wave8/gate-mine-joint.json")["player"]) if joint else pinned(PLAYER,BASE_HASH)
    anchor='        self.omission = opts.get("use_omission_ledger", True)'
    source=replace_once(source,anchor,'        self.use_poststate = opts.get("use_poststate", True)\n'+anchor)
    old="            score += camp_scale * (cb - ca)"
    new="""            if self.use_poststate and is_contact:
                landing = sum(p for p, outcome, _ in branches if outcome in (0, 1))
                score = landing * (score + camp_scale * cb) - camp_scale * ca
            else:
                score += camp_scale * (cb - ca)"""
    source=replace_once(source,old,new)
    out=JOINT if joint else POST
    PLAYERS.mkdir(parents=True,exist_ok=True)
    compile(source,str(out),"exec")
    out.write_text(source,encoding="utf8",newline="\n")
    return out


def gate(label):
    path=build(label)
    parent=POST if label=="joint" else PLAYER
    with patch.object(wave8_gate,"WORK",WORK), patch.object(wave8_gate,"PLAYER",parent), patch.object(wave8_gate,"build",return_value=path):
        wave8_gate.run(label)
    outcome=read(WORK/f"gate-{label}.json")
    outcome["baseline"]=fingerprint(parent)
    clocks=outcome["clock"].values()
    outcome["passed"] &= all(not c["counters"].get("clock_fallback") and not c["counters"].get("fallback_input") for c in clocks)
    write_receipt(WORK/f"gate-{label}.json",outcome)
    return outcome["passed"]
