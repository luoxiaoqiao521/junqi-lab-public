"""Compile the continuation fixture for both native and frozen v3 lineups."""

import rt2_followup as follow

rt = follow.rt
ROOT = follow.probe.ROOT
WORK = follow.probe.WORK / "variants"
NATIVE = {"t1": rt.STUDENT, "heuristic-3-all": "heuristic-3-all"}


def build():
    WORK.mkdir(parents=True, exist_ok=True)
    rt.WORK = WORK
    rt.build("tests/rt/variant_match.cpp", WORK / "variant_harness.exe")


class Game(follow.Followup):
    def __init__(self, seed, focal, spec, lineup):
        super().__init__(seed, focal, spec)
        self.lineup = lineup
        self.command[5] = NATIVE.get(lineup, lineup)
        self.identity["companions"] = lineup

    def start_players(self, stack, init):
        if self.lineup == "v3":
            return super().start_players(stack, init)
        return {}
