"""Profile login, sessions and per-game access for organizers."""

import hashlib
import hmac
import io
import os
import re
import secrets
import sqlite3
import time
from fastapi import APIRouter, HTTPException, Request, Response
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, Field
from .storage import connection, digest

router = APIRouter(prefix="/api/account")
COOKIE = "partylab_session"
LIFETIME = 30 * 24 * 3600


def account(db, request):
    token = request.cookies.get(COOKIE)
    if not token:
        return None
    return db.execute(
        "SELECT u.* FROM users u JOIN account_sessions s ON s.uid=u.id WHERE s.token=? AND s.expires>? AND u.blocked=0",
        (digest(token), int(time.time())),
    ).fetchone()


def signed_in(db, request):
    user = account(db, request)
    if not user:
        raise HTTPException(401, "Войдите в личный кабинет")
    return user


def game_access(db, uid):
    return [
        r[0]
        for r in db.execute(
            "SELECT game FROM user_games WHERE uid=? ORDER BY game", (uid,)
        )
    ]


def may_host(db, request, game):
    user = signed_in(db, request)
    if (
        not user["is_admin"]
        and not db.execute(
            "SELECT 1 FROM user_games WHERE uid=? AND game=?", (user["id"], game)
        ).fetchone()
    ):
        raise HTTPException(403, "Администратор ещё не открыл вам доступ к этой игре")


def profile(db, user):
    return dict(
        id=user["id"],
        name=user["name"],
        email=user["email"] or "",
        is_admin=bool(user["is_admin"]),
        games=game_access(db, user["id"]),
        avatar=bool(
            db.execute("SELECT 1 FROM avatars WHERE uid=?", (user["id"],)).fetchone()
        ),
        revision=user["revision"],
    )


def email_value(value):
    email = value.strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise HTTPException(422, "Введите корректную почту")
    return email


def name_value(value):
    name = value.strip()
    if not name:
        raise HTTPException(422, "Введите ФИО")
    return name


def password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    hashed = hashlib.scrypt(
        password.encode(),
        salt=bytes.fromhex(salt),
        n=32768,
        r=8,
        p=1,
        maxmem=64 * 1024 * 1024,
    ).hex()
    return salt + "$" + hashed


def verify(user, password):
    saved = user["password_hash"]
    if saved:
        return hmac.compare_digest(saved, password_hash(password, saved.split("$")[0]))
    return False


def secure_cookie(request):
    public_url = os.getenv("PARTYLAB_PUBLIC_URL", "")
    return request.url.scheme == "https" or public_url.startswith("https://")


def issue(db, uid, request, response):
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    db.execute(
        "DELETE FROM account_sessions WHERE expires<=? OR token=?",
        (now, digest(request.cookies.get(COOKIE, ""))),
    )
    db.execute(
        "INSERT INTO account_sessions VALUES(?,?,?)",
        (digest(token), uid, now + LIFETIME),
    )
    response.set_cookie(
        COOKIE,
        token,
        max_age=LIFETIME,
        httponly=True,
        secure=secure_cookie(request),
        samesite="strict",
    )
    response.headers["Cache-Control"] = "no-store"


class Login(BaseModel):
    login: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=256)


class Registration(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=256)


