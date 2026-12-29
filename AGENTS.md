# AGENTS.md — RexuizSTATSLeaderboard

## What this repo is

Working tree for a **Rexuiz deathmatch statistics & leaderboard** project. It bundles three things:

- `1vs1/` — the 1vs1 mod game code (QuakeC), where the server-side stats producer will live (`qcsrc/server/`).
- `DarkPlacesRM/` — the DarkPlaces engine fork (C) used by Rexuiz; `dpdefs/dpextensions.qc` documents engine builtins.
- `rexuiz/` — Rexuiz packaging: top-level `Makefile` builds the engine (targets like `stand-alone-engine`, `sv-release`, `sdl-release` via `DPTARGET`), plus `scripts/run_server`, `server-example.cfg`, pk3 data, Android launcher.

`DESIGN.md` is the architecture spec (HTTP push of a JSON match report from the QC server to a Flask+SQLite ingest API; event-sink model, not the CTS poll/diff model). README.md has the setup/testing commands to start the local test server (game dir at `~/games/rexuiz-test`, `rexuiz-dedicated -basedir ~/games/rexuiz-test -dedicated`, ingest on :5000, server on :26000).

## DM stats website (RexuizSTATSLeaderboard/, done)

Flask + SQLite project at `RexuizSTATSLeaderboard/`, modeled on `../RexuizCTSLeaderboard` (same dark CSS, base template, players/aliases model, pagination pattern):

- `app/ingest.py` — the only DB writer. `POST /api/matches` (key in JSON `"key"` or `X-Api-Key`; keys from `DM_STATS_KEYS="devkey1=local"`), validates schema v1, dedups on `(server, match_id)` + SHA-256 content hash (duplicate → `{"duplicate":true}`), salted IP hash via `DM_STATS_SALT`, Elo-style per-gametype ratings in `player_ratings`/`player_rating_history`. Port 5000.
- `app/ratings.py` — full rating recomputation by replaying matches.
- `app/alias_merger.py` — `--list`, `--csv`, or `<canonical_id> <alias_id>`.
- `website/app.py` — read-only views, port 5001: `/`, `/matches`, `/match/<id>`, `/leaderboard?gametype=`, `/players`, `/player/<id>`, `/maps`, `/map/<name>`.
- `watcher/watcher.py` — replays a server's `dm_stats_pending.jsonl` fallback to the ingest.
- Run: `cd RexuizSTATSLeaderboard && .venv/bin/python app/ingest.py` and `.venv/bin/python website/app.py` (venv already created, `requirements.txt` pinned). Both verified live: test match ingested, all 8 routes return 200.


## Build commands

Mod (QuakeC compiler gmqcc must be installed; override with `QCC=`):

```bash
cd 1vs1 && make            # produces 1vs1.dat, cl_1vs1.dat, menu.dat, 1vs1.cfg, cl_1vs1-<date><hash>.pk3
```

Engine:

```bash
cd rexuiz && make stand-alone-engine        # or: make sv-release (dedicated), sdl-release (client)
cd DarkPlacesRM && make sv-release / make sdl-release
```

The 1vs1 Makefile compiles each VM by `cd qcsrc/<vm> && gmqcc ...`; new `.qc` files are picked up automatically by `find` in `SV_SOURCES`/`CL_SOURCES`, but a new module must still be `#include`d from `qcsrc/server/progs.qc` (and `.qh` from the relevant progs.qh). Config cvars go in `1vs1/cfg/*.in` (concatenated into `1vs1.cfg`); `stat.in` already exists with `sv_stat*` cvars as a pattern.

Install to a game dir: copy `1vs1.dat cl_1vs1-*.pk3 1vs1.cfg menu.dat` into the Rexuiz `data/`, add `exec 1vs1.cfg` as first line of `server.cfg` (and of `autoexec.cfg` before `exec config.cfg`).

## Git

- `1vs1/`, `rexuiz/` and `DarkPlacesRM/` are each their own git repo (clones of `kasymovga/1vs1`, `kasymovga/rexuiz`, `kasymovga/DarkPlacesRM` on branch `master`); the top-level directory is **not** a repo.
- Local identity is configured in all three: `user.name = MarkovType`, `user.email = markovtype@github.com`. There is no global `~/.gitconfig`, so commits in these repos use the local values. Never push unless explicitly asked.

## DM stats implementation (done)

Server-side stats producer implemented in `1vs1` (compiles clean with gmqcc 0.3.6):

