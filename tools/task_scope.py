"""Select a worktree-local ticket and read its scope declaration."""

import json
import os
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[1]
TASK_DIR = 'ops/tasks'


def load_task(root=ROOT, ticket=None):
    folder = root / TASK_DIR
    ticket = ticket or os.environ.get('JUNQI_TICKET')
    if ticket is None:
        files = sorted(folder.glob('*.json'))
        if len(files) != 1:
            raise ValueError('Select a ticket with --ticket or JUNQI_TICKET')
        ticket = files[0].stem
    if not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', ticket):
        raise ValueError('Invalid ticket ID')
    task = json.loads((folder / f'{ticket}.json').read_text(encoding='utf-8-sig'))
    if task['id'] != ticket:
        raise ValueError('Ticket ID does not match its filename')
    return task
