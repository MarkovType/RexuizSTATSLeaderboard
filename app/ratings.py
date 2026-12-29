# ============================================================
# app/ratings.py — rating computation & full recomputation
# ============================================================

import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DB = BASE_DIR / "dm.db"

K_FACTOR = 32.0
START_RATING = 1000.0


def expected_score(rating_a, rating_b):
    return 1.0 / (1.0 + 10 ** ((rating_b - rating_a) / 400.0))


def recompute_all(db_path=DB):
    """Recompute all ratings from scratch by replaying matches in order."""
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("DELETE FROM player_ratings")
    conn.execute("DELETE FROM player_rating_history")

    ratings = {}  # (player_id, gametype) -> rating
    matches = conn.execute(
        """SELECT m.id, m.gametype FROM matches m
           JOIN match_players mp ON mp.match_id = m.id
           WHERE mp.is_bot = 0
           GROUP BY m.id ORDER BY m.id"""
    ).fetchall()

    for match_id, gametype in matches:
        rows = conn.execute(
            """SELECT mp.alias_id, pa.player_id, mp.score
               FROM match_players mp
               JOIN player_aliases pa ON pa.id = mp.alias_id
               WHERE mp.match_id = ? AND mp.is_bot = 0""",
            (match_id,),
        ).fetchall()
        if len(rows) < 2:
            continue
        current = {}
        for _alias, pid, _score in rows:
            current[pid] = ratings.get((pid, gametype), START_RATING)
        pids = [r[1] for r in rows]
        for i in range(len(pids)):
            for j in range(i + 1, len(pids)):
                a, b = pids[i], pids[j]
                sa = rows[i][2]
                sb = rows[j][2]
                score_a = 1.0 if sa > sb else (0.5 if sa == sb else 0.0)
                ra, rb = current[a], current[b]
                delta = K_FACTOR * (score_a - expected_score(ra, rb))
                current[a] = ra + delta
                current[b] = rb - delta
                conn.execute(
                    """INSERT INTO player_rating_history
                       (match_id, player_id, gametype, rating_before, rating_after, rating_delta)
                       VALUES(?,?,?,?,?,?)""",
                    (match_id, a, gametype, ra, ra + delta, delta),
                )
                conn.execute(
                    """INSERT INTO player_rating_history
                       (match_id, player_id, gametype, rating_before, rating_after, rating_delta)
                       VALUES(?,?,?,?,?,?)""",
                    (match_id, b, gametype, rb, rb - delta, -delta),
                )
        for pid, r in current.items():
            ratings[(pid, gametype)] = r
            conn.execute(
                """INSERT INTO player_ratings(player_id, gametype, rating, matches_played)
                   VALUES(?,?,?,1)
                   ON CONFLICT(player_id, gametype) DO UPDATE SET
                     rating=excluded.rating, matches_played=matches_played+1""",
                (pid, gametype, r),
            )

    conn.commit()
    conn.close()


if __name__ == "__main__":
    recompute_all()
    print("ratings recomputed")
