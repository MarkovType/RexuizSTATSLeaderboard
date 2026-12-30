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
# binary resolution: stats-root layout first, then a migrated stock install layout.
# NOTE: only the x86_64 linux-bins path is supported (other arches are not built here).
BIN="$DEST/rexuiz-dedicated"
[ -x "$BIN" ] || BIN="$DEST/linux-bins/x86_64/rexuiz-dedicated"
[ -x "$BIN" ] || { echo "no rexuiz-dedicated in $DEST (nor linux-bins/x86_64) — run build/migrate first" >&2; exit 1; }
cd "$DEST"
export LD_LIBRARY_PATH="$PWD${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
[ -d "$DEST/linux-bins" ] && export LD_LIBRARY_PATH="$PWD/linux-bins/x86_64:$LD_LIBRARY_PATH"
if [ "$BG" = 1 ]; then
    nohup "$BIN" -basedir "$PWD" -dedicated +map "${MAP:-aggressor}" >> server-console.log 2>&1 &
    echo "started in background, pid $!, log: $DEST/server-console.log"
else
    exec "$BIN" -basedir "$PWD" -dedicated +map "${MAP:-aggressor}"
fi
