"""Check that the standalone SDK template consumes one turn and the closing event."""
from io import StringIO
import json

from player import run


def main():
    header = dict(version=1, episode=1)
    rows = [
        dict(header, type="init", seat=2),
        dict(header, type="turn", actor=2, ply=1, legal=[[1, 2]], events=[[1, 0, 2, 3, 0, 0, 0, 0]]),
        dict(header, type="match_end", seat=2, ply=2, events=[[2, 2, 1, 2, 0, 0, 0, 0]]),
    ]
    output = StringIO()
    run(StringIO("\n".join(map(json.dumps, rows))), output)
    if json.loads(output.getvalue()) != dict(header, type="act", actor=2, ply=1, move=[1, 2]):
        raise ValueError("unexpected SDK response")
    rows[2]["events"] = []
    try:
        run(StringIO("\n".join(map(json.dumps, rows))), StringIO())
    except ValueError:
        return
    raise ValueError("SDK accepted missing closing event")


if __name__ == "__main__":
    main()
