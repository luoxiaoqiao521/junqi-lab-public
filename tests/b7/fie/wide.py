"""Extended split 0 only. Keep the historical cache and all holdout guards intact."""
from dispatch import BASE,FENCE,now,read
from extend import BATCHES

NEW=[('ex'+str(a),'j0',a,b) for a,b in BATCHES]
ORIGINAL=['tr12','tr04','tr2','tr3','tr4']
PARTS=ORIGINAL+[x[0] for x in NEW]


def budget(stage):
    # 4 x 176.42 s (pace02, twice the data for two members) + two times
    # 30.28 s final scoring (a01vote) + calibration and cache integrity.
    # New tape: ~155 s from the 3000-game tail plus ~65 s parallel caches.
    import math
    required,limit={'more':(220+795,6),'refit':(795,40)}[stage]
    left=(FENCE-now()).total_seconds()
    if left<required:
        raise RuntimeError(f'{stage}: insufficient offline window for a complete result')
    # guard.py also enforces the exact UTC deadline while the lock is held.
    return min(limit,math.ceil(left/60))


def expanded_windows(names):
    if names!=PARTS:
        raise ValueError('only the frozen train prefix is eligible')
    for name,group,lo,hi in NEW:
        meta=read(BASE/'raw'/(name+'.json'))
        assert (meta['group'],meta['first'],meta['end'])==(group,lo,hi)
        assert meta['prefix'] and meta['move_bytes']==2 and meta['games_missing_third']==0


def training(cfg):
    from cache import Data
    if cfg.get('games')!=9200:
        return Data(cfg['parts'],'train')
    expanded_windows(cfg['parts'])
    train=Data(cfg['parts'],'train',readonly=True)
    for obj,(name,_,lo,hi) in zip(train.parts[len(ORIGINAL):],NEW,strict=True):
        assert obj.name==name
        assert set(obj.keys[:,0].tolist())==set(range(lo,hi))
    assert train.games==9200
    return train
