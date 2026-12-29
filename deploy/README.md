# systemd deployment

Units for running the stats stack as services:

| Unit | Type | Purpose |
|---|---|---|
| `dm_ingest.service` | long-running | ingest API on :5000 (the only DB writer) |
| `dm_website.service` | long-running | read-only website on :5001 |
| `dm_watcher.service` + `.timer` | timer (every 1 min) | replay fallback JSONL/log reports into the ingest |
| `dm_ratings.service` + `.timer` | timer (nightly 04:00) | recompute ratings from match history |

## Install

```bash
# 1. environment (keys + salt) — never commit the real .env
cp deploy/.env.example .env   # then edit .env

# 2. units (as root)
sudo cp deploy/dm_*.service deploy/dm_*.timer /etc/systemd/system/
sudo systemctl daemon-reload

# 3. enable + start
sudo systemctl enable --now dm_ingest dm_website
sudo systemctl enable --now dm_watcher.timer dm_ratings.timer

# 4. verify
systemctl status dm_ingest dm_website
systemctl list-timers dm_*
curl -s -X POST http://127.0.0.1:5000/api/ping
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:5001/
```

Notes:
- Units use `User=%i` and absolute paths under the user's home; adjust the
  `WorkingDirectory`/`ExecStart` paths if the repo lives elsewhere.
- `EnvironmentFile=-.../.env` (the `-` means optional) loads `DM_STATS_KEYS`,
  `DM_STATS_SALT`, and the watcher's `DM_STATS_*` vars.
- For production, put the ingest behind a reverse proxy with TLS (nginx) so
  keys are not sent over plain HTTP.
