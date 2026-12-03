import asyncio
import json
import os
import re
import secrets
import socket
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal, Optional

from fastapi import (
    FastAPI,
    Header,
    HTTPException,
    Request,
    Response,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import rounds, storage, competition, brackets
from .accounts import (
    account,
    signed_in,
    secure_cookie,
    require_admin,
    may_host,
    router as accounts_router,
)
from .users import router as users_router
from .catalog import Game
from .session import ACTIVE_PHASES, add_player, apply, require, standings
from .storage import connection, digest, initialize, room, edition, create_room
from .tournaments import router as tournaments_router


@asynccontextmanager
async def lifespan(app):
    initialize()
    yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

ENTRY_PATHS = {"/api/account", "/api/account/login"}

GUEST_ROUTE = re.compile(
    r"/api/rooms/([0-9]{6})(?:/(entry|join|resume|answers|moves|media/[0-9]+))?"
)


def room_guest(db, code, token):
    if not token:
        return None
    row = db.execute("SELECT state FROM rooms WHERE code=?", (code,)).fetchone()
    return authenticated_player(db, code, json.loads(row[0]), token) if row else None


def guest_request(db, request):
    route = GUEST_ROUTE.fullmatch(request.url.path)
    if not route or request.headers.get("x-host"):
        return False
    code, action = route.groups()
    if action == "entry":
        return request.method == "GET"
    if action in ("join", "resume"):
        return request.method == "POST"
    token = request.headers.get("x-player") or request.cookies.get("partylab_guest")
    return bool(room_guest(db, code, token))


@app.middleware("http")
async def require_session(request: Request, call_next):
    path = request.url.path
    protected = (
        path.startswith(("/api/", "/uploads/", "/quiz-media/"))
        and path not in ENTRY_PATHS
    )
    if protected:
        with connection() as db:
            if not account(db, request) and not guest_request(db, request):
                return JSONResponse(
                    {"detail": "Войдите в личный кабинет"},
                    status_code=401,
                    headers={"Cache-Control": "no-store"},
                )
    response = await call_next(request)
    if protected:
        response.headers["Cache-Control"] = "private, no-store"
    return response


app.include_router(tournaments_router)
app.include_router(users_router)
app.include_router(accounts_router)
listeners = {}
server_instance = secrets.token_hex(12)


@app.get("/healthz")
def health():
    with connection() as db:
        db.execute("SELECT id FROM games LIMIT 1").fetchone()
    return {"status": "ok"}


def broadcast(code):
    for event in listeners.get(code, ()):
        event.set()


@app.get("/api/games")
def catalog():
    with connection() as db:
        return [
            {k: v for k, v in edition(db, r[0]).items() if k != "cards"}
            for r in db.execute("SELECT id FROM games ORDER BY id")
        ]


@app.get("/api/games/{game}")
def detail(game: int, request: Request, response: Response, editing: bool = False):
    response.headers["Cache-Control"] = "no-store"
    with connection() as db:
        item = edition(db, game)
        if editing:
            require_admin(db, request)
        else:
            item["cards"] = [
                dict(
                    prompt=c["prompt"],
                    kind=c.get("kind", "manual"),
                    questions=c.get("questions", []) if c.get("kind") == "quiz" else [],
                )
                for c in item["cards"]
            ]
        return item


@app.get("/api/games/{game}/print-key")
def print_key(game: int, version: int, request: Request, response: Response):
    with connection() as db:
        may_host(db, request, game)
        item = edition(db, game, version)
        response.headers["Cache-Control"] = "no-store"
        return [card.get("answer", "") for card in item["cards"]]


@app.post("/api/games")
def publish(
    game: Game,
    request: Request,
    id: Optional[int] = None,
    version: Optional[int] = None,
):
    with connection(True) as db:
        require_admin(db, request)
        if id is None:
            raise HTTPException(405, "Можно редактировать существующую игру")
        require(edition(db, id)["version"] == version, "У игры появилась новая версия")
        version += 1
        db.execute("UPDATE games SET version=? WHERE id=?", (version, id))
        db.execute(
            "INSERT INTO editions VALUES(?,?,?)", (id, version, game.model_dump_json())
        )
        return dict(id=id)


class RoomSettings(BaseModel):
    score_step: int = Field(default=1, ge=1, le=10000)
    chips: int = Field(default=100, ge=1, le=10000)
    ante: int = Field(default=1, ge=1, le=10000)
    trial_order: Literal["manual", "higher", "lower"] = "manual"
    trial_points: int = Field(default=1, ge=1, le=10000)


class Setup(BaseModel):
    game: int
    rounds: int = Field(ge=1, le=100)
    teams: bool = False
    settings: RoomSettings = Field(default_factory=RoomSettings)


@app.post("/api/rooms")
def create(setup: Setup, request: Request):
    with connection(True) as db:
        may_host(db, request, setup.game)
        game = edition(db, setup.game)
        require(
            setup.rounds <= len(game["cards"]),
            "Недостаточно карточек для выбранного числа раундов",
        )
        token = secrets.token_urlsafe(32)
        require(
            setup.settings.ante <= setup.settings.chips, "Взнос превышает запас фишек"
        )
        code = create_room(
            db,
            game,
            setup.rounds,
            [],
            ["Янтарь", "Индиго"] if setup.teams else [],
            token,
            settings=setup.settings.model_dump(),
        )
        db.execute(
            "UPDATE rooms SET account_id=? WHERE code=?",
            (signed_in(db, request)["id"], code),
        )
        return dict(code=code, host=token)


def host(row, token, uid=None):
    if row["account_id"] and not row["delegated"]:
        if uid != row["account_id"]:
            return False
        if token == "account":
            return True
    return secrets.compare_digest(row["host"], digest(token))


def account_id(db, request):
    user = account(db, request)
    return user["id"] if user else None


def room_access(db, row, state, request, host_token, player_token):
    uid = account_id(db, request)
    is_host = host(row, host_token, uid)
    player = authenticated_player(db, row["code"], state, player_token)
    guest = player or room_guest(db, row["code"], request.cookies.get("partylab_guest"))
    if not (is_host or guest or (uid and row["account_id"] == uid)):
        raise HTTPException(403, "Требуется доступ к этой комнате")
    return is_host, player


@app.get("/api/rooms/{code}")
def snapshot(
    code: str,
    request: Request,
    response: Response,
    x_host: str = Header(""),
    x_player: str = Header(""),
):
    response.headers["Cache-Control"] = "no-store"
    with connection() as db:
        row, state = room(db, code)
        game = edition(db, row["game"], row["version"])
        card = (
            game["cards"][state["round"] - 1]
            if state["round"] and state["phase"] != "cancelled"
            else {}
        )
        is_host, player = room_access(db, row, state, request, x_host, x_player)
        records = state.get("round_records", {})
        table = standings(state)
        places = brackets.placements(
            {e["id"]: e["score"] for e in table}, state.get("tieOrder", [])
        )
        for e in table:
            e["rank"] = places[e["id"]]
        table.sort(key=lambda e: e["rank"])
        activity = rounds.view(state, card, is_host, player)
        media = activity.get("media")
        if player and media and media["url"].startswith(("/uploads/", "/quiz-media/")):
            tile = (activity.get("board") or {}).get("current")
            activity["media"] = {
                **media,
                "url": f"/api/rooms/{code}/media/{state['round']}"
                + (f"?tile={tile}" if tile is not None else ""),
            }
        return dict(
            **{
                k: v for k, v in state.items() if k not in ("activity", "round_records")
            },
            activity=activity,
            serverInstance=server_instance,
            trials=[
                dict(round=int(n), **m)
                for n, r in records.items()
                for m in r["measurements"]
            ],
            tieCandidates=brackets.unresolved(places, state.get("advance", 0)),
            standings=table,
            rules=game["rules"],
            isHost=is_host,
            prompt=card.get("prompt", ""),
            answer=card.get("answer", "") if is_host else "",
        )


def authenticated_player(db, code, state, token):
    if not token:
        return None
    prefix = digest("join:" + token)
    row = db.execute(
        "SELECT id FROM commands WHERE code=? AND id LIKE ?", (code, prefix + ":%")
    ).fetchone()
    if row:
        player_id = row[0].split(":")[1]
        return next((p for p in state["players"] if p["id"] == player_id), None)


class AnswerSheet(BaseModel):
    round: int
    answers: list[str] = Field(min_length=1, max_length=20)


@app.post("/api/rooms/{code}/answers")
async def answers(code: str, body: AnswerSheet, x_player: str = Header("")):
    with connection(True) as db:
        row, state = room(db, code)
        require(not state.get("superseded"), "Встреча передана на переигровку")
        player = authenticated_player(db, code, state, x_player)
        if not player:
            raise HTTPException(403, "Войдите как игрок")
        game = edition(db, row["game"], row["version"])
        require(state["phase"] in ("paused", "playing"), "Раунд не принимает ответы")
        if rounds.submit(state, game["cards"][state["round"] - 1], player, body):
            save(db, code, state)
    broadcast(code)
    return {"ok": True}


def save(db, code, state):
    state["revision"] += 1
    db.execute(
        "UPDATE rooms SET state=? WHERE code=?",
        (json.dumps(state, ensure_ascii=False), code),
    )


@app.get("/api/rooms/{code}/entry")
def entry(code: str, x_player: str = Header("")):
    with connection() as db:
        row, state = room(db, code)
        tournament = bool(state.get("tournament"))
        seats = (
            [
                dict(name=p["name"], team=p.get("team"))
                for p in state["players"]
                if not p.get("connected")
            ]
            if tournament
            else []
        )
        available = not state.get("superseded") and (
            state["phase"] == "lobby"
            or tournament
            and state["phase"] in ("paused", "playing")
        )
        if tournament:
            available = available and bool(seats)
        else:
            available = (
                available
                and len(state["players"])
                < edition(db, row["game"], row["version"])["maximum"]
            )
        player = authenticated_player(db, code, state, x_player)
        return dict(
            title=state["title"],
            closed=state["phase"] == "cancelled",
            teams=state["teams"],
            tournament=tournament,
            seats=seats,
            available=available,
            returning=bool(player) and state["phase"] != "cancelled",
        )


def guest_cookie(response, request, code, token):
    response.set_cookie(
        "partylab_guest",
        token,
        path="/api/rooms/" + code,
        httponly=True,
        samesite="strict",
        secure=secure_cookie(request),
    )


@app.post("/api/rooms/{code}/resume")
def resume_guest(
    code: str, response: Response, request: Request, x_player: str = Header("")
):
    with connection() as db:
        player = room_guest(db, code, x_player)
        if not player:
            raise HTTPException(403, "Введите имя для входа в комнату")
    guest_cookie(response, request, code, x_player)
    return dict(player=player["id"])


@app.get("/api/rooms/{code}/media/{round_number}")
def round_media(
    code: str,
    round_number: int,
    request: Request,
    tile: int | None = None,
    x_player: str = Header(""),
):
    with connection() as db:
        row, state = room(db, code)
        if (
            not round_number
            or state["round"] != round_number
            or state["phase"] == "cancelled"
        ):
            raise HTTPException(404)
        card = edition(db, row["game"], row["version"])["cards"][round_number - 1]
        is_host, player = room_access(
            db,
            row,
            state,
            request,
            request.headers.get("x-host", ""),
            x_player or request.cookies.get("partylab_guest", ""),
        )
        board = state.get("activity", {}).get("board")
        if board and board["current"] != tile:
            raise HTTPException(404)
        url = (rounds.visible_media(state, card, is_host, player) or {}).get("url", "")
    if url.startswith("/uploads/"):
        return attachment(url.removeprefix("/uploads/"))
    if re.fullmatch(r"/quiz-media/[a-zA-Z0-9_-]+\.[a-zA-Z0-9]+", url):
        file = DIST / url.lstrip("/")
        if file.is_file():
            return FileResponse(file)
    raise HTTPException(404, "Вложение отсутствует")


class Join(BaseModel):
    name: str = Field(max_length=48)
    team: Optional[str] = None
    key: str = Field(min_length=24, max_length=128)


@app.post("/api/rooms/{code}/join")
async def join(code: str, body: Join, request: Request, response: Response):
    guest_cookie(response, request, code, body.key)
    with connection(True) as db:
        row, state = room(db, code)
        require(state["phase"] != "cancelled", "Комната закрыта ведущим")
        require(not state.get("superseded"), "Встреча передана на переигровку")
        key = digest("join:" + body.key)
        previous = db.execute(
            "SELECT id FROM commands WHERE code=? AND id LIKE ?", (code, key + ":%")
        ).fetchone()
        if previous:
            return dict(player=previous[0].split(":")[1])
        if state.get("tournament"):
            player = next((p for p in state["players"] if p["name"] == body.name), None)
            require(
                state["phase"] in ("lobby", "playing", "paused")
                and player
                and not player.get("connected"),
                "Выберите свободное место в составе турнира",
            )
        else:
            player = add_player(
                state,
                body.name,
                edition(db, row["game"], row["version"])["maximum"],
                body.team,
            )
        player["connected"] = True
        db.execute("INSERT INTO commands VALUES(?,?)", (code, key + ":" + player["id"]))
        save(db, code, state)
    broadcast(code)
    return dict(player=player["id"])


def authorize(row, token, uid):
    if not host(row, token, uid):
        raise HTTPException(403, "Требуется доступ ведущего")


@app.post("/api/rooms/{code}/invite")
def invite(code: str, request: Request, x_host: str = Header("")):
    with connection(True) as db:
        row, state = room(db, code)
        require(not state.get("superseded"), "Встреча передана на переигровку")
        authorize(row, x_host, account_id(db, request))
        require(state["phase"] in ACTIVE_PHASES, "Комната закрыта")
        ticket = secrets.token_urlsafe(24)
        db.execute(
            "UPDATE rooms SET invite=?,expires=? WHERE code=?",
            (digest(ticket), int(time.time()) + 300, code),
        )
        return dict(ticket=ticket)


class Ticket(BaseModel):
    ticket: str


@app.post("/api/rooms/{code}/claim")
async def claim(code: str, body: Ticket):
    with connection(True) as db:
        row, state = room(db, code)
        require(not state.get("superseded"), "Встреча передана на переигровку")
        require(
            state["phase"] in ACTIVE_PHASES
            and row["invite"]
            and row["expires"] >= time.time()
            and secrets.compare_digest(row["invite"], digest(body.ticket)),
            "Приглашение истекло или использовано",
        )
        token = secrets.token_urlsafe(32)
        db.execute(
            "UPDATE rooms SET host=?,delegated=1,invite=NULL,expires=NULL WHERE code=?",
            (digest(token), code),
        )
        save(db, code, state)
    broadcast(code)
    return dict(host=token)


class Command(BaseModel):
    action: str
    tile: Optional[int] = Field(default=None, ge=0, lt=60)
    value: Optional[float] = Field(default=None, ge=0, le=1e9, allow_inf_nan=False)
    id: str = Field(pattern=r"^[a-f0-9]{32}$")
    revision: int
    entry: str = ""
    delta: int = Field(default=0, ge=-10000, le=10000)
    name: str = Field(default="", max_length=48)
    team: Optional[str] = None
    reason: str = Field(default="", max_length=180)


@app.post("/api/rooms/{code}/commands")
async def command(code: str, cmd: Command, request: Request, x_host: str = Header("")):
    with connection(True) as db:
        row, state = room(db, code)
        require(not state.get("superseded"), "Встреча передана на переигровку")
        authorize(row, x_host, account_id(db, request))
        if db.execute(
            "SELECT 1 FROM commands WHERE code=? AND id=?", (code, cmd.id)
        ).fetchone():
            return {"ok": True}
        advance = state.get("advance", 0)
        if advance and cmd.action in ("finish", "tiebreak"):
            candidates = brackets.unresolved(
                brackets.placements(
                    {e["id"]: e["score"] for e in standings(state)},
                    state.get("tieOrder", []),
                ),
                advance,
            )
            if cmd.action == "finish":
                require(
                    not candidates,
                    "На проходном месте ничья. Проведите тай-брейк и отметьте победителя",
                )
            else:
                require(
                    state["phase"] in ("paused", "playing")
                    and cmd.revision == state["revision"]
                    and cmd.entry in candidates,
                    "Обновите результат тай-брейка",
                )
                state.setdefault("tieOrder", []).append(cmd.entry)
        if cmd.action != "tiebreak" or not advance:
            before = len(state["events"])
            apply(state, cmd, edition(db, row["game"], row["version"]))
            if len(state["events"]) != before or cmd.action == "next":
                state.pop("tieOrder", None)
        if cmd.action == "cancel_room":
            db.execute(
                "UPDATE rooms SET invite=NULL,expires=NULL WHERE code=?", (code,)
            )
            db.execute("UPDATE fixtures SET code=NULL WHERE code=?", (code,))
        db.execute("INSERT INTO commands VALUES(?,?)", (code, cmd.id))
        save(db, code, state)
    broadcast(code)
    return {"ok": True}


class Move(BaseModel):
    action: str
    id: str = Field(pattern=r"^[a-f0-9]{32}$")
    revision: int
    round: int
    tile: Optional[int] = Field(default=None, ge=0, lt=60)
    number: Optional[int] = Field(default=None, strict=True, ge=-(10**12), le=10**12)
    amount: Optional[int] = Field(default=None, strict=True, ge=1, le=640000)
    answer: str = Field(default="", max_length=500)


@app.post("/api/rooms/{code}/moves")
async def move(code: str, cmd: Move, x_player: str = Header("")):
    with connection(True) as db:
        row, state = room(db, code)
        require(not state.get("superseded"), "Встреча передана на переигровку")
        player = authenticated_player(db, code, state, x_player)
        if not player:
            raise HTTPException(403, "Нужен вход игрока")
        key = "move:" + player["id"] + ":" + cmd.id
        if db.execute(
            "SELECT 1 FROM commands WHERE code=? AND id=?", (code, key)
        ).fetchone():
            return {"ok": True}
        require(
            state["phase"] == "playing" and state["round"] == cmd.round,
            "Раунд уже закрыт или приостановлен",
        )
        require(
            cmd.action == "number" or cmd.revision == state["revision"],
            "Состояние изменилось. Проверьте текущий ход",
        )
        require(
            cmd.action in ("buzz", "board_answer") or rounds.can_submit(state, player),
            "Ход делает капитан команды",
        )
        card = edition(db, row["game"], row["version"])["cards"][cmd.round - 1]
        entry = rounds.entry_for(state, player)
        if card.get("kind") == "board":
            competition.board_action(state, card, cmd, entry, False, player)
            if cmd.action == "buzz":
                state["activity"]["board"]["speaker"] = player["name"]
                state["activity"]["board"]["speakerId"] = player["id"]
            if cmd.action == "pick":
                state["activity"].pop("playback", None)
        elif card.get("kind") == "stock":
            competition.stock_action(state, card, cmd, entry, False)
            state.pop("tieOrder", None)
        else:
            raise HTTPException(409, "Этот раунд не принимает ходы")
        db.execute("INSERT INTO commands VALUES(?,?)", (code, key))
        save(db, code, state)
    broadcast(code)
    return {"ok": True}


@app.websocket("/api/live/{code}")
@app.websocket("/api/rooms/{code}/live")
async def live(ws: WebSocket, code: str):
    def authorized(db):
        return account(db, ws) or (
            ws.url.path == f"/api/rooms/{code}/live"
            and room_guest(db, code, ws.cookies.get("partylab_guest"))
        )

    with connection() as db:
        if (
            not authorized(db)
            or not db.execute("SELECT 1 FROM rooms WHERE code=?", (code,)).fetchone()
        ):
            await ws.close(code=1008)
            return
    await ws.accept()
    event = asyncio.Event()
    listeners.setdefault(code, set()).add(event)
    try:
        while True:
            with connection() as db:
                if not authorized(db):
                    await ws.close(code=1008)
                    return
            await ws.send_text("sync")
            try:
                await asyncio.wait_for(event.wait(), timeout=12)
            except asyncio.TimeoutError:
                pass
            event.clear()
    except (WebSocketDisconnect, RuntimeError, OSError):
        pass
    finally:
        listeners[code].discard(event)
        if not listeners[code]:
            listeners.pop(code)


@app.post("/api/library/rooms")
def my_rooms(credentials: dict[str, str], request: Request):
    with connection() as db:
        records = []
        uid = signed_in(db, request)["id"]
        own = {
            r[0]: "account"
            for r in db.execute("SELECT code FROM rooms WHERE account_id=?", (uid,))
        }
        for code, token in (credentials | own).items():
            r = db.execute(
                "SELECT rowid,host,state,account_id,delegated FROM rooms WHERE code=?",
                (code,),
            ).fetchone()
            if r and (
                r["account_id"] == uid
                or (r["account_id"] is None and host(r, token, uid))
            ):
                state = json.loads(r["state"])
                records.append(
                    dict(
                        order=r["rowid"],
                        code=code,
                        isHost=host(r, credentials.get(code, ""), uid)
                        or host(r, token, uid),
                        title=state["title"],
                        phase=state["phase"],
                        finished=state.get("finished"),
                        closedAt=state.get("closedAt"),
                        superseded=state.get("superseded", False),
                        tournament=state.get("tournament"),
                    )
                )
        return sorted(records, key=lambda r: r["order"], reverse=True)


@app.get("/api/history")
def history(request: Request):
    with connection() as db:
        return [
            dict(
                code=r["code"],
                title=s["title"],
                finished=s["finished"],
                standings=standings(s),
            )
            for r in db.execute(
                """SELECT code,state FROM rooms WHERE account_id=?
                AND json_extract(state,'$.phase')='finished'
                ORDER BY json_extract(state,'$.finished') DESC""",
                (signed_in(db, request)["id"],),
            )
            for s in [json.loads(r["state"])]
        ]


@app.get("/api/network")
def network(request: Request):
    if os.getenv("PARTYLAB_PUBLIC_URL"):
        return dict(origin=os.environ["PARTYLAB_PUBLIC_URL"].rstrip("/"))
    hostname = request.url.hostname
    if hostname in ("localhost", "127.0.0.1", "::1"):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.connect(("192.0.2.1", 9))
                hostname = sock.getsockname()[0]
        except OSError:
            pass
    return dict(
        origin=f"{request.url.scheme}://{hostname}"
        + (f":{request.url.port}" if request.url.port else "")
    )


DIST = Path(__file__).resolve().parents[1] / "frontend/dist"
app.mount("/art", StaticFiles(directory=DIST / "art", check_dir=False), name="art")
app.mount(
    "/quiz-media",
    StaticFiles(directory=DIST / "quiz-media", check_dir=False),
    name="quiz_media",
)


MEDIA_TYPES = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/webp": "webp",
    "audio/mpeg": "mp3",
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/ogg": "ogg",
    "video/mp4": "mp4",
    "video/webm": "webm",
}


