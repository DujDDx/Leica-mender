"""Append-only log of everything that was backed up, built, written and checked.  One JSON object per line."""
import json
import os
import time


class Audit:
    def __init__(self, path):
        self.path = path

    def add(self, action, **details):
        entry = {'time': time.strftime('%Y-%m-%dT%H:%M:%S%z'), 'action': action, **details}
        line = json.dumps(entry, ensure_ascii=False, sort_keys=True, default=str) + '\n'
        with open(self.path, 'a', encoding='utf-8') as f:
            f.write(line)
            f.flush()
            os.fsync(f.fileno())
        return entry

    def entries(self, last=None):
        if not os.path.exists(self.path):
            return []
        with open(self.path, encoding='utf-8') as f:
            out = [json.loads(line) for line in f if line.strip()]
        return out[-last:] if last else out
