"""Watch the frozen player's native run loop from the outside."""

import runpy
import sys


def main(path):
    module = runpy.run_path(path)
    player = module["GrandmasterV3"]
    choose = player.choose
    observe_event = player.observe_event

    def checked_observe(self, event):
        try:
            observe_event(self, event)
        except Exception as error:
            raise SystemExit(5) from error
        if self.sync_broken:
            raise SystemExit(6)

    def checked_choose(self, turn, use_clock=True):
        try:
            move = choose(self, turn, use_clock)
        except Exception as error:
            raise SystemExit(7) from error
        if (self.sync_broken or self.cursor != turn["ply"] or not self.first_turn_synced
                or self.turn_order != (0, 3, 2, 1)):
            raise SystemExit(8)
        if not isinstance(move, list) or move not in turn["legal"]:
            raise SystemExit(9)
        return move

    player.observe_event = checked_observe
    player.choose = checked_choose
    module["run"](sys.stdin, sys.stdout)


if __name__ == "__main__":
    main(sys.argv[1])
