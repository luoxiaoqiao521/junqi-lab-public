"""Standalone Python 3 arena template. Choose a legal action using only the turn."""
import json
import sys


def choose(turn, history):
    return turn["legal"][0]


def consume_events(message, history):
    for event in message["events"]:
        if event[0] != len(history) + 1:
            raise ValueError("missing, repeated or out-of-order public event")
        history.append(event)
    if len(history) != message["ply"]:
        raise ValueError("public event sequence does not reach the current ply")


def run(reader, writer):
    init = json.loads(reader.readline())
    version = init["version"]
    if init["type"] != "init" or type(version) is not int or version not in (1, 2):
        raise ValueError("unsupported arena protocol")
    if ("own_opening" in init) != (version == 2):
        raise ValueError("opening does not match arena version")
    history = []
    for line in reader:
        message = json.loads(line)
        if message["version"] != version or message["episode"] != init["episode"]:
            raise ValueError("wrong arena episode")
        consume_events(message, history)
        if message["type"] == "match_end" and message["seat"] == init["seat"]:
            return
        if message["type"] != "turn" or message["actor"] != init["seat"]:
            raise ValueError("wrong arena seat")
        reply = {key: message[key] for key in ("version", "episode", "actor", "ply")}
        print(json.dumps(dict(reply, type="act", move=choose(message, history))), file=writer, flush=True)
    raise ValueError("missing match_end")


if __name__ == "__main__":
    run(sys.stdin, sys.stdout)
