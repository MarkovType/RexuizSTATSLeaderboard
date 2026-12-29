# ============================================================
# watcher/watcher.py — forwards JSONL fallback files to the ingest
# API. Tails <data>/dm_stats_pending.jsonl, POSTs each line to
# /api/matches with an X-Signature HMAC-SHA256 header (the key
# itself is never sent), and truncates the file on success.
#
# A sidecar <file>.sig holds one hex signature per line, written by
# the game server; if absent, the watcher signs with DM_STATS_KEY.
#
# Usage:
#   python watcher.py [path-to-jsonl] [ingest-url]
# Env: DM_STATS_FALLBACK, DM_STATS_URL, DM_STATS_KEY
# ============================================================

import hashlib
import hmac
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


def sign(body: bytes, key: str) -> str:
    return hmac.new(key.encode(), body, hashlib.sha256).hexdigest()


def forward(line: str, sig: str | None):
    body = line.encode()
    if not sig:
        sig = sign(body, KEY)
    try:
        json.loads(line)  # sanity: must be valid JSON
    except json.JSONDecodeError:
        return True  # drop malformed line
    try:
        r = requests.post(
            URL,
            data=body,
            headers={"Content-Type": "application/json", "X-Signature": sig},
            timeout=15,
        )
        return r.status_code in (200,)
    except requests.RequestException:
        return False


def main():
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_FILE
    url = sys.argv[2] if len(sys.argv) > 2 else URL
    sig_path = path.with_suffix(path.suffix + ".sig")
    print(f"watching {path} -> {url}")
    while True:
        if path.exists():
            lines = [l for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
            sigs = (
                sig_path.read_text(encoding="utf-8").splitlines()
                if sig_path.exists()
                else []
            )
            kept = []
            for i, l in enumerate(lines):
                s = sigs[i] if i < len(sigs) else None
                if not forward(l, s):
                    kept.append(l)
            path.write_text("\n".join(kept) + ("\n" if kept else ""), encoding="utf-8")
            if not kept and sig_path.exists():
                sig_path.unlink()
        time.sleep(POLL)


if __name__ == "__main__":
    main()
