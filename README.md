# Rexuiz STATS Leaderboard

Deathmatch statistics & leaderboard for Rexuiz servers, modeled on
[RexuizCTSLeaderboard](https://github.com/MarkovType/RexuizCTSLeaderboard).
Unlike CTS (poll a static page), DM produces **events**: each game server
accumulates per-player stats during a match and pushes a JSON report to an
ingest API at match end; a read-only website renders the resulting SQLite DB.

## Components

| Path | What |
|---|---|
| `../1vs1/` (fork: `github.com/MarkovType/1vs1`) | game mod with the `dmstats` module (`qcsrc/server/dmstats.qc`) |
| `../DarkPlacesRM/`, `../rexuiz/` | engine + packaging to build `rexuiz-dedicated` |
| `app/ingest.py` | **only DB writer**: `POST /api/matches` (port 5000), d0_blind_id detached-signature auth (`X-D0-Blind-ID-Detached-Signature`, verified against the registered public-key fingerprint — no secret is ever sent), dedup, Elo ratings |
| `app/ratings.py`, `app/alias_merger.py` | rating recomputation, alias merging |
| `website/app.py` | read-only Flask UI (port 5001) |

## Run (stats host)

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
export DM_STATS_FPS="<server-pubkey-fingerprint>=Server One"   # see "Keys" below
export DM_STATS_SALT="<random secret>"
.venv/bin/python app/ingest.py            # http://127.0.0.1:5000
.venv/bin/python website/app.py           # http://127.0.0.1:5001
```

Pages: `/` home (champions, recent matches), `/matches`, `/match/<id>`,
`/leaderboard?gametype=`, `/players`, `/player/<id>` (incl. K/D graph),
`/maps`, `/map/<name>`.
All list pages accept combined filters: `?server=<key_id|all>&gametype=<gt>&profile=<g_profile>`
(server key id = d0_blind_id fingerprint; profile = the mod's `g_profile`, e.g. akimbo, bestakimbo).
Default is all servers / all modes / all profiles.

## Build & run (game server)

```bash
# gmqcc (QuakeC compiler) — once per build host
cd ../rexuiz/gmqcc && make
# game mod
cd ../1vs1 && make QCC=../rexuiz/gmqcc/gmqcc        # -> 1vs1.dat, cl_1vs1-*.pk3, 1vs1.cfg, menu.dat
# NOTE: cl_1vs1.dat is the CLIENT csprogs (csprogs.dat from qcsrc/client), 1vs1.dat the server progs.
# If you edited server code, rebuild BOTH and repackage the pk3 so client and server match:
#   cd ../1vs1 && rm -f cl_1vs1-*.pk3 cl_1vs1.dat && cp 1vs1.dat cl_1vs1.dat && make QCC=... cl.pk3
# (the pk3 name embeds the dat's timestamp+md5; delete old cl_1vs1-*.pk3 first, and delete any
#  stale cl_1vs1* from clients' ~/.rexuiz/data so they re-download the new one)
# engine — crypto is OPTIONAL, but REQUIRED if you wanna use it with RexuizSTATSLeaderboard
cd ../rexuiz/DarkPlacesRM && make sv-rexuiz           # plain build, no crypto
# with d0_blind_id (needed for native signed push):
cd ../rexuiz && make BUILD_D0_BLIND_ID=yes            # builds libs/<target>/lib/libd0_blind_id.so.0 (needs gmp)
cd DarkPlacesRM && make sv-rexuiz DP_LINK_CRYPTO=shared LIB_CRYPTO="-L../libs/linux64/lib -ld0_blind_id"
# deploy into game data/: 1vs1.dat, 1vs1.cfg, menu.dat, cl_1vs1-*.pk3, rexuiz-dedicated
# plus the runtime lib: libs/linux64/lib/libd0_blind_id.so.0 next to the binary (or in LD_LIBRARY_PATH)
```

`server.cfg` (first line `exec 1vs1.cfg`):

```
sv_dm_stats 1
set sv_dm_stats_http 1                      # native signed push (needs crypto build + key)
set sv_dm_stats_keyid 1                     # key slot 1 (data/server_1.d0pk + data/server_1.d0si)
set sv_dm_stats_url "https://stats.example.com/api/matches"
set sv_dm_stats_send_ip 1
```

## server.cfg reference (all sv_dm_stats* cvars)

| Cvar | Default | Meaning |
|---|---|---|
| `sv_dm_stats` | `0` | master switch; `0` = completely off, zero overhead |
| `sv_dm_stats_url` | `""` | ingest endpoint, e.g. `http://<vps>:81/api/matches` |
| `sv_dm_stats_keyid` | `1` | d0_blind_id key slot 1 (`data/server_1.d0pk` + `data/server_1.d0si`) |
| `sv_dm_stats_send_ip` | `0` | `1` = include player IPs (hashed ingest-side, never stored) |

Match length is set with gametype cvars, not plain `timelimit`:
`set g_dm_timelimit "10"`, `set g_dm_scorelimit "30"`.

**Old Rexuiz binary without the dmstats code**: upgrade engine+mod as
above, or scrape its `server.log`/`sv_stat` output with a small collector
and POST to `/api/matches` yourself (register its fingerprint/HMAC key
like any other server).

## Step-by-step: give a game server the stats-server CA public key

Auth is d0_blind_id blind signatures (library:
https://github.com/divVerent/d0_blind_id, BSD-3-Clause, vendored in
`rexuiz/d0_blind_id/`). The **CA** signs each game server's ID; the stats
host only needs the CA *public* key.

1. **CA owner** generates the CA once (see `../dm-stats-ca/ (stats_ca-*)`):
   builds `stats_ca-public.d0pk` (CA public — distribute freely) and `stats_ca-signed-id.d0si`
   (private CA — never distribute, mode 600). The CA public fingerprint
   (e.g. `qB3riYgMD+4zEzjWf9G79zBECWwgTFFn2pps5hyfX4U=`) is shown at
   generation and printed by `crypto_keys` on any host that loads it.
2. **On each game server**, place the CA public key in engine key **slot 1** (slot 0 is reserved for the server's own keypair):
   `cp ../dm-stats-ca/stats_ca-public.d0pk <basedir>/data/server_1.d0pk`
   (verified at startup: `Loaded public key server_1.d0pk (fingerprint: 3kJq+…)`).
3. **On the game server**, generate its own signed ID. The CA signing
   service only needs to be up for this step. Run in the server console
   (or as a one-shot line in `server.cfg`, removed afterwards):
   `crypto_keygen 1 http://<stats.example.com>:18080/?ca=0&key=`  (slot 1 holds the CA pubkey; the signed ID lands in slot 1)
   → engine prints `Received signature …` and writes `data/server_1.d0si`
   (private, stays on the server).
   The server's **public ID fingerprint** is shown by `crypto_keys`
   (e.g. `kHsm7lOUylDg/DBq/kK9y7DuOcu7B8QB71IAn42PZiQ=`) -> check `data/server_1-public-fp.txt`.
4. **Game server admin sends that fingerprint to the stats host owner**
   On the stats host, register it:
   `DM_STATS_FPS="<server-id-fingerprint>=Server Name"` in `.env`,
   `sudo systemctl restart dm_ingest`. From then on the ingest verifies
   the `X-D0-Blind-ID-Detached-Signature` header on every report against
   the CA public key + this fingerprint. The server shows up on the
   website under that label.

Without a crypto build the signed push is unavailable — build the engine with DP_LINK_CRYPTO as shown above.

## Testing locally

Assemble `~/games/rexuiz-test/data/` (pk3s + built mod files + `server.cfg`
with `sv_dm_stats 1`, `set g_dm_timelimit "1"`, a map in `data/maps/`), then:

```bash
.venv/bin/python app/ingest.py &                                   # :5000
.venv/bin/python website/app.py &                                  # :5001
../rexuiz/DarkPlacesRM/rexuiz-dedicated -basedir ~/games/rexuiz-test -dedicated +map <name>
```

Watch the server log for `dmstats:` lines at each match end, then check
`http://127.0.0.1:5001/matches`.

## CA signing service (VPS, port 18080)

Game servers get their ID signed by the CA once, via the engine console:
`crypto_keygen 0 http://179.237.110.37:18080/?ca=0&key=`

The service itself is a small HTTP shim around the **reference** `crypto-keygen-standalone`
(from https://github.com/divVerent/d0_blind_id, via the vendored sources)
running as user `dmca` under
`dm-ca-sign.service` on the stats VPS:

```bash
# on the VPS (once)
sudo useradd -m -r -s /usr/sbin/nologin dmca
sudo apt-get install -y libgmp-dev gcc
sudo mkdir -p $DM_CA_DIR
# copy rexuiz/d0_blind_id/ + dm-stats-ca/stats_ca-signed-id.d0si there, then:
sudo -u dmca bash -c 'cd $DM_CA_DIR && gcc -O2 -o cashim cashim.c'   # cashim calls crypto-keygen-standalone -P stats_ca-private.d0sk -j req -o resp
# /etc/systemd/system/dm-ca-sign.service:
#   [Service] User=dmca, WorkingDirectory=$DM_CA_DIR,
#   ExecStart=$DM_CA_DIR/cashim $DM_CA_DIR/stats_ca-private.d0sk 18080 $DM_CA_DIR/tmp
sudo systemctl enable --now dm-ca-sign.service
sudo ufw allow 18080/tcp
```

**It does not need to run all the time**: it is only contacted during
`crypto_keygen` (one-time ID signing per game server). You can
`sudo systemctl stop dm-ca-sign` when no new server is being onboarded and
start it again when needed. The already-signed `server_0.d0si` files keep
working regardless.

## Keys & multi-server (operator/admin)

- (Stats server) CA: generate once, keep `stats_ca-private.d0sk`/`stats_ca-signed-id.d0si` secret, distribute `stats_ca-public.d0pk`.
- Per game server: `crypto_keygen` against the CA → `server_0.d0si`; register
  its ID fingerprint in `DM_STATS_FPS="<fp>=Label,..."` on the stats host.
- Revoke = remove the fingerprint from `DM_STATS_FPS` + restart ingest.
- Matches dedup on `(server_fp, match_id)` — many servers, one endpoint.

### Multiple Rexuiz servers on one physical host (different ports)

Give each instance its **own basedir** so each gets its own key pair:

```bash
# host with two servers on :26010 and :26011
mkdir -p /srv/rexuiz/a/data /srv/rexuiz/b/data   # both get server_0.d0pk copied in
# in each server.cfg: port 26010 / 26011, same sv_dm_stats_url, sv_dm_stats_keyid 1
# onboard each once (CA service on the stats host only needs to be up for this):
#   in each server console: crypto_keygen 0 http://<stats-vps>:18080/?ca=0&key=
# -> each writes its own server_0.d0si and prints its own fingerprint
# on the stats host: DM_STATS_FPS="<fpA>=Server A,<fpB>=Server B"
sudo systemctl restart dm_ingest
# start both:
rexuiz-dedicated -basedir /srv/rexuiz/a -dedicated +map ... &
rexuiz-dedicated -basedir /srv/rexuiz/b -dedicated +map ... &
```

All instances POST to the same ingest URL; they are told apart by the
signature fingerprint. 

See **DESIGN.md** for the architecture in depth.

---

# Where each file lives ($STATS_DIR = the stats dir = the directory the deploy scripts run from)

The runnable server is fully self-contained in **`$STATS_DIR/`** (user-independent):

| Path | What |
|---|---|
| `$STATS_DIR/run.sh` (generated by `deploy/build-rexuiz-server-stats-enabled.sh`) | launcher: `cd` to its own dir, sets `LD_LIBRARY_PATH` to itself, execs the server on map `q1dm4_rex_v2` (edit the map/port in `data/server.cfg`) |
| `$STATS_DIR/rexuiz-dedicated` | engine binary (built with DP_CRYPTO, d0_blind_id signing) |
| `$STATS_DIR/libd0_blind_id.so{,.0}` | vendored d0_blind_id shared lib the engine dlopens |
| `$STATS_DIR/data/server_1.d0pk` / `server_1.d0si` | **key slot 1**: CA public key (`server_1.d0pk`, copied from `dm-stats-ca/stats_ca-public.d0pk`) + this server's signed private ID (`server_1.d0si`, from `crypto_keygen 1`). The stats host fingerprints the signed ID to authenticate pushes |
| `$STATS_DIR/data/server_0.d0si` | this server's **signed private ID** (secret; keep in `data/` only, never in `~/.rexuiz`) |
| `$STATS_DIR/data/` | game data: pk3s, `1vs1.dat`, `cl_1vs1-<buildstamp>.pk3`, `1vs1.cfg`, `menu.dat`, `server.cfg` |

Project-side sources (this repo, not needed at runtime):

| Path | What |
|---|---|
| `deploy/start-rexuiz-server.sh`, `deploy/first-run.sh`, `deploy/build-rexuiz-server-stats-enabled.sh` | run / onboard / rebuild the server; all paths are relative to the script's own location (stats root) |
| `dm-stats-ca/` | CA material: `stats_ca-private.d0sk` (private CA, secret), `stats_ca-public.d0pk` (CA public key), README with the CA fingerprint |
| `1vs1/` | game mod source (fork `MarkovType/1vs1`), builds the files copied into `data/` |
| `rexuiz/` | build system; `rexuiz/DarkPlacesRM/` is the engine source, `rexuiz/d0_blind_id/` the vendored crypto lib + `crypto-keygen-standalone` verifier |
| `RexuizSTATSLeaderboard/` | ingest API + website + systemd units (runs on the VPS) |

VPS side: the service env file holds `DM_STATS_FPS=<server fingerprint>=[ARG]Mark's server (STATS ENABLED)`; the CA dir holds `stats_ca-private.d0sk` / `stats_ca-public.d0pk` for the signing service `dmca_sign` on port 18080.

## Migrating a stock server to a stats server

`deploy/migrate-stock-to-stats.sh <stock-dir> [<stats-build-dir>]` converts a fresh
official install (populated by `server/update.sh` from the kasymovga gist) into a
stats server: copies the built `rexuiz-dedicated` + `libd0_*.so*` into the stock dir
(and `linux-bins/x86_64/`), installs the mod files into `data/` (`1vs1.dat`,
`cl_1vs1-<buildstamp>.pk3`, `1vs1.cfg` with `sv_progs 1vs1.dat`, `zzz-csqc-fix.pk3`),
prepends `exec 1vs1.cfg` to `data/server.cfg`, enables `sv_dm_stats*` in `1vs1.cfg`
(it is exec'd after `server.cfg`, so the cvars must live there to survive map init),
and installs the CA public key as `data/server_0.d0pk`.
Server keys (`data/server_0.d0pk`, `data/server_0.d0si`, `data/server_0-public-fp.txt`)
always live in the instance's `data/`, next to `server.cfg` — never in `~/.rexuiz`.
Then `deploy/first-run.sh <stock-dir>` runs the keygen against the CA service and
prints the server fingerprint; register it as `DM_STATS_FPS="<fp>=<Label>"` on the
stats host and restart `dm_ingest`. Start with `deploy/start-rexuiz-server.sh`.

## Rebuilding the server

`build-rexuiz-server-stats-enabled.sh` (in this directory) autonomously clones the forks
(`MarkovType/rexuiz`, `MarkovType/DarkPlacesRM`, `MarkovType/1vs1`,
`kasymovga/gmqcc`, `divVerent/d0_blind_id`), builds gmqcc + the mod + the
crypto-enabled engine, and installs everything into `$STATS_DIR`:

```sh
sudo ./build-rexuiz-server-stats-enabled.sh            # installs into $STATS_DIR
./build-rexuiz-server-stats-enabled.sh /tmp/out         # build+install elsewhere
```

Works on Ubuntu (apt-get) and Fedora (dnf/yum) — it detects the package
manager and installs git/gcc/make/gmp/zlib/png/jpeg/curl/ogg/vorbis/SDL2.
`data/server.cfg` and the existing `server_0.d0si` are preserved if present.

### No package manager (Atomic Fedora)

`build-rexuiz-server-stats-enabled.sh` does not use apt/dnf/yum: it downloads pinned source
tarballs (zlib, libjpeg, libpng, ogg, vorbis, opus, freetype, SDL2, curl,
libmicrohttpd, gmp) and builds them into `build/libs`, then compiles gmqcc,
the mod and `rexuiz-dedicated` statically against them. Only `sh`, a C
compiler, `make`, `tar`, `git` and `wget`/`curl` are required. Set
`BUILD_ONLY=1` to skip the install step.

### Starting the server

`start-rexuiz-server.sh` runs the built server from `$STATS_DIR`
(foreground; `-d` backgrounds it to `server-console.log`):

```sh
./start-rexuiz-server.sh          # foreground
./start-rexuiz-server.sh -d       # background
./start-rexuiz-server.sh /other/dir
```

### First run (key onboarding)

`first-run.sh [dir] [ca-url]` runs the server once with
`crypto_keygen` against the CA signing service, prints the server
fingerprint, copies the signed `server_0.d0si` into the basedir, and removes
`autoexec.cfg`. Then register the fingerprint in `DM_STATS_FPS` on the stats
host and start playing: `start-rexuiz-server.sh`.

### Migrating an existing (stock) server to the stats build

Keep the official install (from `server/update.sh`, the kasymovga gist) for data and
clients; only the dedicated binary and mod pk3 change:

```sh
# 1. build our server (deploy/build-rexuiz-server-stats-enabled.sh) into $STATS_DIR
# 2. copy onto the old server:
cp $STATS_DIR/rexuiz-dedicated /path/to/old/Rexuiz/linux-bins/x86_64/rexuiz-dedicated
cp $STATS_DIR/libd0_*.so*        /path/to/old/Rexuiz/linux-bins/x86_64/   # engine dlopens these
cp $STATS_DIR/data/cl_1vs1-*.pk3 /path/to/old/Rexuiz/data/
# 3. in old data/: zzz-csqc-fix.pk3 with 'csqc_progname cl_1vs1.dat' in rexuiz-extra.cfg
# 4. server.cfg: sv_dm_stats 1, sv_dm_stats_keyid 0, sv_dm_stats_url http://<vps>:81/api/matches
# 5. first-run.sh once for the signed key, register fingerprint in VPS DM_STATS_FPS
```
Clients stay 100% stock (official rexuiz-linux-sdl-*) and download cl_1vs1.dat from the server.


