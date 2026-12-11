"""Build test-only adaptations of the fixed-role CCW fixtures."""

import os
from shutil import which
import subprocess
import sys

from fast_check import CORE, FLAGS, compiler_env


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"fixture anchor changed: {old}")
    return source.replace(old, new, 1)


def t1_source(source):
    source = replace_once(source, "const int actor=test%kSeats,enemy=(actor+1)%kSeats;",
                          """const cw_test::Mirror mirror;
  const int actor=cw_test::mirror_seat(test%kSeats),enemy=next_seat(actor,rules);
  const auto point=[](int seat,int row,int col) { return c5::point(seat,row,4-col); };""")
    return replace_once(source, "auto a=c5::two_flags(actor);",
                        "auto a=mirror.state(c5::two_flags(test%kSeats));")


def hb_source(source):
    source = replace_once(source, "  rules.ccw=true;",
                          '  expect_value(!rules.ccw,"HB mirror requires CW rules");')
    source = replace_once(source, "  const auto trap=make_trap(partner,false), bright=make_trap(partner,true);",
                          """  const cw_test::Mirror mirror;
  auto trap=make_trap(partner,false), bright=make_trap(partner,true);
  for (auto* fixture:{&trap,&bright}) {
    for (auto& root:fixture->roots) root=mirror.state(root);
    fixture->risky=mirror.move(fixture->risky);
    fixture->draw=mirror.move(fixture->draw);
    fixture->left=mirror.node(fixture->left);
    fixture->right=mirror.node(fixture->right);
  }""")
    return replace_once(source,
                        "const Move protect{point(0,4,2),point(0,4,seen.rank_at(bright.left)==Flag?1:3)};",
                        """const auto protect=mirror.move(
          Move{point(0,4,2),point(0,4,seen.rank_at(bright.left)==Flag?1:3)});""")


def compiler(work, core):
    env = os.environ | {name.upper(): value for name, value in compiler_env().items()}
    driver = which("cl.exe", path=env["PATH"])
    if driver is None:
        raise ValueError("MSVC cl.exe is unavailable")

    def compile_fixture(source, executable, includes=()):
        command = [driver, *FLAGS, "/MT", "/O2", *(f"/I{path}" for path in includes),
                   *map(str, core), str(source), f"/Fe:{executable}"]
        result = subprocess.run(command, env=env, cwd=work, capture_output=True, timeout=180)
        if result.returncode:
            print((result.stdout + result.stderr).decode("utf-8", "replace"), file=sys.stderr)
            raise ValueError(f"could not compile {source.name}")
    return compile_fixture


def build(root, work):
    compile_fixture = compiler(work, CORE)
    for name, original, adapt in (
        ("t1", root / "tests/p0_3b_certified_win.cpp", t1_source),
        ("hb", root / "tests/inv/hb_fusion.cpp", hb_source),
    ):
        native = work / f"{name}.cpp"
        native.write_text('#include "mirror.h"\n' + adapt(original.read_text(encoding="utf-8")),
                          encoding="utf-8")
        compile_fixture(native, work / f"{name}.exe", (root / "tests/cw", original.parent))
    compile_fixture(root / "tests/cw/ladder.cpp", work / "ladder.exe")


def build_rt(rt, work):
    core = tuple(rt / file.relative_to(file.parent.parent) for file in CORE)
    executable = work / "rt_isolation.exe"
    compiler(work, core)(rt / "tests/rt/match.cpp", executable)
    return executable
