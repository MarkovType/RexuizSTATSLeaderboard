# ============================================================
# website/app.py — read-only Flask views over app/dm.db
# (mirrors the CTS website pattern: the ingest API is the only
# writer; this app never modifies the database)
# ============================================================

import re
import sqlite3
from pathlib import Path

from flask import Flask, abort, render_template, request
from markupsafe import Markup, escape

BASE_DIR = Path(__file__).resolve().parent
DATABASE = BASE_DIR.parent / "app" / "dm.db"

app = Flask(
    __name__,
    template_folder="templates",
    static_folder="static",
)

# Quake color codes: ^0..^9, ^xRGB, ^^ (literal ^)
QCOLOR = re.compile(r"\^([0-9])|\^[xX]([0-9a-fA-F]{3})|(\^\^)")
QCOLOR_MAP = {
    "0": "#000000", "1": "#e03030", "2": "#30e030", "3": "#e0e030",
    "4": "#3030e0", "5": "#30e0e0", "6": "#e030e0", "7": "#e5e5e5",
    "8": "#858585", "9": "#b0b0b0",
}


@app.template_filter("qcolor")
def qcolor(name):
    """Render a Quake-colored nickname as HTML spans, hiding the ^ codes."""
    if not name:
        return ""
    out = []
    span_open = False
    pos = 0
    for m in QCOLOR.finditer(name):
        out.append(escape(name[pos:m.start()]))
        if m.group(3):  # ^^ -> literal ^
            out.append(escape("^"))
        elif m.group(2):  # ^xRGB
            color = "#" + m.group(2).lower()
            if span_open:
                out.append("</span>")
            out.append(Markup(f'<span style="color:{color}">'))
            span_open = True
        else:  # ^0..^9
            color = QCOLOR_MAP.get(m.group(1), "#e5e5e5")
            if span_open:
                out.append("</span>")
            out.append(Markup(f'<span style="color:{color}">'))
            span_open = True
        pos = m.end()
    out.append(escape(name[pos:]))
    if span_open:
        out.append("</span>")
    return Markup("".join(str(p) for p in out))


def get_db():
    if not DATABASE.exists():
        raise RuntimeError(f"Database not found: {DATABASE}")
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn


def query_one(sql, params=()):
    conn = get_db()
    try:
        return conn.execute(sql, params).fetchone()
    finally:
        conn.close()


def query_all(sql, params=()):
    conn = get_db()
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()



@app.context_processor
def inject_servers():
    sel = request.args.get("server") or "all"
    name = "all servers"
    if sel != "all":
        row = query_one("SELECT name FROM servers WHERE key_id = ?", (sel,))
        if row:
            name = row["name"]
    gsel = request.args.get("gametype") or ""
    gts = [r[0] for r in query_all("SELECT DISTINCT gametype FROM matches ORDER BY gametype")]
    psel = request.args.get("profile") or ""
    pts = [r[0] for r in query_all("SELECT DISTINCT profile FROM matches WHERE profile != '' ORDER BY profile")]
    return {"servers": all_servers(), "sel_server": sel, "sel_name": name,
            "gametypes": gts, "sel_gametype": gsel,
            "profiles": pts, "sel_profile": psel}


def server_filter():
    """Returns (where_sql_fragment, params, server_name) for the ?server= filter.
    Default 'all' -> no filtering (stats from all servers combined)."""
    servers = query_all("SELECT key_id, name FROM servers ORDER BY name")
    sel = request.args.get("server") or "all"
    if sel != "all":
        row = query_one("SELECT key_id, name FROM servers WHERE key_id = ?", (sel,))
        if row:
            return " AND m.server_key_id = ?", [row["key_id"]], row["name"]
    return "", [], "all"


def gametype_filter():
    """?gametype= filter -> (sql fragment referencing alias m, params)."""
    g = request.args.get("gametype") or ""
    if g:
        return " AND m.gametype = ?", [g]
    return "", []


