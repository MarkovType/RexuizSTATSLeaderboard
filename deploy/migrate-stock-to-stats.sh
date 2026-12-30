#!/bin/sh
# migrate-stock-to-stats.sh — turn a fresh stock Rexuiz server install into a DM-stats server.
# Usage: ./migrate-stock-to-stats.sh <stock-install-dir> [<stats-build-dir>]
#   stock-install-dir : dir populated by the official update.sh (contains server/, data/, linux-bins/)
#   stats-build-dir   : dir containing the built rexuiz-dedicated + libd0_*.so (default: stats root next to this script)
set -eu
STOCK="$1"
SRC="${2:-${STATS_DIR:-$(cd "$(dirname "$0")/.." && pwd)}}"
[ -d "$STOCK/data" ] || { echo "no data/ in $STOCK — run update.sh first" >&2; exit 1; }
[ -x "$SRC/rexuiz-dedicated" ] || { echo "no rexuiz-dedicated in $SRC" >&2; exit 1; }

cp "$SRC/rexuiz-dedicated" "$STOCK/linux-bins/x86_64/rexuiz-dedicated"
cp "$SRC"/libd0_*.so* "$STOCK/linux-bins/x86_64/"
cp "$SRC/data"/cl_1vs1-*.pk3 "$STOCK/data/" 2>/dev/null || true
cp "$SRC/data/1vs1.dat" "$STOCK/data/" 2>/dev/null || true
cp "$SRC/data/1vs1.cfg" "$STOCK/data/" 2>/dev/null || true   # sv_progs 1vs1.dat — without it the mod (dmstats) never loads
grep -q "^exec 1vs1.cfg" "$STOCK/data/server.cfg" 2>/dev/null || sed -i '1i exec 1vs1.cfg' "$STOCK/data/server.cfg"
# enable stats inside 1vs1.cfg (it resets sv_dm_stats* after server.cfg)
sed -i 's/^set sv_dm_stats 0$/set sv_dm_stats 1/; s/^set sv_dm_stats_url ""$/set sv_dm_stats_url "http:\/\/179.237.110.37:81\/api\/matches"/' "$STOCK/data/1vs1.cfg" 2>/dev/null || true
# csqc progname fix pk3 (wins over base rexuiz.pk3)
if [ -f "$SRC/data/zzz-csqc-fix.pk3" ]; then cp "$SRC/data/zzz-csqc-fix.pk3" "$STOCK/data/"; fi
# CA public key for engine-side key ops
if [ -f "$SRC/data/server_1.d0pk" ]; then cp "$SRC/data/server_1.d0pk" "$STOCK/data/server_1.d0pk"; elif [ -f "$SRC/server_1.d0pk" ]; then cp "$SRC/server_1.d0pk" "$STOCK/data/server_1.d0pk"; fi  # CA public key -> engine slot 1
# server.cfg stats lines (append if missing)
grep -q "^sv_dm_stats " "$STOCK/data/server.cfg" 2>/dev/null || cat >> "$STOCK/data/server.cfg" <<'CFG'
sv_dm_stats 1
set sv_dm_stats_keyid 0
set sv_dm_stats_url "http://179.237.110.37:81/api/matches"
set sv_dm_stats_send_ip 1
CFG
chmod +x "$STOCK"/server/*linux* "$STOCK"/linux-bins/x86_64/rexuiz-dedicated
echo "migrated $STOCK — next: ./first-run.sh $STOCK  (generates server_0.d0si + prints fingerprint)"
