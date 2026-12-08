"""Emit one faulty response after consuming a valid init and turn."""
import json
import sys
from time import sleep


mode = sys.argv[1]
json.loads(sys.stdin.readline())
turn = json.loads(sys.stdin.readline())
if mode == "crash":
    sys.exit(3)
if mode == "timeout":
    sleep(5)
elif mode == "oversized":
    print("{" + (" " * 300_000) + "}", flush=True)
elif mode == "duplicate":
    print('{"type":"act","type":"act"}', flush=True)
else:
    reply = {key: turn[key] for key in ("version", "episode", "actor", "ply")}
    if mode == "wrong-turn":
        reply["ply"] += 1
    print(json.dumps(dict(reply, type="act", move=turn["legal"][0] if mode == "wrong-turn" else [0, 0])),
          flush=True)
