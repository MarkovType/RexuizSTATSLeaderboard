# ============================================================
# app/ingest.py — DM match ingest API (the only DB writer)
# ============================================================

import hashlib
import hmac
import json
import os
import re
import sqlite3
import time
from pathlib import Path

from flask import Flask, jsonify, request

BASE_DIR = Path(__file__).resolve().parent
DB = BASE_DIR / "dm.db"

# Deployment-wide secret for IP hashing. Set DM_STATS_SALT env var in
# production; the raw IP is never stored.
SALT = os.environ.get("DM_STATS_SALT", "change-me-deployment-secret")



# Registered server ID fingerprints (d0_blind_id), from DM_STATS_FPS env var:
# "<fingerprint>=Label,<fp2>=Label2". Fingerprints are base64 and may end in
# '='; split each pair on the LAST '=' (labels never contain '=').
import d0verify  # app/d0verify.py — ctypes over the vendored libd0_blind_id

FPS = {
    fp: label
    for fp, label in (
        pair.rsplit("=", 1)
        for pair in os.environ.get("DM_STATS_FPS", "").split(",")
        if "=" in pair
    )
}


def verify_detached(raw_body, sig_b64):
    """Verify X-D0-Blind-ID-Detached-Signature over raw_body.

    Returns the signer's registered fingerprint, or None.
    """
    if not sig_b64:
        return None
    for fp in FPS:
        if d0verify.verify(raw_body, sig_b64, query=b"", expected_fp=fp):
            return fp
    return None

app = Flask(__name__)

COLOR = re.compile(r"\^\d|\^x[0-9a-fA-F]{3}|\^\^")


def strip_colors(name):
    return COLOR.sub("", name).strip()


