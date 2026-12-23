"""Challenger, shared parts. Public material only: DeepJunqi engine, gen18118, belief v4, its public layout table."""
import csv, sys
import numpy as np
sys.path[:0] = ["D:/junqi-dj", "D:/junqi-dj/src", "D:/junqi-dj/build"]
W = "D:/junqi-lab/build/quarantine/deepjunqi/weights/"
NET, V4 = W + "junqi-policy-gen18118-obs256.pt", W + "junqi-belief-v4-best.pt"
MINE, BOMB, FLAG = 9, 10, 11
STOCK = np.array([3, 3, 3, 2, 2, 2, 2, 1, 1, 3, 2, 1])

def public_layouts():
    with open("D:/junqi-dj/docs/assets/layout-rates.csv", encoding="utf-8") as f:
        r = list(csv.DictReader(f))
    return np.array([[int(k) for k in x["pieces"].split()] for x in r], np.uint8), np.array([float(x["win_rate"]) + .5 * int(x["draws"]) / int(x["appearances"]) for x in r])

def legal(y):
    y = np.asarray(y)
    return bool((np.bincount(y, minlength=12) == STOCK).all() and (y[:5] != BOMB).all() and (np.flatnonzero(y == MINE) >= 15).all() and np.flatnonzero(y == FLAG)[0] in (21, 23))

def policy(device):
    from junqi.agent import CheckpointPolicy
    return CheckpointPolicy(NET, device, True, precision="bf16" if device == "cuda" else "fp32")