def profile_filter():
    """?profile= filter -> (sql fragment referencing alias m, params)."""
    p = request.args.get("profile") or ""
    if p:
        return " AND m.profile = ?", [p]
    return "", []


def all_servers():
    return query_all("SELECT key_id, name FROM servers ORDER BY name")


MATCH_SELECT = """
    SELECT m.id, m.map, m.gametype, m.profile, m.received_at, m.started_at,
           m.duration, s.name AS server,
           (SELECT COUNT(*) FROM match_players mp WHERE mp.match_id = m.id) AS players
    FROM matches m JOIN servers s ON s.key_id = m.server_key_id
"""


# ============================================================
# HOME
# ============================================================

@app.route("/")
def index():
    fsql, fparams, _selname = server_filter()
    gsql, gparams = gametype_filter()
    psql, pparams = profile_filter()
    matches = query_all(
        MATCH_SELECT + " WHERE 1=1" + fsql + gsql + psql + " ORDER BY m.id DESC LIMIT 20",
        fparams + gparams + pparams,
    )
    # subquery fragment for queries that go through match_players
    gsub = ""
    gsub_params = []
    if fsql or gsql or psql:
        gsub = " AND mp.match_id IN (SELECT id FROM matches m WHERE 1=1" + fsql + gsql + psql + ")"
        gsub_params = fparams + gparams + pparams

    most_frags = query_one(
        """
        SELECT p.id AS player_id, p.canonical_name,
               SUM(mp.frags) AS total_frags, COUNT(*) AS matches
        FROM match_players mp
        JOIN player_aliases pa ON pa.id = mp.alias_id
        JOIN players p ON p.id = pa.player_id
        WHERE mp.is_bot = 0
        """
        + gsub
        + """
        GROUP BY p.id ORDER BY total_frags DESC LIMIT 1
        """, params=gsub_params
    )

    most_damage = query_one(
        """
        SELECT p.id AS player_id, p.canonical_name,
               SUM(w.damage) AS total_damage, COUNT(DISTINCT mp.match_id) AS matches
        FROM match_player_weapons w
        JOIN match_players mp ON mp.id = w.match_player_id
        JOIN player_aliases pa ON pa.id = mp.alias_id
        JOIN players p ON p.id = pa.player_id
        WHERE mp.is_bot = 0
        """
        + gsub
        + """
        GROUP BY p.id ORDER BY total_damage DESC LIMIT 1
        """, params=gsub_params
    )

    best_elo = query_one(
        """
        SELECT p.id AS player_id, p.canonical_name, pr.rating, pr.matches_played
        FROM player_ratings pr JOIN players p ON p.id = pr.player_id
        WHERE pr.gametype = COALESCE(NULLIF(?, ''), pr.gametype)
        ORDER BY pr.rating DESC LIMIT 1
        """, (request.args.get("gametype") or "",)
    )

    weapon_acc = query_all(
        """
        SELECT w.weapon AS weapon,
               p.id AS player_id, p.canonical_name,
               SUM(w.shots) AS shots, SUM(w.hits) AS hits,
               100.0 * SUM(w.hits) / NULLIF(SUM(w.shots), 0) AS acc
        FROM match_player_weapons w
        JOIN match_players mp ON mp.id = w.match_player_id
        JOIN player_aliases pa ON pa.id = mp.alias_id
        JOIN players p ON p.id = pa.player_id
        WHERE mp.is_bot = 0
        """
        + gsub
        + """
        GROUP BY w.weapon, p.id HAVING SUM(w.shots) >= 1
        ORDER BY w.weapon, acc DESC
        """, params=gsub_params
    )
    best_per_weapon = {}
    for r in weapon_acc:
        best_per_weapon.setdefault(r["weapon"], r)

    gametypes = [
        r[0]
        for r in query_all(
            "SELECT DISTINCT m.gametype FROM matches m WHERE 1=1" + fsql + " ORDER BY m.gametype",
            fparams,
        )
    ]
    profiles = [
        r[0]
        for r in query_all(
            "SELECT DISTINCT m.profile FROM matches m WHERE 1=1" + fsql + " AND m.profile != '' ORDER BY m.profile",
            fparams,
        )
    ]

    best_acc = query_one(
        """
        SELECT p.id AS player_id, p.canonical_name,
               SUM(w.shots) AS shots, SUM(w.hits) AS hits,
               100.0 * SUM(w.hits) / NULLIF(SUM(w.shots), 0) AS acc
        FROM match_player_weapons w
        JOIN match_players mp ON mp.id = w.match_player_id
        JOIN player_aliases pa ON pa.id = mp.alias_id
        JOIN players p ON p.id = pa.player_id
        WHERE mp.is_bot = 0
        """
        + gsub
        + """
        GROUP BY p.id HAVING SUM(w.shots) >= 100
        ORDER BY acc DESC LIMIT 1
        """, params=gsub_params
    )

    servers = query_all(
        "SELECT name FROM servers ORDER BY name"
    )
    server_names = ", ".join(r["name"] for r in servers) or "none yet"

    return render_template(
        "index.html", matches=matches, most_frags=most_frags, best_acc=best_acc,
        most_damage=most_damage, best_elo=best_elo, best_per_weapon=best_per_weapon,
        gametypes=gametypes, profiles=profiles, sel_gametype=request.args.get("gametype") or "",
        server_names=server_names,
    )


