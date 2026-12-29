#!/bin/sh
# start-rexuiz-server.sh — start the built DM-stats server from /jeux/Rexuiz/stats
# (override the dir with $1). Runs in the foreground; pass -d to background.
set -u
DEST="${1:-${STATS_DIR:-$(cd "$(dirname "$0")/../../stats" 2>/dev/null && pwd || echo /run/media/system/jeux/Rexuiz/stats)}}"
BG=0
for a in "$@"; do
    case "$a" in
        -d) BG=1 ;;
        /*) DEST="$a" ;;
    esac
done
[ -x "$DEST/rexuiz-dedicated" ] || { echo "no rexuiz-dedicated in $DEST — run build-rexuiz-server-stats-enabled.sh first" >&2; exit 1; }
cd "$DEST"
export LD_LIBRARY_PATH="$PWD${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
if [ "$BG" = 1 ]; then
    nohup ./rexuiz-dedicated -basedir "$PWD" -dedicated +map "${MAP:-q1dm4_rex_v2}" >> server-console.log 2>&1 &
    echo "started in background, pid $!, log: $DEST/server-console.log"
else
    exec ./rexuiz-dedicated -basedir "$PWD" -dedicated +map "${MAP:-q1dm4_rex_v2}"
fi