- New module `qcsrc/server/dmstats.qc` + `dmstats.qh`, included from `progs.qc`/`progs.qh`; init called in `world_static_init` (`world.qc`), match-end hook `DMStats_MatchEnd()` called in `map_finish()` (`map.qc`, before `map_finished = TRUE`).
- Cvars in `cfg/dmstats.in` (auto-concatenated into `1vs1.cfg`): `sv_dm_stats`, `sv_dm_stats_url`, `sv_dm_stats_key`, `sv_dm_stats_send_ip`, `sv_dm_stats_fallback_file`. Default off (`sv_dm_stats 0`).
- Hooks: `plugin_player_death_handle` (captures deathtype), `plugin_chain_player_damage_handle` (damage dealt/received + per-weapon damage via `DEATH_WEAPONOF`), `plugin_chain_score_give_frag_mod` (per-weapon kills/deaths). Accuracy reuses existing `bullets_fired[]`/`bullets_hit[]`.
- Report: JSON built by string concat with `uri_escape`, POSTed via `crypto_uri_postbuf = #513` (6-arg form with keyid → engine signs and sends `X-D0-Blind-ID-Detached-Signature`; private key never leaves the server). Fallback: JSONL file + watcher. Non-2xx or failed call → appended to JSONL fallback file (`fopen`/`fputs`, `FILE_APPEND`).
- Gotchas hit during implementation: `dprint` is commented out in `client-server/vm.qh` — use `print`; `CVAR_CACHE` needs a global var of the exact cvar name declared (`float sv_dm_stats;` etc.); plugin chain function signatures must match exactly (`plugin_chain_player_damage_handle` returns float, `plugin_chain_score_give_frag_mod` returns float); new functions used before definition need prototypes in the `.qh`.
- Engine: `make sv-release` in `DarkPlacesRM/` builds `darkplaces-rm-dedicated`; `make sv-rexuiz` (with `PKG_CONFIG_PATH=.../rexuiz/libs/linux64/lib/pkgconfig`) builds `rexuiz-dedicated`. Client `sdl-release` needs ogg/vorbis/opus dev headers, which are not installable here — `sdl-rexuiz` target fails on `ogg/ogg.h`; use the prebuilt release binary for the client.
- Mod build: `cd 1vs1 && make QCC=/tmp/gmqcc-build/gmqcc` (gmqcc built from `kasymovga/gmqcc` clone in /tmp). Outputs `1vs1.dat`, `cl_1vs1.dat`, `menu.dat`, `1vs1.cfg`, `cl_1vs1-*.pk3`.

## Key conventions / gotchas

- **QuakeC, not C**: game logic is `.qc`/`.qh` under `1vs1/qcsrc/{server,client,common,client-server,menu,menu-server,client-menu}`. Indentation is tabs. Server progs entry chain: `qcsrc/server/progs.qc` includes everything; hooks use the `plugin_chain_*` pattern (see `stat.qc`'s `stat_client_connect_next`).
- **`uri_get` is GET-only in this tree**: `qcsrc/common/vm.qh` declares both `uri_get = #513` as `(url, id)` and `uri_post = #513` as `(url, id, posttype, postdata)` — POST a JSON report via the 4-arg form (`uri_post`); use the 6-arg `crypto_uri_postbuf` form with `sv_dm_stats_keyid` so the engine signs the body (d0_blind_id, lib at rexuiz/d0_blind_id, upstream github.com/divVerent/d0_blind_id, BSD-3-Clause); fallback is a JSONL file + watcher.
- Existing `sv_stat*` system (`1vs1/qcsrc/server/stat.qc`, `cfg/stat.in`) uses `db_*` builtins, not HTTP — the new DM stats design (`DESIGN.md` §3) is separate: per-client accumulator fields, a match-end hook at intermission, JSON report, cvars `sv_dm_stats`, `sv_dm_stats_url`, `sv_dm_stats_key`, `sv_dm_stats_send_ip`.
- Find accounting points with grep (`frags`, `teamkills|suicide` in `qcsrc/server/damage/`, accuracy/weapon stats, `Intermission` in `qcsrc/server/game/`) — file names drift; don't trust them.
- Nicknames contain Quake color codes (`^1` etc.); send raw, strip ingest-side (`^\d`, `^x[0-9a-f]{3}`, `^^`).
- Engine C code uses tabs, K&R-ish style; makefile targets are lowercase (`sv-release`, `sdl-release`), `DPTARGET` selects platform (`linux64`, `win64`, `mac-arm64`, `android`).
- No test suite exists; verification is compile (`make`) + runtime checkpoints from README.md (server console log line, POST visible in ingest log, duplicate POST returns `"duplicate": true`).

## Website side (per DESIGN.md §8, to be created)

Python 3.10+ venv, Flask + requests + SQLite. `app/ingest.py` is the only DB writer (POST `/api/matches`, dedup on `(server_key_id, match_id)` + SHA-256 content hash, ingest-side salted IP hashing); `website/app.py` is read-only views; optional `watcher/watcher.py` replays the JSONL fallback. Full schema in DESIGN.md §5.