@app.post("/api/media")
async def upload(request: Request):
    with connection() as db:
        require_admin(db, request)
    mime = request.headers.get("content-type", "").split(";")[0]
    if mime not in MEDIA_TYPES:
        raise HTTPException(
            415,
            "Выберите изображение PNG, JPEG, WebP, аудио MP3, WAV, Ogg или видео MP4, WebM",
        )
    folder = storage.DATA / "uploads"
    folder.mkdir(exist_ok=True)
    name = secrets.token_hex(16) + "." + MEDIA_TYPES[mime]
    path = folder / ("." + name + ".part")
    size = 0
    try:
        with path.open("xb") as target:
            async for chunk in request.stream():
                size += len(chunk)
                if size > 32 * 1024 * 1024:
                    raise HTTPException(413, "Файл больше 32 МБ")
                target.write(chunk)
            if not size:
                raise HTTPException(400, "Пустой файл")
        path.rename(folder / name)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return dict(kind=mime.split("/")[0], url="/uploads/" + name)


@app.get("/uploads/{name}")
def attachment(name: str):
    import re

    if (
        not re.fullmatch(r"[a-f0-9]{32}\.(png|jpg|webp|mp3|wav|ogg|mp4|webm)", name)
        or not (storage.DATA / "uploads" / name).is_file()
    ):
        raise HTTPException(404, "Файл не найден")
    return FileResponse(
        storage.DATA / "uploads" / name, headers={"X-Content-Type-Options": "nosniff"}
    )


app.mount(
    "/assets", StaticFiles(directory=DIST / "assets", check_dir=False), name="assets"
)


@app.get("/{path:path}")
def spa(path: str):
    if path.startswith("api/"):
        raise HTTPException(404)
    return FileResponse(
        DIST / (path if path in ("style.css", "competition.css") else "index.html")
    )