def connect():
    conn = sqlite3.connect(DB)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    conn = connect()
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS servers(
            key_id TEXT PRIMARY KEY, name TEXT,
            first_seen TEXT, last_seen TEXT);

        CREATE TABLE IF NOT EXISTS players(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            canonical_name TEXT NOT NULL UNIQUE);

        CREATE TABLE IF NOT EXISTS player_aliases(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            player_id INTEGER NOT NULL,
            name TEXT NOT NULL UNIQUE,
            first_seen TEXT, last_seen TEXT,
            FOREIGN KEY(player_id) REFERENCES players(id));

        CREATE TABLE IF NOT EXISTS matches(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            server_key_id TEXT NOT NULL,
            match_id TEXT NOT NULL,
            gametype TEXT, profile TEXT, map TEXT,
            started_at TEXT, received_at TEXT,
            duration REAL, timelimit REAL, fraglimit REAL,
            content_hash TEXT NOT NULL,
            UNIQUE(server_key_id, match_id),
            FOREIGN KEY(server_key_id) REFERENCES servers(key_id));

        CREATE TABLE IF NOT EXISTS match_players(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            match_id INTEGER NOT NULL,
            alias_id INTEGER NOT NULL,
            team TEXT, score INTEGER, frags INTEGER, deaths INTEGER,
            suicides INTEGER, teamkills INTEGER,
            damage_dealt REAL, damage_received REAL, playtime REAL,
            winner INTEGER, is_bot INTEGER, ip_hash TEXT,
            FOREIGN KEY(match_id) REFERENCES matches(id),
            FOREIGN KEY(alias_id) REFERENCES player_aliases(id));

        CREATE TABLE IF NOT EXISTS match_player_weapons(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            match_player_id INTEGER NOT NULL,
            weapon TEXT, shots INTEGER, hits INTEGER,
            kills INTEGER, deaths INTEGER, damage REAL,
            FOREIGN KEY(match_player_id) REFERENCES match_players(id));

        CREATE TABLE IF NOT EXISTS player_ratings(
            player_id INTEGER NOT NULL,
            gametype TEXT NOT NULL,
            rating REAL NOT NULL DEFAULT 1000,
            matches_played INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY(player_id, gametype),
            FOREIGN KEY(player_id) REFERENCES players(id));

        CREATE TABLE IF NOT EXISTS player_rating_history(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            match_id INTEGER NOT NULL,
            player_id INTEGER NOT NULL,
            gametype TEXT,
            rating_before REAL, rating_after REAL, rating_delta REAL,
            FOREIGN KEY(match_id) REFERENCES matches(id),
            FOREIGN KEY(player_id) REFERENCES players(id));

        CREATE INDEX IF NOT EXISTS idx_mp_alias ON match_players(alias_id);
        CREATE INDEX IF NOT EXISTS idx_mp_match ON match_players(match_id);
        CREATE INDEX IF NOT EXISTS idx_mpw_mp ON match_player_weapons(match_player_id);
        CREATE INDEX IF NOT EXISTS idx_matches_map ON matches(map);
        CREATE INDEX IF NOT EXISTS idx_ratings_gt ON player_ratings(gametype, rating DESC);
        """
    )
    conn.commit()
    conn.close()


def alias_id(conn, raw_name, now):
    name = raw_name or "?"
    clean = strip_colors(name)
    row = conn.execute(
        "SELECT id FROM player_aliases WHERE name=?", (name,)
    ).fetchone()
    if row:
        conn.execute(
            "UPDATE player_aliases SET last_seen=? WHERE id=?", (now, row[0])
        )
        return row[0]
    canon = conn.execute(
        "SELECT id FROM players WHERE canonical_name=?", (clean,)
    ).fetchone()
    pid = canon[0] if canon else conn.execute(
        "INSERT INTO players(canonical_name) VALUES(?)", (clean,)
    ).lastrowid
    return conn.execute(
        "INSERT INTO player_aliases(player_id, name, first_seen, last_seen) VALUES(?,?,?,?)",
        (pid, name, now, now),
    ).lastrowid


# ============================================================
# RATING (Glicko-lite / Elo-style, computed at ingest)
# ============================================================

K_FACTOR = 32.0
START_RATING = 1000.0


def expected_score(rating_a, rating_b):
    return 1.0 / (1.0 + 10 ** ((rating_b - rating_a) / 400.0))


def update_ratings(conn, match_db_id, gametype, player_rows):
    """player_rows: list of (alias_id, team, score, winner)."""
    if len(player_rows) < 2:
        return
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    ratings = {}
    for alias_id, _team, _score, _winner in player_rows:
        pid = conn.execute(
            "SELECT player_id FROM player_aliases WHERE id=?", (alias_id,)
        ).fetchone()[0]
        row = conn.execute(
            "SELECT rating FROM player_ratings WHERE player_id=? AND gametype=?",
            (pid, gametype),
        ).fetchone()
        ratings[alias_id] = (pid, row[0] if row else START_RATING)

    # Every pair of human players exchanges an Elo update.
    entries = list(ratings.items())
    for i in range(len(entries)):
        for j in range(i + 1, len(entries)):
            a_id, (a_pid, a_r) = entries[i]
            b_id, (b_pid, b_r) = entries[j]
            a_win = player_rows_map[match_db_id][a_id] > player_rows_map[match_db_id][b_id]
            score_a = 1.0 if a_win else (0.5 if player_rows_map[match_db_id][a_id] == player_rows_map[match_db_id][b_id] else 0.0)
            delta = K_FACTOR * (score_a - expected_score(a_r, b_r))
            new_a = a_r + delta
            new_b = b_r - delta
            ratings[a_id] = (a_pid, new_a)
            ratings[b_id] = (b_pid, new_b)
            conn.execute(
                """INSERT INTO player_rating_history
                   (match_id, player_id, gametype, rating_before, rating_after, rating_delta)
                   VALUES(?,?,?,?,?,?)""",
                (match_db_id, a_pid, gametype, a_r, new_a, delta),
            )
            conn.execute(
                """INSERT INTO player_rating_history
                   (match_id, player_id, gametype, rating_before, rating_after, rating_delta)
                   VALUES(?,?,?,?,?,?)""",
                (match_db_id, b_pid, gametype, b_r, new_b, -delta),
            )

    for alias_id, (pid, r) in ratings.items():
        conn.execute(
            """INSERT INTO player_ratings(player_id, gametype, rating, matches_played)
               VALUES(?,?,?,1)
               ON CONFLICT(player_id, gametype) DO UPDATE SET
                 rating=excluded.rating, matches_played=matches_played+1""",
            (pid, gametype, r),
        )


player_rows_map = {}


def fail(msg, code=400):
    return jsonify({"status": "error", "message": msg}), code


@app.post("/api/ping")
def ping():
    return jsonify({"status": "ok"})


@app.post("/api/matches")
def post_match():
    raw_body = request.get_data()
    # Only auth: X-D0-Blind-ID-Detached-Signature (d0_blind_id). No secret on
    # the wire; the signer's ID fingerprint must be registered in DM_STATS_FPS.
    sig = request.headers.get("X-D0-Blind-ID-Detached-Signature")
    import sys
    fp = verify_detached(raw_body, sig)
    if fp is None:
        return fail("unknown or bad signature", 401)
    key_id, key_label = fp, FPS[fp]
    report = request.get_json(silent=True) or {}
    if report.get("schema_version") != 1:
        return fail("unsupported schema_version")
    for f in ("match_id", "gametype", "map", "players"):
        if not report.get(f):
            return fail(f"missing field: {f}")
    # ignore matches with no human players (bots only)
    if not any(not p.get("bot") for p in report["players"]):
        return jsonify({"status": "ok", "ignored": "bots-only"})

    content_hash = hashlib.sha256(
        json.dumps(report, sort_keys=True).encode()
    ).hexdigest()
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    server_name = report.get("server", {}).get("name", key_label)
    gametype = report["gametype"]
    profile = report.get("profile", "")

    conn = connect()
    try:
        conn.execute(
            """INSERT INTO servers(key_id, name, first_seen, last_seen)
               VALUES(?,?,?,?)
               ON CONFLICT(key_id) DO UPDATE SET
                 name=excluded.name, last_seen=excluded.last_seen""",
            (key_id, server_name, now, now),
        )
        try:
            cur = conn.execute(
                """INSERT INTO matches(server_key_id, match_id, gametype, profile, map,
                   started_at, received_at, duration, timelimit, fraglimit,
                   content_hash)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    key_id,
                    report["match_id"],
                    gametype,
                    profile,
                    report["map"],
                    report.get("started_at"),
                    now,
                    report.get("duration", 0),
                    report.get("timelimit", 0),
                    report.get("fraglimit", 0),
                    content_hash,
                ),
            )
        except sqlite3.IntegrityError:
            return jsonify({"status": "ok", "duplicate": True})
        match_db = cur.lastrowid

        frag_rows = []
        for p in report["players"]:
            if p.get("bot"):
                continue
            aid = alias_id(conn, p.get("nickname", "?"), now)
            iph = None
            if p.get("ip") and report.get("send_ip"):
                iph = hashlib.sha256((SALT + p["ip"]).encode()).hexdigest()
            mp = conn.execute(
                """INSERT INTO match_players(match_id, alias_id, team, score,
                   frags, deaths, suicides, teamkills, damage_dealt,
                   damage_received, playtime, winner, is_bot, ip_hash)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    match_db,
                    aid,
                    p.get("team"),
                    p.get("score", 0),
                    p.get("frags", 0),
                    p.get("deaths", 0),
                    p.get("suicides", 0),
                    p.get("teamkills", 0),
                    p.get("damage_dealt", 0),
                    p.get("damage_received", 0),
                    p.get("playtime", 0),
                    1 if p.get("winner") else 0,
                    1 if p.get("bot") else 0,
                    iph,
                ),
            ).lastrowid
            for wname, w in (p.get("weapons") or {}).items():
                if w.get("hits", 0) > w.get("shots", 0):
                    conn.rollback()
                    return fail(f"hits > shots for weapon {wname}")
                conn.execute(
                    """INSERT INTO match_player_weapons(match_player_id,
                       weapon, shots, hits, kills, deaths, damage)
                       VALUES(?,?,?,?,?,?,?)""",
                    (
                        mp,
                        wname,
                        w.get("shots", 0),
                        w.get("hits", 0),
                        w.get("kills", 0),
                        w.get("deaths", 0),
                        w.get("damage", 0),
                    ),
                )
            frag_rows.append((aid, p.get("team"), p.get("score", 0), p.get("winner", False)))

        player_rows_map[match_db] = {r[0]: r[2] for r in frag_rows}
        update_ratings(conn, match_db, gametype, frag_rows)
        player_rows_map.pop(match_db, None)

        conn.commit()
        return jsonify({"status": "ok", "match_db_id": match_db})
    finally:
        conn.close()


if __name__ == "__main__":
    init_db()
    app.run(host="127.0.0.1", port=5000)
