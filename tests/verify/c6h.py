"""C6H format-R gate receipt. Code 1 means a scientific gate failed, 2 means missing evidence."""
from pathlib import Path
import json
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[2]
LAB=ROOT/'archive/lab/codex-6h/run'
WORK=ROOT/'build/c6h'


def load(path):
    return json.loads(path.read_bytes())


def check(name):
    result=subprocess.run([sys.executable,'-B',str(LAB/name)],cwd=ROOT,capture_output=True,check=True)
    return json.loads(result.stdout)


def receipt():
    evidence=check('verify.py')
    paired=check('attribution_check.py')
    repeated=check('joint_check.py')
    leaf=load(WORK/'gate.json')
    attribution=load(WORK/'belief/report.json')
    joint=load(WORK/'joint/gate.json')
    probe=load(WORK/'joint/probe.json')
    arena=load(WORK/'joint-screen.json')
    gates=dict(evidence=evidence['checked'],ol1_speed=load(WORK/'speed1.json')['us']<=29,
               ol1_offline=leaf['rel']<=-.015 and leaf['ci_rel'][1]<0,
               paired_attribution=paired['paired_estimates_and_SE'] and attribution['decision']['selected']=='0',
               joint_offline=joint['gate'] and repeated['offline'],
               isolation=probe['isolation']==probe['repeat']==48 and probe['visible_changed']>0,
               activation=probe['rate']>=.05 and probe['games_changed']>32,
               fixed_screen=arena['pairs']==200 and arena['games']==400 and sum(repeated['pair_histogram'])==200)
    return dict(gates=gates,ol1_loss_rel=leaf['rel'],joint_over_runner=attribution['arms']['0']['over_ru']['value'],
                joint_loss_rel=[joint[k]['rel'] for k in ('changed','unchanged')],move_change=probe['rate'],
                score=arena['score'],SE=arena['se'],promotion=False,hashes=load(LAB/'checksums.json'))


if __name__=='__main__':
    try:
        result=receipt()
    except (OSError,ValueError,KeyError,subprocess.CalledProcessError) as error:
        print(json.dumps(dict(gates=dict(evidence=False),error=type(error).__name__)))
        sys.exit(2)
    print(json.dumps(result,allow_nan=False))
    sys.exit(0 if all(result['gates'].values()) else 1)