# ============================================================
# MATCHES
# ============================================================

@app.route("/matches")
def matches_page():
    page = max(request.args.get("page", 1, type=int), 1)
    per_page = 50

    fsql, fparams, _ = server_filter()
    gsql, gparams = gametype_filter()
    psql, pparams = profile_filter()
    total = query_one("SELECT COUNT(*) FROM matches m WHERE 1=1" + fsql + gsql + psql, fparams + gparams + pparams)[0]
    rows = query_all(
        MATCH_SELECT + " WHERE 1=1" + fsql + gsql + psql + " ORDER BY m.id DESC LIMIT ? OFFSET ?",
        fparams + gparams + pparams + [per_page, (page - 1) * per_page],
    )
    pages = max((total + per_page - 1) // per_page, 1)

    return render_template(
        "matches.html", matches=rows, page=page, pages=pages,
        servers=all_servers(), sel_server=request.args.get("server") or "all",
    )


@app.route("/match/<int:match_id>")
def match_page(match_id):
    match = query_one(
        MATCH_SELECT + " WHERE m.id = ?", (match_id,)
    )
    if not match:
        abort(404)

    players = query_all(
        """
        SELECT mp.*, pa.name, pa.player_id,
               p.canonical_name
        FROM match_players mp
        JOIN player_aliases pa ON pa.id = mp.alias_id
        JOIN players p ON p.id = pa.player_id
        WHERE mp.match_id = ?
        ORDER BY mp.score DESC, mp.frags DESC
        """,
        (match_id,),
    )

    players = [dict(p) for p in players]
    for p in players:
        p["weapons"] = query_all(
            """SELECT weapon, shots, hits, kills, deaths, damage
               FROM match_player_weapons WHERE match_player_id = ?
               ORDER BY kills DESC""",
            (p["id"],),
        )

    return render_template("match.html", match=match, players=players)


# ============================================================
# LEADERBOARD
# ============================================================

@app.route("/leaderboard")
def leaderboard():
    fsql, fparams, _ = server_filter()
    psql, pparams = profile_filter()
    gametypes = [
        r[0]
        for r in query_all(
            "SELECT DISTINCT m.gametype FROM matches m WHERE 1=1" + fsql + " ORDER BY m.gametype",
            fparams,
        )
    ]
    gametype = request.args.get("gametype") or (gametypes[0] if gametypes else "dm")
    msub_extra = fsql + psql
    mparams = fparams + pparams
    page = max(request.args.get("page", 1, type=int), 1)
    per_page = 50

    total = query_one(
        "SELECT COUNT(*) FROM player_ratings WHERE gametype = ?",
        (gametype,),
    )[0]

    rows = query_all(
        """
        SELECT p.id AS player_id, p.canonical_name,
               pr.rating, pr.matches_played,
               COALESCE(s.wins, 0) AS wins,
               COALESCE(s.frags, 0) AS frags,
               COALESCE(s.deaths, 0) AS deaths,
               COALESCE(s.shots, 0) AS shots_total,
               COALESCE(s.hits, 0) AS hits_total,
               COALESCE(100.0 * COALESCE(s.hits, 0) / NULLIF(COALESCE(s.shots, 0), 0), 0.0) AS acc
        FROM player_ratings pr
        JOIN players p ON p.id = pr.player_id
        LEFT JOIN (
            SELECT pa.player_id,
                   SUM(CASE WHEN mp.winner = 1 THEN 1 ELSE 0 END) AS wins,
                   SUM(mp.frags) AS frags,
                   SUM(mp.deaths) AS deaths,
                   SUM(w.shots) AS shots,
                   SUM(w.hits) AS hits
            FROM match_players mp
            JOIN player_aliases pa ON pa.id = mp.alias_id
            JOIN matches m ON m.id = mp.match_id
            LEFT JOIN match_player_weapons w ON w.match_player_id = mp.id
            WHERE m.gametype = ? AND mp.is_bot = 0""" + msub_extra + """
            GROUP BY pa.player_id
        ) s ON s.player_id = p.id
        WHERE pr.gametype = ?
        ORDER BY pr.rating DESC
        LIMIT ? OFFSET ?
        """,
        (gametype,) + tuple(mparams) + (gametype, per_page, (page - 1) * per_page),
    )
    pages = max((total + per_page - 1) // per_page, 1)

    return render_template(
        "leaderboard.html",
        rows=rows,
        gametypes=gametypes,
        gametype=gametype,
        page=page,
        pages=pages,
        per_page=per_page,
    )


# ============================================================
# PLAYERS
# ============================================================

@app.route("/players")
def players_page():
    search = request.args.get("q", "").strip()
    page = max(request.args.get("page", 1, type=int), 1)
    per_page = 50
    fsql, fparams, _ = server_filter()
    gsql, gparams = gametype_filter()
    psql, pparams = profile_filter()
    msub_mp = ""
    if fsql or gsql or psql:
        msub_mp = " AND mp.match_id IN (SELECT id FROM matches m WHERE 1=1" + fsql + gsql + psql + ")"
    mparams = fparams + gparams + pparams

    if search:
        pattern = f"%{search}%"
        total = query_one(
            "SELECT COUNT(*) FROM players WHERE canonical_name LIKE ?",
            (pattern,),
        )[0]
        rows = query_all(
            """
            SELECT p.id, p.canonical_name,
                   (SELECT COUNT(*) FROM player_aliases pa WHERE pa.player_id = p.id) AS alias_count,
               COALESCE(s.matches, 0) AS matches,
               COALESCE(s.frags, 0) AS frags,
               COALESCE(s.deaths, 0) AS deaths
            FROM players p
            LEFT JOIN (
                SELECT pa.player_id, COUNT(DISTINCT mp.match_id) AS matches,
                       SUM(mp.frags) AS frags, SUM(mp.deaths) AS deaths
                FROM match_players mp
                JOIN player_aliases pa ON pa.id = mp.alias_id
                WHERE mp.is_bot = 0""" + msub_mp + """
                GROUP BY pa.player_id
            ) s ON s.player_id = p.id
            WHERE p.canonical_name LIKE ?
            ORDER BY p.canonical_name
            LIMIT ? OFFSET ?
            """,
            (pattern,) + tuple(mparams) + (per_page, (page - 1) * per_page),
        )
    else:
        total = query_one("SELECT COUNT(*) FROM players")[0]
        rows = query_all(
            """
            SELECT p.id, p.canonical_name,
                   (SELECT COUNT(*) FROM player_aliases pa WHERE pa.player_id = p.id) AS alias_count,
               COALESCE(s.matches, 0) AS matches,
               COALESCE(s.frags, 0) AS frags,
               COALESCE(s.deaths, 0) AS deaths
            FROM players p
            LEFT JOIN (
                SELECT pa.player_id, COUNT(DISTINCT mp.match_id) AS matches,
                       SUM(mp.frags) AS frags, SUM(mp.deaths) AS deaths
                FROM match_players mp
                JOIN player_aliases pa ON pa.id = mp.alias_id
                WHERE mp.is_bot = 0""" + msub_mp + """
                GROUP BY pa.player_id
            ) s ON s.player_id = p.id
            ORDER BY p.canonical_name
            LIMIT ? OFFSET ?
            """,
            tuple(mparams) + (per_page, (page - 1) * per_page),
        )

    pages = max((total + per_page - 1) // per_page, 1)
    return render_template(
        "players.html", players=rows, search=search, page=page, pages=pages
    )


@app.route("/player/<int:player_id>")
def player_page(player_id):
    fsql, fparams, _ = server_filter()
    gsql, gparams = gametype_filter()
    psql, pparams = profile_filter()
    msub = fsql + gsql + psql
    mparams = fparams + gparams + pparams
    msub_mp = ""
    if msub:
        msub_mp = " AND mp.match_id IN (SELECT id FROM matches m WHERE 1=1" + msub + ")"
    player = query_one(
        "SELECT id, canonical_name FROM players WHERE id = ?", (player_id,)
    )
    if not player:
        abort(404)

    aliases = query_all(
        """SELECT name, first_seen, last_seen FROM player_aliases
           WHERE player_id = ? ORDER BY name""",
        (player_id,),
    )

    ratings = query_all(
        "SELECT gametype, rating, matches_played FROM player_ratings WHERE player_id = ?"
        + (gsql.replace("m.gametype", "gametype") if gsql else "")
        + " ORDER BY rating DESC",
        (player_id,) + tuple(gparams),
    )

    stats = query_one(
        """
        SELECT COUNT(DISTINCT mp.match_id) AS matches,
               SUM(CASE WHEN mp.winner = 1 THEN 1 ELSE 0 END) AS wins,
               SUM(mp.frags) AS frags,
               SUM(mp.deaths) AS deaths,
               SUM(mp.damage_dealt) AS damage,
               COALESCE((SELECT SUM(w.shots) FROM match_player_weapons w
                         JOIN match_players mp2 ON mp2.id = w.match_player_id
                         JOIN player_aliases pa2 ON pa2.id = mp2.alias_id
                         WHERE pa2.player_id = ? AND mp2.is_bot = 0), 0) AS shots,
               COALESCE((SELECT SUM(w.hits) FROM match_player_weapons w
                         JOIN match_players mp2 ON mp2.id = w.match_player_id
                         JOIN player_aliases pa2 ON pa2.id = mp2.alias_id
                         WHERE pa2.player_id = ? AND mp2.is_bot = 0), 0) AS hits
        FROM match_players mp
        JOIN player_aliases pa ON pa.id = mp.alias_id
        WHERE pa.player_id = ? AND mp.is_bot = 0
        """ + msub_mp + """
        """,
        (player_id, player_id, player_id) + tuple(mparams),
    ) or {
        "matches": 0, "wins": 0, "frags": 0, "deaths": 0,
        "damage": 0, "shots": 0, "hits": 0,
    }
    stats = {k: (stats[k] or 0) for k in stats.keys()}

    weapons = query_all(
        """
        SELECT w.weapon, SUM(w.shots) AS shots, SUM(w.hits) AS hits,
               SUM(w.kills) AS kills, SUM(w.deaths) AS deaths, SUM(w.damage) AS damage
        FROM match_player_weapons w
        JOIN match_players mp ON mp.id = w.match_player_id
        JOIN player_aliases pa ON pa.id = mp.alias_id
        WHERE pa.player_id = ? AND mp.is_bot = 0
        """ + msub_mp + """
        GROUP BY w.weapon ORDER BY kills DESC
        """,
        (player_id,) + tuple(mparams),
    )

    history = query_all(
        """
        SELECT mp.match_id, mp.score, mp.frags, mp.deaths, m.gametype,
               m.map, m.received_at
        FROM match_players mp
        JOIN player_aliases pa ON pa.id = mp.alias_id
        JOIN matches m ON m.id = mp.match_id
        WHERE pa.player_id = ?
        """ + msub + """
        ORDER BY m.id DESC LIMIT 100
        """,
        (player_id,) + tuple(mparams),
    )

    kd_history = [
        dict(r)
        for r in query_all(
            """
            SELECT m.id, m.received_at, mp.frags, mp.deaths
            FROM match_players mp
            JOIN player_aliases pa ON pa.id = mp.alias_id
            JOIN matches m ON m.id = mp.match_id
            WHERE pa.player_id = ? AND mp.is_bot = 0
            """ + msub + """
            ORDER BY m.id ASC
            """,
            (player_id,) + tuple(mparams),
        )
    ]

    return render_template(
        "player.html",
        player=player,
        aliases=aliases,
        ratings=ratings,
        stats=stats,
        weapons=weapons,
        history=history,
        kd_history=kd_history,
    )


# ============================================================
# MAPS
# ============================================================

@app.route("/maps")
def maps_page():
    search = request.args.get("q", "").strip()
    page = max(request.args.get("page", 1, type=int), 1)
    per_page = 50
    fsql, fparams, _ = server_filter()
    gsql, gparams = gametype_filter()
    psql, pparams = profile_filter()
    msub = fsql.replace("m.", "") + gsql.replace("m.", "") + psql.replace("m.", "")
    mparams = fparams + gparams + pparams
    fsql = msub

    if search:
        pattern = f"%{search}%"
        total = query_one(
            "SELECT COUNT(DISTINCT map) FROM matches WHERE map LIKE ?" + fsql,
            (pattern,) + tuple(mparams),
        )[0]
        rows = query_all(
            """SELECT map AS name, COUNT(*) AS matches FROM matches
               WHERE map LIKE ?""" + fsql + """ GROUP BY map ORDER BY matches DESC, map
               LIMIT ? OFFSET ?""",
            (pattern,) + tuple(mparams) + (per_page, (page - 1) * per_page),
        )
    else:
        total = query_one("SELECT COUNT(DISTINCT map) FROM matches WHERE 1=1" + fsql, mparams)[0]
        rows = query_all(
            """SELECT map AS name, COUNT(*) AS matches FROM matches
               WHERE 1=1""" + fsql + """ GROUP BY map ORDER BY matches DESC, map
               LIMIT ? OFFSET ?""",
            tuple(mparams) + (per_page, (page - 1) * per_page),
        )

    pages = max((total + per_page - 1) // per_page, 1)
    return render_template(
        "maps.html", maps=rows, search=search, page=page, pages=pages,
        servers=all_servers(), sel_server=request.args.get("server") or "all",
    )


@app.route("/map/<path:mapname>")
def map_page(mapname):
    fsql, fparams, _ = server_filter()
    gsql, gparams = gametype_filter()
    psql, pparams = profile_filter()
    msub = fsql + gsql + psql
    mparams = fparams + gparams + pparams
    total = query_one(
        "SELECT COUNT(*) FROM matches m WHERE m.map = ?" + msub, (mapname,) + tuple(mparams)
    )[0]

    top = query_all(
        """
        SELECT mp.match_id, mp.score, mp.frags, mp.deaths, m.received_at,
               pa.name, pa.player_id
        FROM match_players mp
        JOIN player_aliases pa ON pa.id = mp.alias_id
        JOIN matches m ON m.id = mp.match_id
        WHERE m.map = ? AND mp.is_bot = 0""" + msub + """
        ORDER BY mp.score DESC, mp.frags DESC
        LIMIT 20
        """,
        (mapname,) + tuple(mparams),
    )

    return render_template(
        "map.html", mapname=mapname, total_matches=total, top=top
    )


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5001)
