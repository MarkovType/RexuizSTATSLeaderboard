# ============================================================
# app/alias_merger.py — merge two players' aliases into one
# canonical identity. Adapted from the CTS project workflow.
#
# Usage:
#   python alias_merger.py <canonical_player_id> <alias_id_to_merge>
#   python alias_merger.py --list          # list players + aliases
#   python alias_merger.py --csv player_aliases.csv   # import merges
# ============================================================

import csv
import sqlite3
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DB = BASE_DIR / "dm.db"


def connect():
    conn = sqlite3.connect(DB)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def list_players():
    conn = connect()
    for pid, name in conn.execute("SELECT id, canonical_name FROM players ORDER BY id"):
        aliases = conn.execute(
            "SELECT id, name FROM player_aliases WHERE player_id=? ORDER BY name",
            (pid,),
        ).fetchall()
        print(f"[{pid}] {name}")
        for aid, aname in aliases:
            print(f"    ({aid}) {aname}")
    conn.close()


def merge(canonical_id, alias_id):
    conn = connect()
    alias = conn.execute(
        "SELECT player_id, name FROM player_aliases WHERE id=?", (alias_id,)
    ).fetchone()
    if not alias:
        print(f"no alias {alias_id}")
        return 1
    old_pid, name = alias
    if old_pid == canonical_id:
        print("alias already belongs to that player")
        return 0
    conn.execute(
        "UPDATE player_aliases SET player_id=? WHERE id=?", (canonical_id, alias_id)
    )
    # remove the old canonical player if it has no aliases left
    remaining = conn.execute(
        "SELECT COUNT(*) FROM player_aliases WHERE player_id=?", (old_pid,)
    ).fetchone()[0]
    if remaining == 0:
        conn.execute("DELETE FROM players WHERE id=?", (old_pid,))
    conn.commit()
    print(f"merged alias '{name}' ({alias_id}) into player {canonical_id}")
    conn.close()
    return 0


def import_csv(path):
    conn = connect()
    with open(path, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            canonical = row.get("canonical_name", "").strip()
            alias_name = row.get("alias", "").strip()
            if not canonical or not alias_name:
                continue
            pid = conn.execute(
                "SELECT id FROM players WHERE canonical_name=?", (canonical,)
            ).fetchone()
            pid = pid[0] if pid else conn.execute(
                "INSERT INTO players(canonical_name) VALUES(?)", (canonical,)
            ).lastrowid
            conn.execute(
                """INSERT INTO player_aliases(player_id, name) VALUES(?,?)
                   ON CONFLICT(name) DO UPDATE SET player_id=excluded.player_id""",
                (pid, alias_name),
            )
    conn.commit()
    conn.close()
    print("csv imported")
    return 0


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "--list":
        list_players()
    elif len(sys.argv) >= 2 and sys.argv[1] == "--csv":
        sys.exit(import_csv(sys.argv[2]))
    elif len(sys.argv) >= 3:
        sys.exit(merge(int(sys.argv[1]), int(sys.argv[2])))
    else:
        print(__doc__)
        sys.exit(1)
