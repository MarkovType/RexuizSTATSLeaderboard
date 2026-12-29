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
| `app/ingest.py` | **only DB writer**: `POST /api/matches` (port 5000), d0_blind_id detached-signature auth (`X-D0-Blind-ID-Detached-Signature` from the game server, verified against the registered public-key fingerprint — no secret is ever sent), dedup, Elo ratings |
| `app/ratings.py`, `app/alias_merger.py` | rating recomputation, alias merging |
| `website/app.py` | read-only Flask UI (port 5001) |
| `watcher/watcher.py` | **run on each game-server host** — replays its JSONL/log fallback to the ingest, signing each report with `DM_STATS_KEY` |

## Run (stats host)

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
export DM_STATS_KEYS="<key>=Server One"   # never devkey1 in production
export DM_STATS_SALT="<random secret>"
.venv/bin/python app/ingest.py            # http://127.0.0.1:5000
.venv/bin/python website/app.py           # http://127.0.0.1:5001
```

Pages: `/` home (champions, recent matches), `/matches`, `/match/<id>`,
`/leaderboard?gametype=`, `/players`, `/player/<id>` (incl. K/D graph),
`/maps`, `/map/<name>`.

## Run (game server)

```bash
# build
cd ../rexuiz/gmqcc && make            # gmqcc compiler
cd ../1vs1 && make QCC=../rexuiz/gmqcc/gmqcc
cd ../rexuiz/DarkPlacesRM && make sv-rexuiz
# deploy into game data/: 1vs1.dat, 1vs1.cfg, menu.dat, cl_1vs1-*.pk3, rexuiz-dedicated
# server.cfg: exec 1vs1.cfg, then sv_dm_stats 1 + sv_dm_stats_key "<key>" etc.
```

## Testing locally

Assemble `~/games/rexuiz-test/data/` with the pk3s + built mod files +
`server.cfg` (`sv_dm_stats 1`, `set g_dm_timelimit "1"`, key `devkey1` —
dev only), drop a map into `data/maps/`, then:

```bash
.venv/bin/python app/ingest.py &                                   # :5000
.venv/bin/python website/app.py &                                  # :5001
../rexuiz/DarkPlacesRM/rexuiz-dedicated -basedir ~/games/rexuiz-test -dedicated +map <name>
```

Watch the server log for `dmstats:` lines at each 1-minute match end; the
report lands in the JSONL fallback / `DMSTATS_JSON_BEGIN…END` log markers
(pure-QC transport) or goes straight via HTTP if `sv_dm_stats_http 1` works.

## The watcher: where it runs and when it is needed

`watcher/watcher.py` runs **on the game-server host** (or anywhere with access
to its data dir), not on the stats host:

```bash
# on the game server
export DM_STATS_KEY="<this server's key>"
export DM_STATS_URL="https://stats.example.com/api/matches"
export DM_STATS_FALLBACK="$HOME/games/rexuiz/data/dm_stats_pending.jsonl"
.venv/bin/python watcher/watcher.py &
# or via systemd: deploy/rexuiz-stats-watcher.{service,timer}
```

It is used whenever the **engine's direct HTTP push is unavailable or fails**
(`sv_dm_stats_http 1` but the dedicated build's libcurl `uri_post` errors —
the case we hit locally). The game server always writes each report to
`dm_stats_pending.jsonl` (or the log markers) as a fallback; the watcher
tails that file, signs each line, and
POSTs it to the ingest, deleting forwarded lines. So the data path is:
**game server → local JSONL → watcher (same host) → ingest (stats host)**.
If the direct push works, the watcher is just a harmless safety net.

Ingest smoke test (signed):

```bash
BODY='{"schema_version":1,"match_id":"test-1","gametype":"dm","map":"aggressor","players":[{"nickname":"^1Alice^7","score":5,"frags":5,"deaths":2,"playtime":60,"winner":true,"weapons":{"shotgun":{"shots":10,"hits":5,"kills":3,"deaths":1,"damage":300}}}]}'
# signed by the game server itself via crypto_uri_postbuf(#513, keyid);
# to smoke-test by hand you need a d0_blind_id signature — see below
```

Then check `http://127.0.0.1:5001/matches`.

## Keys & multi-server (operator/admin)

- Generate per-server keys: `python3 -c "import secrets; print(secrets.token_urlsafe(32))"`.
- Game servers hold a d0_blind_id private key (`key_0.d0si`, generated with
  the engine's `crypto_keygen 0 <ca-url>`); the stats host registers the
  **public-key fingerprint** (e.g. `1hHO8Npg…=DM Server One`) via
  `DM_STATS_KEYS`/`DM_STATS_FPS`. Reports arrive with
  `X-D0-Blind-ID-Detached-Signature` and are verified against that
  fingerprint — no secret ever crosses the wire. Library:
  https://github.com/divVerent/d0_blind_id (BSD-3-Clause), vendored in
  `rexuiz/d0_blind_id/` and built by the rexuiz Makefile.
- Matches dedup on `(server_fp, match_id)` — many servers, one endpoint.
- `devkey1` is a **dev-only** default; never use it on a public instance.
- Revoke = remove from `DM_STATS_KEYS` + restart ingest (instant 401).

See **DESIGN.md** for the architecture in depth.
