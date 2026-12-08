"""Run trusted local Python and native players on declared offline openings."""
from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from time import perf_counter

from arena_runner import Peer, PeerFault, drive, seat_init_packets
from compare_qq_rules import VC
from serial_worker import ROOT

WORK = ROOT / 'build/wave4'
PLAYERS = WORK / 'players'
PROFILES = dict(dark=ROOT/'config/ruleset-selfplay.json', reveal=ROOT/'config/ruleset-selfplay-reveal.json')
SCRIPTS = dict(graft=PLAYERS/'grandmaster_v5.py', independent=PLAYERS/'challenger_v5_gen.py',
               v3=ROOT/'build/private/grandmaster_v3.py', race=PLAYERS/'codex_route_race.py')
PROTO = (1,1,1,1)
FROZEN_V3 = '3a6bf2501f8f0021affb2b008440924b65286c506c6c3d1c69b8504a39599aad'
FROZEN_RACE = '2343fcf65695f2045a942a61caf3dbbf9d23106c8f192c2f35d8c1b73464bc9c'


def fingerprint(path):
    return sha256(path.read_bytes()).hexdigest()


def build(folder):
    sources = ("core/board.cpp","core/layout.cpp","core/rules.cpp","core/state.cpp","tests/wave4_arena.cpp")
    files = " ".join(f'"{ROOT.as_posix()}/{src}"' for src in sources)
    cmd = f'call "{VC}" >nul && cl /nologo /std:c++17 /EHsc /W4 /WX /O2 /MT /utf-8 {files} /Fe:wave4.exe'
    subprocess.run(f'cmd.exe /d /s /c "{cmd}"', cwd=folder, check=True, timeout=90)
    return folder/'wave4.exe'


def command(engine,label):
    if label in SCRIPTS:
        return [sys.executable,'-I','-B',SCRIPTS[label]]
    if label not in ('flag-route','heuristic-3'):
        raise ValueError("unknown Wave 4 contestant")
    return [engine,'arena-player',label]


def fixture(engine,kind,profile,opening,first,episode,versions=PROTO):
    return [engine,kind,PROFILES[profile],opening,str(first),str(episode),''.join(map(str,versions))]


def generate(engine,folder):
    folder.mkdir(exist_ok=True)
    paths = []
    for index in range(9):
        path = folder/f'{index:02d}.txt'
        new = subprocess.check_output([engine,"generate",str(913401+index)],cwd=folder,timeout=5)
        if path.is_file() and path.read_bytes()!=new:
            raise ValueError("locked generated layout changed")
        if not path.is_file():
            path.write_bytes(new)
        paths.append(path)
    if len({fingerprint(p) for p in paths})!=9:
        raise ValueError("new generation repeated a full board")
    return paths


def close_players(players,inits,cursors,events,sent,result,episode):
    healthy = []
    for seat in sent:
        if result.get('offender')==seat:
            continue
        peer = players[seat]
        end = dict(type='match_end',version=inits[seat]['version'],episode=episode,seat=seat,ply=len(events),
                   events=events[cursors[seat]:],kind=result['kind'],winner=result['winner'],reason=result['reason'])
        try:
            peer.exchange(end,reply=False)
            if peer.process.wait(timeout=1)==0:
                healthy.append(seat)
        except (PeerFault,subprocess.TimeoutExpired):
            continue
    return healthy


def match(engine,folder,opening,profile,first,episode,roster,versions=PROTO):
    started=perf_counter()
    with ExitStack() as stack:
        def peer(cmd):
            p=Peer(cmd,folder)
            stack.callback(p.close)
            return p
        ref=peer(fixture(engine,'match',profile,opening,first,episode,versions))
        init=ref.exchange()
        if init['first_actor']!=first or init['episode']!=episode:
            raise ValueError("referee did not play registered opening")
        inits=seat_init_packets(init,versions,1000)
        players=[peer(command(engine,label)) for label in roster]
        sent=[]
        result,events,cursors,latency,decisions=drive(ref,players,inits,1.0,None,[],sent)
        close=close_players(players,inits,cursors,events,sent,result,episode)
    if result['kind']!='technical' and sorted(close)!=list(range(4)):
        raise ValueError("complete match failed exit handshake")
    return dict(result=result,events=events,total_seconds=perf_counter()-started,
                decisions=decisions,seconds_by_seat=latency,roster=roster,closed=close)
