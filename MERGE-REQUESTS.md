# Proposed merges into kasymovga upstream repos

Forks containing the changes: `MarkovType/{rexuiz,DarkPlacesRM,1vs1}`.
`RexuizSTATSLeaderboard` (the Flask ingest API + website + deploy scripts) is a
standalone service and is not proposed for upstream.

## 1. kasymovga/DarkPlacesRM

Proposed commits:
- **Enable d0_blind_id (DP_CRYPTO) in sv-rexuiz builds; vendor headers** — adds the
  `d0_blind_id/` headers and `DP_LINK_CRYPTO`/`DP_LINK_CRYPTO_RIJNDAEL` link flags so
  the dedicated server can produce d0_blind_id signatures (needed for authenticated
  server-originated HTTP requests). Optional, default off.
- **New engine builtin #802 `uri_post_signed`** (`prvm_cmds.c`, `prvm_cmds.h`,
  `svvm_cmds.c`): performs an HTTP POST whose body is signed with the server's
  d0_blind_id key via `Crypto_SignDataDetached`, sent as
  `X-D0-Blind-ID-Detached-Signature`. The builtin takes **zero arguments** and reads
  `sv_dm_stats_url` / `sv_dm_stats_uri_id` / `sv_dm_stats_buf` / `sv_dm_stats_keyid`
  cvars engine-side, because gmqcc corrupts string arg0 in builtin calls. Rationale:
  lets QC mods push authenticated JSON to a stats/leaderboard server with no shared
  secret — the receiver only needs the CA public key and the registered fingerprint.
- **Key file naming** (`crypto.c`): per-instance keys are named
  `server_<N>.d0pk` / `server_<N>.d0si` (and `server_<N>-public-fp.txt`) and live in the
  instance's `data/` directory next to `server.cfg`, instead of `key_<N>.*` in the
  userdir. Slot 1 is conventionally the CA public key + the server's signed ID.
  Rationale: one obvious place for all per-instance secrets/config, no userdir writes,
  no collisions between instances sharing a home dir.

## 2. kasymovga/1vs1

- **dmstats module** (`qcsrc/server/dmstats.{qc,qh}` + hooks in `world.qc`, `map.qc`,
  `progs.*`): collects per-match DM stats (frags, damage, weapons) and builds a JSON
  report at intermission.
- **Signed push**: report is sent via builtin #802 with a d0_blind_id detached
  signature (replaces an interim HMAC scheme); no watcher/fallback remains.
  Cvars: `sv_dm_stats`, `sv_dm_stats_url`, `sv_dm_stats_keyid`, `sv_dm_stats_send_ip`
  (all default off). The JSON report includes `gametype` and `profile` (`g_profile`).
  Rationale: game servers can report match results to a central leaderboard with
  cryptographic proof of origin.

## 3. kasymovga/rexuiz

- **Vendor `d0_blind_id` into the build system** (optional `BUILD_D0_BLIND_ID=yes`,
  default off) and build `libd0_blind_id` for the engine.
- **Add `cashim`**: a tiny HTTP shim around the reference `crypto-keygen-standalone`
  so a d0_blind_id CA signing service can run on any host (used to onboard server
  keys). Rationale: makes the crypto dependency buildable from source on any
  platform without a package manager, and gives operators a one-command CA service.

## Not for upstream

`RexuizSTATSLeaderboard` — the ingest API, website and deployment units that consume
the above; it is infrastructure, not a Rexuiz component. (It also contains a website
change showing the live, comma-separated list of registered servers under the main
page heading.)
