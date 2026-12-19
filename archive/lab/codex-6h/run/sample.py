"""Exactly 500 common, outcome-independent decisions from all 400 fresh h4 games."""
from pathlib import Path
import json
import random
import sys

SEED = 93480121


def sample(records):
    by_game = {r['index']:r['plies'] for r in records}
    ids = list(range(2000,2400))
    assert len(records)==400 and sorted(by_game)==ids and min(by_game.values())>=2
    rng = random.Random(SEED)
    extra = set(rng.sample(ids,100))
    cases = [(i,t) for i in ids for t in rng.sample(range(by_game[i]),1+int(i in extra))]
    rng.shuffle(cases)
    assert len(cases)==len(set(cases))==500
    return cases


if __name__=='__main__':
    games = [json.loads(x) for x in Path(sys.argv[1]).read_text().splitlines()]
    for i,t in sample(games):
        print('h4',i,t)