class Changes(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    email: str = Field(min_length=3, max_length=254)
    revision: int = Field(ge=0)
    current_password: str = Field(default="", max_length=256)


class Password(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    password: str = Field(min_length=8, max_length=256)


@router.get("")
def me(request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    with connection() as db:
        user = account(db, request)
        return profile(db, user) if user else None


def require_admin(db, request):
    user = signed_in(db, request)
    if not user["is_admin"]:
        raise HTTPException(403, "Нужны права администратора")
    return user


def create_account(db, data, is_admin=False):
    name, email = name_value(data.name), email_value(data.email)
    uid = secrets.token_hex(12)
    try:
        db.execute(
            "INSERT INTO users(id,name,email,password_hash,is_admin) VALUES(?,?,?,?,?)",
            (uid, name, email, password_hash(data.password), is_admin),
        )
    except sqlite3.IntegrityError:
        raise HTTPException(409, "Эта почта уже используется")
    return uid


def account_by_id(db, uid):
    return db.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()


@router.post("/login")
def login(data: Login, request: Request, response: Response):
    with connection(True) as db:
        user = db.execute(
            "SELECT * FROM users WHERE email=?", (data.login.strip().lower(),)
        ).fetchone()
        if not user or user["blocked"] or not verify(user, data.password):
            raise HTTPException(401, "Проверьте почту и пароль")
        issue(db, user["id"], request, response)
        return profile(db, user)


@router.post("/logout")
def logout(request: Request, response: Response):
    with connection(True) as db:
        db.execute(
            "DELETE FROM account_sessions WHERE token=?",
            (digest(request.cookies.get(COOKIE, "")),),
        )
    response.delete_cookie(COOKIE)
    return {"ok": True}


@router.post("/profile")
def change(data: Changes, request: Request, response: Response):
    name, email = name_value(data.name), email_value(data.email)
    with connection(True) as db:
        user = signed_in(db, request)
        if user["revision"] != data.revision:
            raise HTTPException(409, "Профиль изменился. Обновите страницу")
        if email != user["email"] and not verify(user, data.current_password):
            raise HTTPException(403, "Для смены почты введите текущий пароль")
        try:
            db.execute(
                "UPDATE users SET name=?,email=?,revision=revision+1 WHERE id=?",
                (name, email, user["id"]),
            )
        except sqlite3.IntegrityError:
            raise HTTPException(409, "Эта почта уже используется")
        response.headers["Cache-Control"] = "no-store"
        return profile(db, account_by_id(db, user["id"]))


@router.post("/password")
def change_password(data: Password, request: Request, response: Response):
    with connection(True) as db:
        user = signed_in(db, request)
        if not verify(user, data.current_password):
            raise HTTPException(403, "Текущий пароль указан неверно")
        db.execute(
            "UPDATE users SET password_hash=?,revision=revision+1 WHERE id=?",
            (password_hash(data.password), user["id"]),
        )
        db.execute("DELETE FROM account_sessions WHERE uid=?", (user["id"],))
        issue(db, user["id"], request, response)
        return profile(db, account_by_id(db, user["id"]))


@router.get("/avatar")
def avatar(request: Request):
    with connection() as db:
        user = signed_in(db, request)
        row = db.execute(
            "SELECT content FROM avatars WHERE uid=?", (user["id"],)
        ).fetchone()
        if not row:
            raise HTTPException(404, "Аватар отсутствует")
        return Response(
            row[0], media_type="image/webp", headers={"Cache-Control": "no-store"}
        )


@router.post("/avatar")
async def upload_avatar(request: Request):
    with connection() as db:
        signed_in(db, request)
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 4 * 1024 * 1024:
            raise HTTPException(413, "Выберите изображение до 4 МБ")
        body.extend(chunk)
    try:
        with Image.open(io.BytesIO(body), formats=["JPEG", "PNG", "WEBP"]) as img:
            if img.width * img.height > 16_000_000:
                raise HTTPException(413, "Слишком большое разрешение изображения")
            thumb = ImageOps.fit(
                ImageOps.exif_transpose(img).convert("RGB"),
                (256, 256),
                method=Image.Resampling.LANCZOS,
            )
            out = io.BytesIO()
            thumb.save(out, "WEBP", quality=86)
    except (OSError, ValueError, Image.DecompressionBombError, UnidentifiedImageError):
        raise HTTPException(422, "Выберите изображение JPEG, PNG или WebP")
    with connection(True) as db:
        user = signed_in(db, request)
        db.execute(
            "INSERT OR REPLACE INTO avatars VALUES(?,?)", (user["id"], out.getvalue())
        )
        db.execute("UPDATE users SET revision=revision+1 WHERE id=?", (user["id"],))
        return profile(db, account_by_id(db, user["id"]))
