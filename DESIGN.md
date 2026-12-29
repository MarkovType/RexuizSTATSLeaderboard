# Rexuiz Deathmatch Statistics System

Technical design for a statistics engine and website for Rexuiz deathmatch modes, modeled on the [RexuizCTSLeaderboard](https://github.com/MarkovType/RexuizCTSLeaderboard) architecture and implemented in the game code of the [1vs1 mod](https://github.com/kasymovga/1vs1).

## Confirmed decisions

| Decision | Choice |
| --- | --- |
| Transport | HTTP push: the server POSTs a match report at match end |
| Detail level | Full detail: accuracy, damage, per-weapon kills |
| Scope | All deathmatch variants (FFA, TDM, and other DM modes) |
| Website stack | Python + Flask + SQLite, same philosophy as the CTS site |

## 1. Why the CTS model cannot be reused as-is

The CTS pipeline works because CTS produces **state**: the game mode keeps a cumulative fastest-times leaderboard, the server serves it as a static HTML page, and `cts_ingester.py` polls, hashes (SHA-256), diffs, and stores snapshots in SQLite (`scrapes`, `maps`, `players`, `player_aliases`, `records`, `record_history`).

Deathmatch produces **events**: a match starts, ends, players leave, and nothing cumulative survives on the server. There is no page to poll and no current state to diff. The model is therefore inverted:

- The **server** must become a *producer*: it accumulates per-player stats during the match and pushes a structured report when the match ends.
- The **website project** must become an *event sink*: an authenticated ingest API that validates, deduplicates, and stores reports, plus read-only Flask views over the resulting database.

## 2. Architecture overview

```mermaid
flowchart LR
  subgraph Server["Rexuiz server (1vs1 mod, qcsrc)"]
    ACC["Per-client stat accumulators<br/>(frags, damage, per-weapon accuracy)"]
    HOOK["Match-end hook<br/>(intermission)"]
    JSON["Match report builder<br/>(JSON)"]
    ACC --> HOOK --> JSON
  end
  JSON -- "HTTP POST /api/matches<br/>(API key, uri_get)" --> ING["Ingest API<br/>(Flask)"]
  ING -- "validate + dedupe" --> DB[("SQLite<br/>dm.db")]
  DB --> WEB["Flask website<br/>(read-only queries)"]
  WEB --> U["Leaderboards, match pages,<br/>player pages, per-map/weapon stats"]
```

Fallback path (recommended to keep enabled anyway): the server also writes each report to a JSON-lines file in the Rexuiz data directory, and a small watcher daemon forwards anything the HTTP push could not deliver. This gives you the same "raw archive" safety net the CTS CSV dumps provide.

## 3. Server side (qcsrc of the 1vs1 mod)

### 3.1 Data already available in the mod

The 1vs1 repo is a full Xonotic-derived QuakeC codebase, so most raw data exists:

- **Score / frags / deaths**: scoring and scoreboard code (`qcsrc/server` scoring logic).
- **Per-weapon accuracy**: the weapon-stats/accuracy system already tracks shots, hits, and damage per weapon per client, and is used to render the end-of-match accuracy scoreboard. Reuse it instead of writing a second accounting system.
- **Deaths, suicides, teamkills**: the damage code (`qcsrc/server/damage`) and teamplay logic.
- **Kill feed**: a per-match buffer of frag events (time, killer, victim, weapon, teamkill flag) appended at the same kill hook, capped to bound report size.
- **Match lifecycle**: the intermission / match-end code path is the single place where a full report can be serialized with everyone still connected.

### 3.2 Accumulation

If not already present for all fields, add a small stats structure per client, incremented from the existing damage/kill hooks:

```
.float dm_frags, dm_deaths, dm_suicides, dm_teamkills;
.float dm_damage_dealt, dm_damage_received;
.float dm_playtime;              // seconds actually in-game
.vector dm_shots, dm_hits;       // per weapon, reuse the existing accuracy arrays
.vector dm_wep_kills, dm_wep_deaths;
```

Tie every counter to a `match_id` assigned at match start, so a restart or map change cleanly discards partial data (or, if you prefer, emits a partial report flagged `aborted`).

### 3.3 Match report schema (JSON, versioned)

Emitted once at intermission:

```json
{
  "schema_version": 1,
  "match_id": "20261220-143012-abc123",
  "server": {
    "name": "REX DM #1",
    "key_id": "server1",
    "ip": "203.0.113.10:26000"
  },
  "gametype": "dm",
  "map": "dm_xxx",
  "timelimit": 600,
  "fraglimit": 30,
  "started_at": "2026-12-20T14:30:12Z",
  "duration": 611,
  "players": [
    {
      "nickname": "Player^7One",
      "client_id": 3,
      "ip_hash": "sha256-of-ip-salt",
      "team": "red",
      "score": 31,
      "frags": 34,
      "deaths": 12,
      "suicides": 3,
      "teamkills": 0,
      "damage_dealt": 4520,
      "damage_received": 3010,
      "playtime": 598,
      "winner": true,
      "weapons": {
        "nexgun":  { "shots": 40, "hits": 22, "kills": 14, "deaths": 3, "damage": 2100 },
        "shotgun": { "shots": 55, "hits": 30, "kills": 5,  "deaths": 1, "damage": 640 }
      }
    }
  ],
  "kill_feed": [
    { "t": 12.4, "killer": "Player^7One", "victim": "Bob", "weapon": "nexgun", "teamkill": false },
    { "t": 31.0, "killer": "Bob", "victim": "Player^7One", "weapon": "shotgun", "teamkill": false }
  ]
}
```

Notes:

- `match_id` must be unique per match: build it from server start time + a counter + a random suffix, and let the API reject duplicates (belt and braces: the API also computes a content hash like the CTS ingester does).
- Send the **raw colored** nickname and let the website strip color codes; do not lose information at the source.
- IP identity signal: send the client's raw IP to the ingest API over HTTPS, where it is hashed with a single deployment-wide secret and the raw value is discarded (never persisted or logged). Correlating hashes across servers requires one shared salt, and an unsalted IPv4 hash is brute-forceable, so hashing should happen ingest-side, not server-side. Used only to generate alias-merge suggestions and smurf/ban-evasion flags; never an automatic merge, never displayed. Optional per server via `sv_dm_stats_send_ip`.

### 3.4 Transport: `uri_get`

DarkPlaces and its forks expose an HTTP client to QuakeC (`uri_get`, the same mechanism Xonotic uses to report to its own stats server). At match end:

1. Build the JSON string.
2. POST it to the configured ingest URL with the server's API key in a header.
3. Log the response code; on failure, append the report to the local JSON-lines fallback file for the watcher to replay.

Proposed cvars (added to `1vs1.cfg`):

```
sv_dm_stats 1
sv_dm_stats_url "https://dmstats.rexuiz.com/api/matches"
sv_dm_stats_key "secret-per-server"
sv_dm_stats_fallback_file "dm_stats_pending.jsonl"
sv_dm_stats_fallback_maxkb 4096
```

### 3.5 Server-side sketch

```quakec
// called from the intermission / match-end code path
void DMStats_MatchEnd()
{
    if (!cvar("sv_dm_stats"))
        return;

    string json = DMStats_BuildReport();   // walks all clients, includes
                                           // disconnected players kept in a
                                           // shadow list (see 3.6)
    string url = cvar("sv_dm_stats_url");
    // POST with API key header; store fallback on non-2xx
    DMStats_SendOrSave(json, url, cvar("sv_dm_stats_key"));
}
```

### 3.6 Edge cases to handle in QC

- **Players who disconnect mid-match**: keep their accumulated stats in a shadow list keyed by client slot + nickname so their row still appears in the report.
- **Bots**: tag rows with `"bot": true` and exclude them from leaderboards but keep them in match pages.
- **Spectators**: exclude (zero playtime), or include with playtime only.
- **Retries / network failures**: the JSON-lines fallback plus a size cap prevents unbounded growth.
- **Clock skew**: the server sends its own UTC timestamp; the website records both server time and receive time, and displays receive time ordering.

## 4. Ingest API (website project)

A Flask blueprint in the new project (separate repo or the `app/` folder of a sibling project):

- `POST /api/matches` with the API key in an `Authorization` header.
- Validation: schema version check, required fields, sane ranges (score >= 0 unless the game allows negative, duration <= timelimit + slack, per-weapon hits <= shots).
- Deduplication: unique constraint on `(server_key_id, match_id)` plus a content hash; duplicate POSTs return `200 idempotent`.
- After storing, recompute affected player aggregates and ratings synchronously (a match is small data; this keeps the DB consistent without background jobs).
- Response: `{"status": "ok", "match_db_id": 123}` so the server can log success.

## 5. Database schema (SQLite, same style as CTS)

```mermaid
erDiagram
  SERVERS ||--o{ MATCHES : hosts
  MATCHES ||--|{ MATCH_PLAYERS : contains
  MATCH_PLAYERS ||--o{ MATCH_PLAYER_WEAPONS : details
  MATCHES ||--o{ MATCH_KILLS : logs
  PLAYERS ||--o{ PLAYER_ALIASES : has
  PLAYER_ALIASES ||--o{ MATCH_PLAYERS : "played as"
  PLAYERS ||--o{ PLAYER_RATINGS : accumulates
  PLAYERS ||--o{ PLAYER_RATING_HISTORY : changes
```

| Table | Purpose |
| --- | --- |
| `servers` | Registered servers: `key_id`, name, API key hash, first/last seen |
| `matches` | One row per match: match_id, server_id, gametype, map, started_at, duration, timelimit, fraglimit, content_hash (unique with server) |
| `match_players` | Per-player row: alias_id, team, score, frags, deaths, suicides, teamkills, damage dealt/received, playtime, winner, is_bot |
| `match_player_weapons` | Per-weapon row: player row, weapon name, shots, hits, kills, deaths, damage |
| `match_kills` | One row per frag event: match, killer alias, victim alias, weapon, match time `t`, teamkill flag |
| `players` | Canonical player identity (like CTS `players`) |
| `player_aliases` | Free-form nicknames mapped to a canonical player, with `first_seen` / `last_seen` (reuses the CTS alias-merging model and `alias_merger.py` workflow) |
| `player_ratings` | Current rating per player **per gametype** (e.g. `dm`, `tdm`, `lms`) |
| `player_rating_history` | One row per match: rating before/after, delta |

No `scrapes` table is needed; `matches` with its content hash plays the same role.

## 6. Ratings and leaderboards

Since the scope covers all DM variants and not a 1v1 ELO ladder:

- **Per-gametype leaderboards** ranked by a composite: wins, average frags per 10 minutes, K/D ratio, and a simple rating.
- **Rating**: start with a lightweight system computable from the report alone, e.g. a per-match performance score `score_rate = frags * 100 / playtime` adjusted by expected performance, or a Glicko-lite over matches. Because ratings are computed **website-side** at ingest, you can change the formula later and recompute history without touching the game.
- **Duel extension**: if a 1v1 ELO ladder is wanted later, the same `match_players` rows support it; for 2-player DM matches, compute ELO with the winner's team/score field. Nothing in the schema blocks it.

## 7. Website (Flask + SQLite, mirroring the CTS site)

Pages, in build order:

1. **Home**: recent matches feed (like CTS "recent records"), current #1 per gametype, most-frag champion widget, best-accuracy champion widget.
2. **Leaderboards**: per gametype, sortable by rating, frags, K/D, accuracy; paginated like the CTS `/maps` page.
3. **Match page**: full scoreboard (frags, deaths, K/D, damage, playtime) plus a per-weapon accuracy table, styled like the CTS record tables.
4. **Player pages**: match history, rating curve over time, per-weapon career stats, all known aliases.
5. **Map pages**: most-played maps, top scores per map.
6. **Admin**: alias-merge interface (backed by the same canonical/alias model as CTS, with a manual merge form and CSV import from `alias_merger.py`).

The website connects to the SQLite file read-only, exactly as the CTS site does; the ingest blueprint is the only writer.

## 8. Project layout

```
RexuizSTATSLeaderboard/
  app/
    ingest.py          # POST /api/matches, validation, dedup
    ratings.py         # rating computation, recomputation
    alias_merger.py    # adapted from the CTS project
    dm.db
  website/
    app.py             # read-only Flask views
    templates/
    static/
  watcher/             # optional: forwards JSONL fallback files
    watcher.py
```

Server-side changes live in the 1vs1 repo: a `qcsrc/server/dmstats/` module (accumulation, report builder, sender) plus a few hook lines in the damage, kill, and intermission code paths.

## 9. Implementation milestones

1. **Server MVP**: accumulation + match-end report + JSON-lines fallback file; run without any website, inspect real reports from live servers.
2. **Ingest + DB**: Flask ingest endpoint, schema, dedup, alias auto-creation; import the JSONL backlog.
3. **Website MVP**: home feed, leaderboard, match pages.
4. **Ratings**: rating + history tables, leaderboard ordering by rating.
5. **Alias workflow**: merge UI, IP-hash suggestions, `alias_merger.py` adaptation.
6. **Hardening**: schema versioning, rate limiting, bot filtering, multi-server onboarding.
