"""User management through a signed-in administrator account."""

import sqlite3
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field
from .accounts import (
    Registration,
    create_account,
    email_value,
    game_access,
    name_value,
    password_hash,
    require_admin,
)
from .storage import connection

router = APIRouter(prefix="/api/admin/users")


class NewUser(Registration):
    is_admin: bool = False
    games: list[int] = Field(default_factory=list, max_length=10000)


class Change(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    email: str = Field(min_length=3, max_length=254)
    is_admin: bool
    blocked: bool
    games: list[int] = Field(max_length=10000)
    revision: int = Field(ge=0)
    password: str | None = Field(default=None, min_length=8, max_length=256)


def set_games(db, uid, games):
    ids = set(games)
    if not ids <= {r[0] for r in db.execute("SELECT id FROM games")}:
        raise HTTPException(422, "Проверьте выбранные игры")
    db.execute("DELETE FROM user_games WHERE uid=?", (uid,))
    db.executemany("INSERT INTO user_games VALUES(?,?)", [(uid, g) for g in ids])


@router.get("")
def users(request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    with connection() as db:
        require_admin(db, request)
        return [
            dict(row, games=game_access(db, row["id"]))
            for row in db.execute(
                "SELECT id,name,email,is_admin,blocked,revision FROM users ORDER BY name,email"
            )
        ]


@router.post("")
def create(data: NewUser, request: Request):
    with connection(True) as db:
        require_admin(db, request)
        uid = create_account(db, data, data.is_admin)
        set_games(db, uid, data.games)
        return {"id": uid}


@router.post("/{uid}")
def update(uid: str, data: Change, request: Request):
    with connection(True) as db:
        require_admin(db, request)
        user = db.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
        if not user:
            raise HTTPException(404, "Пользователь не найден")
        if user["revision"] != data.revision:
            raise HTTPException(409, "Пользователь изменился. Обновите список")
        if (
            user["is_admin"]
            and (data.blocked or not data.is_admin)
            and not db.execute(
                "SELECT 1 FROM users WHERE id<>? AND blocked=0 AND is_admin=1 AND password_hash IS NOT NULL",
                (uid,),
            ).fetchone()
        ):
            raise HTTPException(
                409, "Должен остаться хотя бы один действующий администратор"
            )
        try:
            db.execute(
                "UPDATE users SET name=?,email=?,is_admin=?,blocked=?,revision=revision+1 WHERE id=?",
                (
                    name_value(data.name),
                    email_value(data.email),
                    data.is_admin,
                    data.blocked,
                    uid,
                ),
            )
        except sqlite3.IntegrityError:
            raise HTTPException(409, "Эта почта уже используется")
        set_games(db, uid, data.games)
        if data.password:
            db.execute(
                "UPDATE users SET password_hash=? WHERE id=?",
                (password_hash(data.password), uid),
            )
        if data.password or data.blocked:
            db.execute("DELETE FROM account_sessions WHERE uid=?", (uid,))
        return {"ok": True}
