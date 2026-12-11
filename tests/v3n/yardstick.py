"""Run and audit the frozen protocol-v1 yardstick without its clock cutoff."""

from pathlib import Path
import runpy
import sys


SOURCE = Path(__file__).resolve().parents[2] / "build/private/grandmaster_v3.py"


def main():
    v3 = runpy.run_path(str(SOURCE))
    player = v3["GrandmasterV3"]
    choose = player.choose
    observe_event = player.observe_event

    def checked_event(self, event):
        try:
            observe_event(self, event)
        except Exception as error:
            raise SystemExit("v3 public event raised an exception") from error
        if self.sync_broken:
            raise SystemExit("v3 lost public event synchronization")

    def checked_choose(self, turn, use_clock=True):
        if (use_clock or self.protocol_version != 1 or self.has_own_opening or
                self.budget_ms != 1000 or not self.match_ok or not self.topology_ok or
                self.turn_order != (0, 3, 2, 1)):
            raise SystemExit("v3 unexpected probe configuration")
        try:
            move = choose(self, turn, use_clock=use_clock)
        except Exception as error:
            raise SystemExit("v3 choice raised an exception") from error
        if (self.sync_broken or self.cursor != turn["ply"] or not self.first_turn_synced):
            raise SystemExit("v3 lost turn synchronization")
        if move not in turn["legal"]:
            raise SystemExit("v3 returned an illegal move")
        return move

    player.observe_event = checked_event
    player.choose = checked_choose
    v3["run"](sys.stdin, sys.stdout, use_clock=False)


if __name__ == "__main__":
    main()
