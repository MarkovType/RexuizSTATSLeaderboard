# ============================================================
# watcher/watcher.py — forwards JSONL fallback files to the ingest
# API. Tails <data>/dm_stats_pending.jsonl, POSTs each line to
# /api/matches, and truncates the file on success.
#
# Usage:
#   python watcher.py [path-to-jsonl] [ingest-url] [api-key]
# ============================================================

import json
import os
import sys
import time
from pathlib import Path

import requests

DEFAULT_FILE = Path(
    os.environ.get(
        "DM_STATS_FALLBACK",
        str(Path.home() / "games/rexuiz-test/data/dm_stats_pending.jsonl"),
    )
)
URL = os.environ.get("DM_STATS_URL", "http://127.0.0.1:5000/api/matches")
KEY = os.environ.get("DM_STATS_KEY", "devkey1")
POLL = 5


def forward(line):
    try:
        payload = json.loads(line)
    except json.JSONDecodeError:
        return True  # drop malformed line
    payload.setdefault("key", KEY)
    try:
        r = requests.post(URL, json=payload, timeout=15)
        return r.status_code in (200,)
    except requests.RequestException:
        return False


def main():
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_FILE
    url = sys.argv[2] if len(sys.argv) > 2 else URL
    print(f"watching {path} -> {url}")
    while True:
        if path.exists():
            lines = path.read_text(encoding="utf-8").splitlines()
            kept = [l for l in lines if l.strip() and not forward(l)]
            path.write_text("\n".join(kept) + ("\n" if kept else ""), encoding="utf-8")
        time.sleep(POLL)


if __name__ == "__main__":
    main()
