"""Convert a DeepJunqi move checkpoint (e.g. junqi-policy-gen18118-obs256.pt, CC BY-NC-SA 4.0) into the P3B format
{config, state, provenance} used by tests/p3b (ppo.py, eval_vs.py). Output is DJ-derived: keep it out of any publication
unless shipped under CC BY-NC-SA 4.0 with attribution. Checks our CPU-feature wrapper reproduces DJ's own forward.

  dj_convert.py <dj.pt> <out.pt>
"""
import sys

import numpy as np
import torch

sys.path.insert(0, "D:/junqi-lab/tests/p3b")
import bench0b as B  # noqa: E402
from junqi import judge  # noqa: E402
from junqi.agent import four_dark_policy_inputs  # noqa: E402
import eval_vs  # noqa: E402

src, out = sys.argv[1], sys.argv[2]
ck = torch.load(src, map_location="cpu", weights_only=False)
mc = ck["model_config"]
cfg = dict(width=mc["width"], depth=mc["depth"], heads=mc["heads"], history_length=mc["history_length"],
           use_capture_counts=mc["use_capture_counts"])
ref = B.AtaraxosMoveNet(**cfg)
missing, unexpected = ref.load_state_dict(ck["model"], strict=False)
assert not unexpected, unexpected
torch.save(dict(config=cfg, state=ref.state_dict(), provenance=dict(source=src, license="CC BY-NC-SA 4.0", tag="DJ-derived",
                                                                     dj_update=ck.get("update"))), out)
# parity: DJ's own module forward (its features) vs our wrapper (CPU features)
ours = eval_vs.load_net(out)
ref.eval()
g = judge.game_from_layouts(judge.random_layouts(5), first=0, direction=1)
rng = np.random.default_rng(0)
worst = 0.0
for t in range(40):
    view, acts, jids = four_dark_policy_inputs(g, cfg["history_length"])
    obs = {k: torch.from_numpy(np.asarray(v)[None]) for k, v in view.items()}
    legal = torch.from_numpy(np.asarray(acts, np.int64)[None])
    with torch.no_grad():
        a = ref(obs, legal, return_outcome_logits=True)[0]
    cpu = {k: torch.from_numpy(np.asarray(view[k])[None].astype(np.int64) if np.asarray(view[k]).dtype in (np.uint16, np.int16, np.int32)
                               else np.asarray(view[k])[None]) for k in eval_vs.KEYS}
    o = {"_board": B.board_features(cpu), "global": cpu["global"].float(), "capture_counts": obs["capture_counts"], "history": cpu["history"]}
    with torch.no_grad():
        b = ours(o, legal, return_outcome_logits=True)[0]
    worst = max(worst, float((a - b).abs().max()))
    g.step(int(jids[int(rng.integers(len(jids)))]), canonical=True)
    if g.done:
        break
print(dict(out=out, config=cfg, missing=list(missing), max_logit_diff=worst))
