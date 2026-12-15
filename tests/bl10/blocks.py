"""Pinned run_job blocks. The native adapter emits game-level sums only."""
import ctypes as ct
import json
from pathlib import Path
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from study import ROOT, OUT, PLAN, DO1, ARMS, config, digest, read, require, source_hash
from ceiling import journal, report

RANGES = [(0,100),(100,200),(200,300),(300,400),(400,460)]
DLL = OUT/"replay.dll"
SOURCES = [HERE/s for s in ("diagnostic.h","screen.cpp","ledger.h","replay.cpp",
                             "study.py","ceiling.py","blocks.py","archive_panel.py","plan.json")]


def check_ceiling():
    for arm in ARMS:
        file, rows = journal(arm)
        result = read("screen-"+arm)
        require(result["verdict"]!="pending" and result["ledger"]==digest(file) and
                all(result[k]==v for k,v in report(arm,rows).items()), "screen not complete")


def job(index):
    start,stop = RANGES[index]
    relative = lambda p: p.relative_to(ROOT).as_posix()
    return dict(program=relative(Path(__file__).resolve()), sha256=digest(Path(__file__)),
                sources=[relative(p) for p in SOURCES], pins={relative(p):digest(p) for p in [DLL,*SOURCES]
                        if p.name!="blocks.py"}, command=["{start}","{stop}","{output}","{heartbeat}"],
                blocks=[dict(seed=PLAN["sample_seed"], start=start, stop=stop)],
                output_dir=relative(OUT/("group-"+str(index))), heartbeat="progress.json",
                timeout_seconds=1080, idle_seconds=300, retries=0, min_free_bytes=1500000000,
                max_isolation_rate=0, max_consecutive_failures=1, canary_every=5)


def call_for(start):
    lib = ct.CDLL(str(DLL))
    call = lib.bl_replay
    call.argtypes = [ct.c_int]*5 + [ct.c_char_p,ct.c_int,ct.POINTER(ct.c_int)]
    call.restype = ct.c_char_p
    step = read("probe")["stride"]
    if start>=400:
        from archive_panel import held_out
        import native
        games, (alpha,counts), meta = held_out()
        require(meta==read("archive"),"human census")
        lib.bd_configure.argtypes = [ct.c_char_p,ct.c_char_p]
        require(lib.bd_configure(native.RULES.read_bytes(),native.OBS.read_bytes())==1, "archive config")
        prior = (ct.c_int*301)(*(n for row in counts for n in row),alpha)

    def one(seq):
        if seq<400:
            arm = 0 if seq<52 else 1 if seq<100 else 2
            i, team = divmod(seq-[0,52,100][arm],2)
            data = call(arm,i,team,step,seq,None,0,None)
            require(data,"native engine replay")
            return dict(seq=seq, arm=list(DO1)[arm], deal=i, team=team, **json.loads(data))
        game = games[seq-400]
        data = call(-1,0,0,step,seq,game.tape,len(game.tape),prior)
        require(data,"native archive replay")
        row = json.loads(data)
        require((row["plies"],row["contacts"])==(game.plies,game.contacts),"archive row coverage")
        return dict(seq=seq,arm="human",**row)
    return one


def play(start,stop,output,heartbeat):
    check_ceiling()
    head = dict(config=config(), source=source_hash(SOURCES), dll=digest(DLL), start=start,stop=stop,
                archive=read("archive"), stride=read("probe")["stride"],
                commit=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip())
    run = call_for(start)
    with output.open("x",encoding="utf8") as stream, ThreadPoolExecutor(PLAN["threads"]) as pool:
        stream.write(json.dumps(head)+"\n")
        for i,row in enumerate(pool.map(run,range(start,stop)),1):
            stream.write(json.dumps(row, allow_nan=False)+"\n")
            stream.flush()
            heartbeat.write_text(json.dumps(dict(completed=i)),encoding="ascii")


def main():
    if len(sys.argv)==2:
        from run_job import run
        result = run(job(int(sys.argv[1])))
        print(json.dumps(result),flush=True)
        require(not result["isolated"],"failed block")
        return
    require(len(sys.argv)==5,"block coordinates")
    start,stop = map(int,sys.argv[1:3])
    if start>=400 and not sys.flags.isolated:
        sys.exit(subprocess.call([sys.executable,"-I","-B",*sys.argv]))
    try:
        play(start,stop,Path(sys.argv[3]),Path(sys.argv[4]))
    except Exception as error:
        if start>=400:
            from archive_panel import safe_error
            safe_error(error)
        raise


if __name__=="__main__":
    main()
