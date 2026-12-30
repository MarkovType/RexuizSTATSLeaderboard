#!/bin/sh
# first-run.sh — one-time onboarding of a freshly built stats server:
#  1. runs the server briefly with crypto_keygen in autoexec.cfg against the CA service
#  2. prints the server fingerprint and copies server_0.d0si into the basedir
#  3. removes autoexec.cfg
# Usage: ./first-run.sh [server-dir] [ca-url]
#   defaults: stats dir, CA at $STATS_VPS (default http://179.237.110.37:18080)
set -u
DEST="${1:-${STATS_DIR:-$(cd "$(dirname "$0")" && pwd)}}"
CAURL="${2:-${STATS_VPS:-http://179.237.110.37:18080}/?ca=0&key=}"
# stats-root binary only; linux-bins/x86_64 is reserved for bot launchers (stock layout)
BIN="$DEST/rexuiz-dedicated"
[ -x "$BIN" ] || { echo "no rexuiz-dedicated in $DEST — run build-rexuiz-server-stats-enabled.sh first" >&2; exit 1; }
[ -f "$DEST/data/server_1.d0pk" ] || { echo "missing $DEST/data/server_1.d0pk (CA public key) — copy dm-stats-ca/stats_ca-public.d0pk there" >&2; exit 1; }

cd "$DEST"
export LD_LIBRARY_PATH="$PWD${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
printf 'crypto_keygen 1 %s\n' "$CAURL" > data/autoexec.cfg  # keygen against slot 1 (CA pubkey server_1.d0pk); server's own signed ID also lands in slot 1
echo "running keygen against $CAURL (60s timeout)..."
timeout 60 "$BIN" -basedir "$PWD" -dedicated -port 0 > first-run.log 2>&1 || true
rm -f data/autoexec.cfg

FP=$(grep -oE "public key fingerprint: [A-Za-z0-9+/=]+" first-run.log | tail -1 | awk '{print $4}')
grep -E "Received signature|Saved to key|Error response" first-run.log | tail -3
if [ -z "$FP" ]; then
    echo "ERROR: no fingerprint found in first-run.log" >&2; exit 1
fi
# keygen saves to the engine userdir; copy into the basedir
KEYSRC=""
for c in "$DEST/data/server_1.d0si" "$PWD/data/server_1.d0si"; do
    [ -f "$c" ] && KEYSRC="$c" && break
    [ -f "$c" ] && [ -s "$c" ] && KEYSRC="$c" && break
done
# also scan homedir variants
if [ -z "$KEYSRC" ]; then
    KEYSRC=$(find "$DEST/data" -name server_1.d0si -size +0c 2>/dev/null | head -1)
fi
if [ -n "$KEYSRC" ]; then
    cp "$KEYSRC" "$DEST/data/server_1.d0si"
    echo "copied $KEYSRC -> $DEST/data/server_1.d0si"
else
    echo "ERROR: data/server_1.d0si not found — check first-run.log" >&2; exit 1
fi
echo
echo "SERVER FINGERPRINT: $FP"
echo "Register on the stats host:  DM_STATS_FPS=\"$FP=<Label>\" in .env, then restart dm_ingest."
