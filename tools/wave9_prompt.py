"""Package the v7 strategy against the independent player's verified protocol and rules."""
from unittest.mock import patch
from wave4_arena_runtime import SCRIPTS,fingerprint
from wave4_kernels_audit import hidden_invariance,load,protocol_snippets
from wave5_tables import ENGINE
from wave6_audit import proxy_swaps,timings,native_endings
from wave6_schedule import ROSTER,manifest
from wave7_candidate import replace_once
from wave9_core import WORK,PLAYERS,POST
from serial_worker import ROOT,read,write_receipt

V7=PLAYERS/"challenger_v7_prompt.py"


def build():
    origin=ROSTER["prompt"]
    assert fingerprint(origin)==read(ROOT/"build/wave6/gate.json")["assets"]["players"]["prompt"]
    s=origin.read_text(encoding="utf8")
    start=s.index('"""')
    end=s.index('"""',start+3)+3
    s='"""v7 offline four-dark player. Geometry, protocol and rule transitions reuse the independent v6 implementation."""'+s[end:]
    belief=(ROOT/"tools/wave9_belief.txt").read_text(encoding="utf8").replace("__FIT_PRIOR__",repr(read(ROOT/"build/wave8/prior.json")))
    s=replace_once(s,"class History:",belief+"\n\nclass History:")
    s=replace_once(s,"self.ledger = OmissionLedger()","self.ledger = PurposeLedger()")
    s=replace_once(s,"if game.map.piece(n,actor,PLAT,occ):","if any(game.map.kind[p]!=CAMP for p in game.map.piece(n,actor,PLAT,occ)):")
    s=replace_once(s,"rows,err=balance(tuple(self.dom","rows,err=formation_balance(tuple(self.dom")
    s=replace_once(s,"rows,err=balance(tuple(private","rows,err=formation_balance(tuple(private")
    start=s.index("    def root_static(")
    end=s.index("    @staticmethod\n    def nominate",start)
    s=s[:start]+s[end:]
    start=s.index("    def candidate(")
    end=s.index("    def choose(",start)
    strategy=(ROOT/"tools/wave9_strategy.txt").read_text(encoding="utf8")
    s=s[:start]+strategy+"\n"+s[end:]
    s=s.replace('if x[2]>.55','if x[2]>0.')
    prep="""        self.goal_bits=sum(1<<n for n in self.targets)
        self.rail_bits=sum(1<<n for n,rails in enumerate(self.map.rail) if rails)
        sites=set(x for move in options for x in move)
        self.before_camp={n:self.camp_capacity(n,self.field) for n in sites if self.map.kind[n]==CAMP}
        self.home_uses={n:self.future_uses(n,self.field,self.hist.known[self.field.occ[n]]) for n in {a for a,b in options}}
        self.two_wings=all(self.seat in self.hist.ledger.wings[e] for e in (self.seat^1,self.seat^3))
"""
    s=replace_once(s,"        self.root_routes()\n","        self.root_routes()\n"+prep)
    PLAYERS.mkdir(parents=True,exist_ok=True)
    compile(s,str(V7),"exec")
    V7.write_text(s,encoding="utf8",newline="\n")
    return V7


def run():
    build()
    m=load(V7)
    paths=[p for _,_,p in manifest("fresh")[:4]]
    with patch.dict(SCRIPTS,{"independent":V7,"graft":POST}):
        hidden=hidden_invariance(ENGINE,WORK,paths)["independent"]
        ally=proxy_swaps(m,load(POST),paths)["prompt"]
        protocol=protocol_snippets(ENGINE,WORK,paths[0])
    clocks={mode:timings(mode,paths[i],{"v7":m.Challenger})["v7"] for i,mode in enumerate(("dark","reveal"))}
    ends=native_endings(m,paths[0])
    passed=hidden==ally==16 and all(c["p99_ms"]<=35 and not c["counters"].get("fallback_input") and
                           not c["counters"].get("clock_fallback") and c["stock_residual"]<1e-6 for c in clocks.values())
    write_receipt(WORK/"v7.json",dict(passed=passed,hidden=hidden,ally=ally,clocks=clocks,protocol=protocol,
                  native_edge_cases=ends,player=fingerprint(V7),template=fingerprint(ROSTER["prompt"])))
    return passed
