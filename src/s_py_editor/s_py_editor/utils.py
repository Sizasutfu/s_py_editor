"""Settings file and git helpers."""

import os
import json

from .config import CONFIG_PATH


# ---------- Settings / helpers ----------

def load_settings():
    try:
        with open(CONFIG_PATH, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_settings(data):
    try:
        with open(CONFIG_PATH, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2)
    except OSError:
        pass


def find_git_branch(start):
    d = os.path.abspath(start)
    while True:
        head = os.path.join(d, '.git', 'HEAD')
        if os.path.isfile(head):
            try:
                with open(head, 'r', encoding='utf-8') as f:
                    ref = f.read().strip()
            except OSError:
                return None
            if ref.startswith('ref:'):
                return ref.split('refs/heads/', 1)[-1]
            return ref[:7]
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent
