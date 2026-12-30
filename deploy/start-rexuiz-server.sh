#!/bin/sh
# start-rexuiz-server.sh — start the built DM-stats server from the stats root (two levels up)
# (override the dir with $1). Runs in the foreground; pass -d to background.
set -u
DEST="${1:-${STATS_DIR:-$(cd "$(dirname "$0")" && pwd)}}"
BG=0
for a in "$@"; do
    case "$a" in
        -d) BG=1 ;;
        /*) DEST="$a" ;;
    esac
done
# NOTE: the stats-root ./rexuiz-dedicated is the only supported server binary here.
# linux-bins/x86_64 is kept only for bot launchers (stock layout).
[ -x "$DEST/rexuiz-dedicated" ] || { echo "no rexuiz-dedicated in $DEST — run build-rexuiz-server-stats-enabled.sh first" >&2; exit 1; }
cd "$DEST"
export LD_LIBRARY_PATH="$PWD${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
BOTS="${BOTS:-3}"
ARGS="-basedir $PWD -dedicated +map ${MAP:-aggressor}"
for i in $(seq 1 "$BOTS"); do ARGS="$ARGS +bot_add 1"; done
if [ "$BG" = 1 ]; then
    nohup ./rexuiz-dedicated $ARGS >> server-console.log 2>&1 &
    echo "started in background, pid $! ($BOTS bots), log: $DEST/server-console.log"
else
    exec ./rexuiz-dedicated $ARGS
fi
