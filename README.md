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
| `watcher/watcher.py` | **run on each game-server host** — replays its JSONL/log fallback to the ingest (HMAC-signed with `DM_STATS_KEY`) |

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

## Build & run (game server)

```bash
# gmqcc (QuakeC compiler) — once per build host
cd ../rexuiz/gmqcc && make
# game mod
cd ../1vs1 && make QCC=../rexuiz/gmqcc/gmqcc        # -> 1vs1.dat, cl_1vs1-*.pk3, 1vs1.cfg, menu.dat
# engine — crypto is OPTIONAL, but RECOMMENDED if you wanna use it with RexuizSTATSLeaderboard (if you want to use RSL without crypto, see The Watcher):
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
set sv_dm_stats_keyid 0                     # key slot: key_0.d0pk/key_0.d0si in the engine basedir
set sv_dm_stats_url "https://stats.example.com/api/matches"
set sv_dm_stats_send_ip 1
```

## server.cfg reference (all sv_dm_stats* cvars)

| Cvar | Default | Meaning |
|---|---|---|
| `sv_dm_stats` | `0` | master switch; `0` = completely off, zero overhead |
| `sv_dm_stats_url` | `""` | ingest endpoint, e.g. `http://<vps>:81/api/matches` |
| `sv_dm_stats_keyid` | `0` | d0_blind_id key slot (uses `key_0.d0pk`/`key_0.d0si`) |
| `sv_dm_stats_http` | `0` | `1` = also try the engine's signed push (`crypto_uri_postbuf`); `0` = fallback file only |
| `sv_dm_stats_send_ip` | `0` | `1` = include player IPs (hashed ingest-side, never stored) |
| `sv_dm_stats_fallback_file` | `dm_stats_pending.jsonl` | JSONL fallback for the watcher |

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

1. **CA owner** generates the CA once (see `../dm-stats-ca/`):
   builds `key_0.d0pk` (public CA — distribute freely) and `ca_0.d0si`
   (private CA — never distribute, mode 600). The CA public fingerprint
   (e.g. `qB3riYgMD+4zEzjWf9G79zBECWwgTFFn2pps5hyfX4U=`) is shown at
   generation and printed by `crypto_keys` on any host that loads it.
2. **On each game server**, place the CA public key in the engine basedir:
   `cp key_0.d0pk <basedir>/key_0.d0pk` (verified at startup:
   `Loaded public key key_0.d0pk (fingerprint: …)`).
3. **On the game server**, generate its own signed ID. The CA signing
   service only needs to be up for this step. Run in the server console
   (or as a one-shot line in `server.cfg`, removed afterwards):
   `crypto_keygen 0 http://<stats.example.com>:18080/?ca=0&key=`
   → engine prints `Received signature …` and writes `key_0.d0si`
   (private, stays on the server; it lands in the userdir or basedir).
   The server's **public ID fingerprint** is shown by `crypto_keys`
   (e.g. `kHsm7lOUylDg/DBq/kK9y7DuOcu7B8QB71IAn42PZiQ=`) -> check `$HOME/.rexuiz/key_0-public-fp.txt`.
4. **Game server admin sends that fingerprint to the stats host owner**
   On the stats host, register it:
   `DM_STATS_FPS="<server-id-fingerprint>=Server Name"` in `.env`,
   `sudo systemctl restart dm_ingest`. From then on the ingest verifies
   the `X-D0-Blind-ID-Detached-Signature` header on every report against
   the CA public key + this fingerprint. The server shows up on the
   website under that label.

Without a crypto build, skip steps 2–4 and use the **watcher** instead
(HMAC with `DM_STATS_KEY`, see below) — `sv_dm_stats_http 0`.

## The watcher: where it runs and when it is needed

`watcher/watcher.py` runs **on the game-server host**, not on the stats host:

```bash
export DM_STATS_KEY="<shared secret>"
export DM_STATS_URL="https://stats.example.com/api/matches"
export DM_STATS_FALLBACK="$HOME/.rexuiz/data/dm_stats_pending.jsonl"
.venv/bin/python watcher/watcher.py &
# or via systemd: deploy/rexuiz-stats-watcher.{service,timer}
```

Used whenever the engine's direct push is unavailable (no crypto build,
libcurl fails). The game server always writes each report to
`dm_stats_pending.jsonl` / `DMSTATS_JSON_BEGIN…END` log markers; the watcher
tails it, signs each line (`X-Signature: HMAC-SHA256(body, key)`), POSTs to
the ingest, and deletes forwarded lines. Data path:
**game server → local JSONL → watcher (same host) → ingest (stats host)**.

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
sudo mkdir -p /opt/dm-ca
# copy rexuiz/d0_blind_id/ + dm-stats-ca/ca_0.d0si there, then:
sudo -u dmca bash -c 'cd /opt/dm-ca && gcc -O2 -o cashim cashim.c'   # cashim calls crypto-keygen-standalone -P ca.d0sk -j req -o resp
# /etc/systemd/system/dm-ca-sign.service:
#   [Service] User=dmca, WorkingDirectory=/opt/dm-ca,
#   ExecStart=/opt/dm-ca/cashim /opt/dm-ca/ca.d0sk 18080 /opt/dm-ca/tmp
sudo systemctl enable --now dm-ca-sign.service
sudo ufw allow 18080/tcp
```

**It does not need to run all the time**: it is only contacted during
`crypto_keygen` (one-time ID signing per game server). You can
`sudo systemctl stop dm-ca-sign` when no new server is being onboarded and
start it again when needed. The already-signed `key_0.d0si` files keep
working regardless.

## Keys & multi-server (operator/admin)

- CA: generate once, keep `ca_0.d0si` secret, distribute `key_0.d0pk`.
- Per game server: `crypto_keygen` against the CA → `key_0.d0si`; register
  its ID fingerprint in `DM_STATS_FPS="<fp>=Label,..."` on the stats host.
- Revoke = remove the fingerprint from `DM_STATS_FPS` + restart ingest.
- Matches dedup on `(server_fp, match_id)` — many servers, one endpoint.
- Watcher fallback keys: `python3 -c "import secrets; print(secrets.token_urlsafe(32))"`
  per server, set as `DM_STATS_KEY` on the game host.

See **DESIGN.md** for the architecture in depth.
