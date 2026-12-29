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
| `app/ingest.py` | **only DB writer**: `POST /api/matches` (port 5000), hashed-key auth, dedup, Elo ratings |
| `app/ratings.py`, `app/alias_merger.py` | rating recomputation, alias merging |
| `website/app.py` | read-only Flask UI (port 5001) |
| `watcher/watcher.py` | replays a server's JSONL/log fallback to the ingest |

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

## Run (game server) — see SETUP.md for the full operator guide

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
Ingest smoke test:

```bash
curl -s -X POST http://127.0.0.1:5000/api/matches -H "Content-Type: application/json" -d '{
  "schema_version":1,"key":"devkey1","match_id":"test-1","gametype":"dm","map":"aggressor",
  "players":[{"nickname":"^1Alice^7","score":5,"frags":5,"deaths":2,"playtime":60,"winner":true,
  "weapons":{"shotgun":{"shots":10,"hits":5,"kills":3,"deaths":1,"damage":300}}}]}'
# repeat the same POST -> {"status":"ok","duplicate":true}
```

Then check `http://127.0.0.1:5001/matches`.

## Keys & multi-server (operator/admin)

- Generate per-server keys: `python3 -c "import secrets; print(secrets.token_urlsafe(32))"`.
- Register on the stats host via `DM_STATS_KEYS="key=Label,..."`; only SHA-256
  hashes are stored, verified with `hmac.compare_digest`; `servers` table is
  keyed by hash, matches dedup on `(server_key_id, match_id)` — many servers,
  one endpoint.
- `devkey1` is a **dev-only** default; never use it on a public instance.
- Revoke = remove from `DM_STATS_KEYS` + restart ingest (instant 401).
- Old servers without the dmstats code: upgrade binary+mod, or scrape their
  log/`sv_stat` output and POST with a server key (details in SETUP.md §4).

See **DESIGN.md** for the architecture in depth.
