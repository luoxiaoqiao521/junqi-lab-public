"""Each phase runs under block.py with its own shared CPU lock."""
import os
import sys
from fifth_data import F, OUT, LEDGER, metadata, rows, run_stage, validate
from fifth_panel import ceiling, controls, panel


def main(phase):
    if OUT.name!="rv2-cycle5" or "FG_DEADLINE" not in os.environ:
        sys.exit("use forge.py fifth --id PHASE")
    validate(F)
    metadata()
    if phase=="prepare":
        for label,action in (("controls",controls),("ceiling",ceiling),("panel",panel)):
            if label not in [r["stage"] for r in rows(LEDGER)]:
                run_stage(label,action)
    elif phase=="carry":
        from fifth_race import carry
        carry()
    else:
        from fifth_race import screen, confirm, sealed
        run_stage(phase,{"screen":screen,"confirm":confirm,"sealed":sealed}[phase])


if __name__=="__main__":
    main(sys.argv[1])
