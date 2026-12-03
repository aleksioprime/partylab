from fastapi import HTTPException
import hashlib
import json
import os
import secrets
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from .catalog import GAMES, MIXED_GAME, FIELD_GAME, STOCK_GAME, LOUD_QUESTIONS

DATA = Path(os.environ.get("PARTYLAB_DATA", "data"))


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


@contextmanager
def connection(write=False):
    db = sqlite3.connect(DATA / "party.sqlite3", timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    try:
        if write:
            db.execute("BEGIN IMMEDIATE")
        yield db
        db.commit()
    finally:
        db.close()


def initialize():
    DATA.mkdir(parents=True, exist_ok=True)
    with connection(True) as db:
        if not db.execute("PRAGMA user_version").fetchone()[0]:
            for sql in [
                "CREATE TABLE games(id INTEGER PRIMARY KEY, version INTEGER NOT NULL)",
                "CREATE TABLE editions(game INTEGER REFERENCES games(id), version INTEGER, body TEXT NOT NULL, PRIMARY KEY(game,version))",
                "CREATE TABLE rooms(code TEXT PRIMARY KEY, game INTEGER, version INTEGER, state TEXT NOT NULL, host TEXT NOT NULL, invite TEXT, expires INTEGER, FOREIGN KEY(game,version) REFERENCES editions(game,version))",
                "CREATE TABLE commands(code TEXT REFERENCES rooms(code), id TEXT, PRIMARY KEY(code,id))",
                "CREATE TABLE settings(key TEXT PRIMARY KEY,value TEXT NOT NULL)",
            ]:
                db.execute(sql)
            for i, game in enumerate(GAMES, 1):
                db.execute("INSERT INTO games VALUES (?,1)", (i,))
                db.execute(
                    "INSERT INTO editions VALUES (?,1,?)", (i, game.model_dump_json())
                )
            db.execute("PRAGMA user_version=1")
        if db.execute("PRAGMA user_version").fetchone()[0] == 1:
            game_id = db.execute("INSERT INTO games(version) VALUES(1)").lastrowid
            db.execute(
                "INSERT INTO editions VALUES(?,1,?)",
                (game_id, MIXED_GAME.model_dump_json()),
            )
            # Upgrade only the original, untouched challenge pack. Active rooms keep edition 1.
            row = db.execute(
                "SELECT e.body FROM editions e JOIN games g ON g.id=e.game WHERE g.id=3 AND g.version=1 AND e.version=1"
            ).fetchone()
            original = GAMES[2]
            if (
                row
                and original.model_validate_json(row[0]).model_copy(
                    update={"title": original.title}
                )
                == original
                and json.loads(row[0])["title"] in (original.title, "Ловкие руки")
            ):
                trial = original.model_copy(deep=True)
                for card, unit in zip(trial.cards, ["см", "см", "сек"]):
                    card.kind, card.seconds, card.unit = "trial", 60, unit
                db.execute(
                    "INSERT INTO editions VALUES(3,2,?)", (trial.model_dump_json(),)
                )
                db.execute("UPDATE games SET version=2 WHERE id=3")
            db.execute("PRAGMA user_version=2")
        if db.execute("PRAGMA user_version").fetchone()[0] == 2:
            for game in (FIELD_GAME, STOCK_GAME):
                gid = db.execute("INSERT INTO games(version) VALUES(1)").lastrowid
                db.execute(
                    "INSERT INTO editions VALUES(?,1,?)", (gid, game.model_dump_json())
                )
            db.execute("PRAGMA user_version=3")
        if db.execute("PRAGMA user_version").fetchone()[0] == 3:
            db.execute(
                "CREATE TABLE tournaments(id TEXT PRIMARY KEY,title TEXT NOT NULL,mode TEXT NOT NULL,roster TEXT NOT NULL,owner TEXT NOT NULL,created TEXT NOT NULL)"
            )
            db.execute(
                "CREATE TABLE fixtures(tournament TEXT REFERENCES tournaments(id),seq INTEGER,game INTEGER,version INTEGER,rounds INTEGER,scale TEXT,code TEXT UNIQUE REFERENCES rooms(code),PRIMARY KEY(tournament,seq),FOREIGN KEY(game,version) REFERENCES editions(game,version))"
            )
            db.execute(
                "CREATE TABLE adjustments(tournament TEXT,seq INTEGER,id TEXT,entry TEXT,score INTEGER,reason TEXT,PRIMARY KEY(tournament,id),FOREIGN KEY(tournament,seq) REFERENCES fixtures(tournament,seq))"
            )
            db.execute("PRAGMA user_version=4")
        if db.execute("PRAGMA user_version").fetchone()[0] == 4:
            db.execute(
                "CREATE TABLE tournament_draws(tournament TEXT PRIMARY KEY REFERENCES tournaments(id),layout TEXT NOT NULL)"
            )
            db.execute(
                "CREATE TABLE replayed_fixtures(tournament TEXT,seq INTEGER,code TEXT UNIQUE REFERENCES rooms(code),changes TEXT NOT NULL,FOREIGN KEY(tournament,seq) REFERENCES fixtures(tournament,seq))"
            )
            db.execute("PRAGMA user_version=5")
        if db.execute("PRAGMA user_version").fetchone()[0] == 5:
            db.execute(
                "CREATE TABLE users(id TEXT PRIMARY KEY,name TEXT NOT NULL,name_key TEXT NOT NULL UNIQUE,credential TEXT NOT NULL UNIQUE,can_edit INTEGER NOT NULL,can_admin INTEGER NOT NULL,blocked INTEGER NOT NULL,revision INTEGER NOT NULL)"
            )
            db.execute("PRAGMA user_version=6")
        if db.execute("PRAGMA user_version").fetchone()[0] == 6:
            # First editions identify the built-in packs even when earlier upgrades
            # allocated IDs after user-created games.
            for old, template in [
                ("Слово за слово", GAMES[0]),
                ("Ловкие руки", GAMES[2]),
                ("Общий ритм", GAMES[3]),
                ("Вижу и слышу", MIXED_GAME),
                ("Темы и цены", FIELD_GAME),
                ("Ставка на число", STOCK_GAME),
            ]:
                first = db.execute(
                    "SELECT game,body FROM editions WHERE version=1 AND json_extract(body,'$.title') IN (?,?) ORDER BY game LIMIT 1",
                    (old, template.title),
                ).fetchone()
                if (
                    not first
                    or template.model_validate_json(first["body"]).model_copy(
                        update={"title": template.title}
                    )
                    != template
                ):
                    continue
                params = (template.title, first["game"], old)
                db.execute(
                    "UPDATE editions SET body=json_set(body,'$.title',?) WHERE game=? AND json_extract(body,'$.title')=?",
                    params,
                )
                db.execute(
                    "UPDATE rooms SET state=json_set(state,'$.title',?) WHERE game=? AND json_extract(state,'$.title')=?",
                    params,
                )
            db.execute("PRAGMA user_version=7")
        if db.execute("PRAGMA user_version").fetchone()[0] == 7:
            db.execute("ALTER TABLE users RENAME TO old_users")
            db.execute(
                "CREATE TABLE users(id TEXT PRIMARY KEY,name TEXT NOT NULL,email TEXT COLLATE NOCASE UNIQUE,password_hash TEXT,is_admin INTEGER NOT NULL DEFAULT 0,blocked INTEGER NOT NULL DEFAULT 0,revision INTEGER NOT NULL DEFAULT 0)"
            )
            db.execute(
                "INSERT INTO users(id,name,is_admin,blocked,revision) SELECT id,name,can_admin,blocked,revision FROM old_users"
            )
            db.execute("DROP TABLE old_users")
            db.execute("DELETE FROM settings WHERE key IN ('admin','editor')")
            db.execute(
                "CREATE TABLE user_games(uid TEXT REFERENCES users(id),game INTEGER REFERENCES games(id),PRIMARY KEY(uid,game))"
            )
            db.execute(
                "CREATE TABLE account_sessions(token TEXT PRIMARY KEY,uid TEXT REFERENCES users(id),expires INTEGER NOT NULL)"
            )
            db.execute("CREATE INDEX account_session_user ON account_sessions(uid)")
            db.execute(
                "CREATE TABLE avatars(uid TEXT PRIMARY KEY REFERENCES users(id),content BLOB NOT NULL)"
            )
            db.execute("PRAGMA user_version=8")
        if db.execute("PRAGMA user_version").fetchone()[0] == 8:
            db.execute(
                "ALTER TABLE rooms ADD COLUMN account_id TEXT REFERENCES users(id)"
            )
            db.execute(
                "ALTER TABLE rooms ADD COLUMN delegated INTEGER NOT NULL DEFAULT 0"
            )
            db.execute(
                "ALTER TABLE tournaments ADD COLUMN account_id TEXT REFERENCES users(id)"
            )
            db.execute("PRAGMA user_version=9")
        if db.execute("PRAGMA user_version").fetchone()[0] == 9:
            row = db.execute(
                "SELECT game,body FROM editions JOIN games ON games.id=editions.game "
                "WHERE games.version=1 AND editions.version=1 AND json_extract(body,'$.title')=?",
                (GAMES[0].title,),
            ).fetchone()
            if row and GAMES[0].model_validate_json(row["body"]) == GAMES[0]:
                db.execute(
                    "INSERT INTO editions VALUES(?,2,?)",
                    (row["game"], LOUD_QUESTIONS.model_dump_json()),
                )
                db.execute("UPDATE games SET version=2 WHERE id=?", (row["game"],))
            db.execute("PRAGMA user_version=10")


def room(db, code):
    from fastapi import HTTPException

    row = db.execute("SELECT * FROM rooms WHERE code=?", (code,)).fetchone()
    if not row:
        raise HTTPException(404, "Комната не найдена")
    return row, json.loads(row["state"])


def edition(db, game, version=None):
    row = db.execute(
        "SELECT e.* FROM editions e JOIN games g ON e.game=g.id WHERE g.id=? AND e.version=COALESCE(?,g.version)",
        (game, version),
    ).fetchone()
    if not row:
        raise HTTPException(404, "Игра не найдена")
    return dict(id=game, version=row["version"], **json.loads(row["body"]))


def create_room(db, game, rounds, players, teams, token, **extra):
    while True:
        code = str(secrets.randbelow(900000) + 100000)
        if not db.execute("SELECT 1 FROM rooms WHERE code=?", (code,)).fetchone():
            break
    state = dict(
        title=game["title"],
        phase="lobby",
        round=0,
        rounds=rounds,
        revision=0,
        players=players,
        teams=teams,
        events=[],
        **extra,
    )
    db.execute(
        "INSERT INTO rooms(code,game,version,state,host,invite,expires) VALUES(?,?,?,?,?,NULL,NULL)",
        (code, game["id"], game["version"], json.dumps(state), digest(token)),
    )
    return code
