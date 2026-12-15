"""One process per deal, two swapped games. No LLR update depends on game duration."""
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import os
import time
from measure import bins, sequential, elo
from records import C, OUT, append, rows, invoke, metadata, digest
from round_panel import R, START, CLOSE

P = C["cycle"]
SENTINELS = OUT / "sentinels.jsonl"
TRIALS = OUT / "screens.jsonl"
CONTROLS = [("aa", P["aa_seed"], P["aa_pairs"], C["nodes"]),
            ("known", P["known_seed"], P["known_pairs"], C["nodes"]//2)]


def guard():
    stamp, = rows(START)
    deadline = min(float(os.environ["FG_DEADLINE"]), stamp["start"]+R["cutoff_seconds"])
    os.environ["FG_DEADLINE"] = str(deadline)
    if time.monotonic() >= deadline-15:
        raise TimeoutError("measurement window closed")
    return deadline


def run_job(args):
    started = time.monotonic()
    games = invoke(*args)
    return games,time.monotonic()-started


def feed(specs, received, cutoff):
    # The coordinator drains completed futures and refills each idle process slot immediately.
    queue = iter(specs)
    running = {}
    end = float(os.environ["FG_DEADLINE"])
    with ThreadPoolExecutor(C["workers"]) as pool:
        while True:
            while len(running)<C["workers"] and not cutoff() and time.monotonic()<end-110:
                job = next(queue,None)
                if job is None:
                    break
                running[pool.submit(run_job,job)] = job
            if not running:
                return
            ready,_ = wait(running,return_when=FIRST_COMPLETED)
            for f in ready:
                received(running.pop(f),*f.result())


def workloads(champion):
    for name,first,n,nb in CONTROLS:
        for deal in range(first,first+n):
            yield "pair",deal,champion,champion,C["nodes"],nb


def control_run(champion, streaming):
    started = time.monotonic()
    received, busy = {}, []
    def save(job, games, seconds):
        busy.append(seconds)
        for g in games:
            received[g["deal"],g["a_team"]] = g
    if streaming:
        feed(workloads(champion), save, lambda:False)
    else:
        for _,first,n,nb in CONTROLS:
            for start in range(first,first+n,P["batch"]):
                jobs = [("play",d,t,champion,champion,C["nodes"],nb)
                        for d in range(start,min(start+P["batch"],first+n)) for t in (0,1)]
                feed(jobs, save, lambda:False)
    elapsed = time.monotonic()-started
    count = sum(n for _,_,n,_ in CONTROLS)
    if len(received)!=count*2:
        raise ValueError("incomplete sentinel")
    return dict(wall=elapsed,busy=sum(busy)/(C["workers"]*elapsed),seconds_per_pair=elapsed/count,
                native_busy=sum(g["seconds"] for g in received.values())/(C["workers"]*elapsed),
                games=[received[key] for key in sorted(received)])


def verify_controls(old, new):
    for x,y in zip(old["games"],new["games"],strict=True):
        if any(x[k]!=y[k] for k in x if k!="seconds"):
            raise ValueError("sentinel scheduler changed a game")
    results = {}
    for name,first,n,nb in CONTROLS:
        subset = [g for g in new["games"] if first<=g["deal"]<first+n]
        scores = bins(subset)
        if len(scores)!=n:
            raise ValueError("wrong sentinel size")
        identical = all(x["turns"]==y["turns"] for x,y in zip(subset[::2],subset[1::2]))
        verdict = sequential("S",scores)
        passed = (identical and all(s==2 for s in scores) and verdict["decision"]!=1 if name=="aa"
                  else sum(scores)>2*n and verdict["decision"]==1)
        results[name] = dict(verdict, passed=passed, elo=elo(scores), score=sum(scores)/(4*n), budget=nb)
    return results


def controls():
    guard()
    close, = rows(CLOSE)
    champion = "v51" if close["passed"] else "v5rt"
    if SENTINELS.exists():
        raise ValueError("already measured")
    old = control_run(champion,False)
    print("old",old["busy"],old["seconds_per_pair"],flush=True)
    stream = control_run(champion,True)
    result = verify_controls(old,stream)
    append(SENTINELS,[dict(event=0,seed=CONTROLS[0][1],champion=champion,old=old,stream=stream,checks=result)])
    print("stream",stream["busy"],stream["seconds_per_pair"],result,flush=True)
    if not all(r["passed"] for r in result.values()):
        raise ValueError("failed control")


def tags(games):
    return Counter(t["hindsight"]["tag"] for g in games for t in g["turns"])


class Series:
    def __init__(self, name, first, champion="v51", stage="S", prior=(), budget=None, *, player=None, cap=None):
        self.name, self.first, self.champion, self.stage = name, first, champion, stage
        self.na, self.nb = budget or (C["nodes"], C["nodes"])
        self.path = OUT / f"matches-{name}-{stage}.jsonl"
        self.cap = cap or (P["cap"] if stage=="S" else C["C"]["cap"])
        self.player = player or name
        if not len(prior)<self.cap<=C[stage]["cap"]:
            raise ValueError("bad series cap")
        self.prior = list(prior)
        self.scores = list(prior)
        self.pending, self.used = {}, 0
        self.verdict = sequential(stage,self.scores) if self.scores else {}
        for r in rows(self.path):
            if (r["seed"]!=first+self.used or r["event"]!=self.used or r["program"]!=metadata()["program"]
                    or r["config_hash"]!=metadata()["config_hash"] or self.finished()):
                raise ValueError("changed or unordered series")
            self.scores.extend(bins(r["games"]))
            self.used += 1
        if self.used:
            self.verdict = sequential(stage,self.scores)

    def finished(self):
        return bool(self.verdict.get("decision")) or len(self.scores)>=self.cap

    def jobs(self):
        for i in range(len(self.scores),self.cap):
            yield "pair",self.first+i-len(self.prior),self.player,self.champion,self.na,self.nb

    def receive(self, job, games, busy):
        self.pending[job[1]] = games,busy,self.used+len(self.pending)
        # A faster later pair cannot jump an unfinished earlier pair.
        while self.first+self.used in self.pending:
            games,busy,arrival = self.pending.pop(self.first+self.used)
            r = dict(seed=self.first+self.used,event=self.used,arrival=arrival,
                     stage=self.stage,games=games,busy=busy,tags=tags(games))
            self.used += 1
            if self.finished():
                append(OUT/"surplus.jsonl",[r])
                continue
            self.scores.extend(bins(games))
            self.verdict = sequential(self.stage,self.scores)
            append(self.path,[dict(r,**self.verdict)])
            if self.finished() or not len(self.scores)%10:
                print(self.name,self.stage,len(self.scores),round(self.verdict["llr"],5),self.verdict["decision"],flush=True)

    def run(self):
        started = time.monotonic()
        if not self.finished():
            feed(self.jobs(),self.receive,self.finished)
        if self.pending:
            raise ValueError("unresolved prefix gap")
        ledger = OUT/"screen-times.jsonl"
        append(ledger,[dict(name=self.name,seed=self.first,event=sum(1 for _ in rows(ledger)),
                            seconds=time.monotonic()-started)])
        if not self.finished():
            return False
        seconds = sum(r["seconds"] for r in rows(ledger) if r["name"]==self.name)
        append(TRIALS,[dict(name=self.name,seed=self.first,event=sum(1 for _ in rows(TRIALS)),stage=self.stage,
                            elo=elo(self.scores),seconds=seconds,source=digest(self.path),player=self.player,
                            champion=self.champion,cap=self.cap,prior=len(self.prior),nodes=[self.na,self.nb],**self.verdict)])
        return True


if __name__=="__main__":
    controls()
