# Rexuiz DM Stats

Deathmatch statistics website + ingest API for Rexuiz servers, modeled on
[RexuizCTSLeaderboard](https://github.com/MarkovType/RexuizCTSLeaderboard).
See `../DESIGN.md` for the full architecture: game servers POST a JSON match
report at match end; this project is the event sink.

## Layout

```
RexuizSTATSLeaderboard/
  app/
    ingest.py          # POST /api/matches + /api/ping — the only DB writer (port 5000)
    ratings.py         # Elo-style rating recomputation from match history
    alias_merger.py    # merge player aliases (--list / --csv / <canonical> <alias>)
    dm.db              # SQLite database (created on first ingest run)
  website/
    app.py             # read-only Flask views (port 5001)
    templates/ static/ # Jinja templates + CSS (style borrowed from the CTS site)
  watcher/
    watcher.py         # tails a server's dm_stats_pending.jsonl and re-POSTs it
  requirements.txt
```

## Run

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python app/ingest.py      # http://127.0.0.1:5000  (writer)
.venv/bin/python website/app.py     # http://127.0.0.1:5001  (read-only UI)
```

Config via env vars: `DM_STATS_KEYS="devkey1=local test server"` (comma-separated
`key=label`), `DM_STATS_SALT` (IP-hash secret). The game server sends the API key
in the JSON body field `"key"` (or `X-Api-Key` header).

## Pages

- `/` home: recent matches, most-frags and best-accuracy champions
- `/matches`, `/match/<id>`: match list and full scoreboard + per-weapon table
- `/leaderboard?gametype=dm`: rating per gametype (sortable by rating)
- `/players`, `/player/<id>`: players, aliases, career + per-weapon stats, history
- `/maps`, `/map/<name>`: maps with match counts and top scores

## Test

```bash
curl -s -X POST http://127.0.0.1:5000/api/matches -H "Content-Type: application/json" -d '{
  "schema_version":1,"key":"devkey1","match_id":"test-1",
  "server":{"name":"local"},"gametype":"dm","map":"aggressor",
  "timelimit":60,"fraglimit":5,"duration":61,"send_ip":true,
  "players":[
    {"nickname":"^1Alice^7","score":5,"frags":5,"deaths":2,"playtime":60,"winner":true,
     "ip":"127.0.0.1","weapons":{"shotgun":{"shots":10,"hits":5,"kills":3,"deaths":1,"damage":300}}},
    {"nickname":"Bob","score":2,"frags":2,"deaths":5,"playtime":60,"winner":false,
     "ip":"127.0.0.2","weapons":{"nex":{"shots":20,"hits":8,"kills":2,"deaths":3,"damage":900}}}
  ]}'
# posting the same body again returns {"status":"ok","duplicate":true}
```

## Aliases

Players can use any nickname. Merge aliases with:

```bash
.venv/bin/python app/alias_merger.py --list
.venv/bin/python app/alias_merger.py <canonical_player_id> <alias_id>
.venv/bin/python app/alias_merger.py --csv player_aliases.csv   # canonical_name,alias columns
```
