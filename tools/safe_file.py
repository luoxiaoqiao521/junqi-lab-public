"""Write a file so that a crash, a full disk or a reader in between never sees half of it: write beside it, then replace."""
import json
import os
import time
from pathlib import Path


def write_text(path, text):
    path = Path(path)
    part = path.with_name(f"{path.name}.{os.getpid()}.part")
    try:
        with open(part, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        for wait in (.05, .2, .5, 1, 0):  # Windows refuses to replace a file while another process reads it
            try:
                return os.replace(part, path)
            except PermissionError:
                if not wait:
                    raise
                time.sleep(wait)
    finally:
        part.unlink(missing_ok=True)


def write_json(path, value, indent=1):
    write_text(path, json.dumps(value, ensure_ascii=False, indent=indent))
