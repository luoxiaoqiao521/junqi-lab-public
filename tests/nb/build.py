"""Build the NB harnesses with the same native objects as the standard build."""

from pathlib import Path
import shutil
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / "build/nb"
sys.path.insert(0, str(ROOT / "tools"))
import fast_check
from fast_check import CORE, FLAGS, CACHE, key


def replace(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"RT2 adapter anchor differs: {old}")
    return source.replace(old, new)


def evaluator():
    source = (ROOT / "tests/rt/variant_match.cpp").read_text(encoding="utf-8")
    source = replace(source, '#include "match.cpp"', '''#include "../../sim/private_player.h"
#include "../../tests/rt/match.cpp"''')
    source = replace(source, "  bool external, prefix;", """  bool external, prefix;
  bool identical;""")
    start = source.index("Move compare_at_root(")
    end = source.index("struct Trial", start)
    source = source[:start] + source[end:]
    start = source.index("  Move move(const State& state")
    end = source.index("\n};", start)
    source = source[:start] + """  Move move(const State& state,const DecisionHistory& treatment,
            PrivatePlayers& native,PrivatePlayers& zero,Rng& rng) const {
    const auto view=observe(state,state.to_move);
    Move old;
    native.choose(view,old);
    const auto ply=static_cast<size_t>(state.ply);
    if (branch.active && ply==branch.prefix.size()) {
      expect_value(state.to_move==focal,"forced divergence actor mismatch");
      return branch.forced;
    }
    if (branch.active && ply<branch.prefix.size())
      expect_value(old==branch.prefix[ply],"native v3 prefix diverged");
    if (branch.active || state.to_move!=focal) return old;
    auto shadow_rng=rng;
    Move next;
    const auto start=Clock::now();
    if (identical) zero.choose(view,next);
    else next=candidate.select(view,rules,treatment,shadow_rng);
    const auto ns=std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-start).count();
    std::cout<<"{\\"type\\":\\"rt\\",\\"ply\\":"<<state.ply<<",\\"actor\\":"<<view.viewer
             <<",\\"ns\\":"<<ns<<",\\"empty\\":0,\\"rollouts\\":0"
             <<",\\"old\\":["<<int(old.from)<<','<<int(old.to)<<"],\\"new\\":["<<int(next.from)<<','<<int(next.to)
             <<"],\\"old_type\\":\\""<<kind(view,old)<<"\\",\\"new_type\\":\\""<<kind(view,next)<<"\\"}"<<std::endl;
    return old;
  }""" + source[end:]
    source = replace(source, "  DecisionHistory before(state,trial.control.policy,trial.rules);",
                     "  PrivatePlayers native(true,trial.rules,true),zero(trial.identical && !trial.branch.active,trial.rules,true);")
    source = replace(source, "  DecisionHistory companions(state,trial.partner.policy,trial.rules);\n", "")
    source = replace(source, "trial.move(state,before,treatment,companions,streams[state.to_move])",
                     "trial.move(state,treatment,native,zero,streams[state.to_move])")
    source = replace(source, "    before.advance(last,state,event,trial.rules);", """    const PrivatePublicEvent public_event{state.ply,event.seat,event.move,event.outcome,
        event.revealed_mask,event.eliminated_mask,event.skipped_mask};
    native.observe(public_event);
    if (zero) zero.observe(public_event);""")
    source = replace(source, "    if (!trial.external) companions.advance(last,state,event,trial.rules);\n", "")
    source = replace(source, 'spec.at("prefix_only").boolean()},std::stoull(argv[2]));',
                     'spec.at("prefix_only").boolean(),candidate.policy.private_kind==DecisionKind::Private},'
                     'std::stoull(argv[2]));')
    path = WORK / "evaluator.cpp"
    path.write_text(source, encoding="utf-8")
    return path


def build(name, source):
    env = {name.upper(): value for name, value in fast_check.compiler_env().items()}
    driver = shutil.which("cl.exe", path=env["PATH"])
    if not driver:
        raise RuntimeError("MSVC cl.exe is unavailable")
    private_sources = sorted((ROOT / "private/v3_native").glob("*.cpp"))
    if not private_sources:
        raise RuntimeError("native v3 sources unavailable")
    objects = [CACHE / "obj" / key(p.as_posix())[:20] / p.with_suffix(".obj").name
               for p in (*CORE, *private_sources)]
    subprocess.run([driver, *FLAGS, "/O2", "/MT", str(source), *map(str, objects),
                    f"/Fe:{WORK / (name + '.exe')}"], cwd=WORK, env=env, check=True, timeout=120)


if __name__ == "__main__":
    WORK.mkdir(parents=True, exist_ok=True)
    build("diagnostic", ROOT / "tests/nb/diagnostic.cpp")
    build("evaluator", evaluator())
