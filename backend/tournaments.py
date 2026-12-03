"""A league table derived from finished, version-pinned game sessions."""

import hashlib
import hmac
import json
import secrets
from collections import Counter
from datetime import datetime, timezone
from fractions import Fraction
from typing import Annotated, Literal

from fastapi import APIRouter, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field, StringConstraints

from .accounts import signed_in, may_host
from . import brackets
from .session import require, standings
from .storage import connection, create_room, digest, edition

router = APIRouter(prefix="/api/tournaments")
Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=48)
]
Points = Annotated[int, Field(strict=True, ge=0, le=10000)]


class RosterEntry(BaseModel):
    name: Name
    members: list[Name] = Field(default_factory=list, max_length=64)


class Fixture(BaseModel):
    game: int
    rounds: int | None = Field(default=None, ge=1, le=100)
    scale: list[Points] | None = Field(
        default_factory=lambda: [5, 3, 1], min_length=1, max_length=64
    )


class Tournament(BaseModel):
    title: Name
    mode: Literal["individual", "team"] = "individual"
    entries: list[RosterEntry] = Field(min_length=2, max_length=64)
    fixtures: list[Fixture] = Field(min_length=1, max_length=40)
    format: Literal["league", "knockout", "groups"] = "league"
    groups: int = Field(default=2, ge=2, le=32)
    group_mode: Literal["shared", "round_robin"] = "shared"
    qualifiers: int = Field(default=1, ge=1, le=32)
    seeding: Literal["ordered", "random"] = "ordered"
    rank_stages: list[Literal["group", "knockout"]] = Field(
        default_factory=lambda: ["group", "knockout"]
    )


def get(db, tid):
    t = db.execute("SELECT * FROM tournaments WHERE id=?", (tid,)).fetchone()
    if not t:
        raise HTTPException(404, "Турнир не найден")
    return t


def authorize(t, token, db, request):
    if t["account_id"]:
        user = signed_in(db, request)
        if user["id"] != t["account_id"]:
            raise HTTPException(403, "Нужен доступ организатора турнира")
        if not token:
            return
    if not hmac.compare_digest(t["owner"], digest(token)):
        raise HTTPException(403, "Нужен доступ организатора турнира")


@router.post("")
def create(data: Tournament, request: Request):
    names = [e.name.casefold() for e in data.entries]
    require(len(set(names)) == len(names), "Названия заявок должны различаться")
    roster = []
    for e in data.entries:
        require(
            bool(e.members) == (data.mode == "team"),
            "Для каждой команды укажите состав",
        )
        eid = secrets.token_hex(8)
        members = (
            [dict(id=secrets.token_hex(8), name=n, team=e.name) for n in e.members]
            if e.members
            else [dict(id=eid, name=e.name, team=None)]
        )
        roster.append(dict(id=eid, name=e.name, members=members))
    people = [p["name"].casefold() for e in roster for p in e["members"]]
    require(
        len(set(people)) == len(people) <= 64,
        "Имена игроков должны быть уникальными, максимум 64 игрока",
    )
    tid = secrets.token_hex(6)
    token = secrets.token_urlsafe(32)
    with connection(True) as db:
        for game_id in {f.game for f in data.fixtures}:
            may_host(db, request, game_id)
        db.execute(
            "INSERT INTO tournaments(id,title,mode,roster,owner,created,account_id) VALUES(?,?,?,?,?,?,?)",
            (
                tid,
                data.title,
                data.mode,
                json.dumps(roster),
                digest(token),
                datetime.now(timezone.utc).isoformat(),
                signed_in(db, request)["id"],
            ),
        )
        layout = None
        if data.format == "league":
            require(len(data.fixtures) >= 2, "Добавьте минимум две встречи")
            plans = data.fixtures
        else:
            require(
                len(data.fixtures) == (2 if data.format == "groups" else 1),
                "Выберите по одной игре на этап",
            )
            layout = brackets.draw(roster, data)
            db.execute(
                "INSERT INTO tournament_draws VALUES(?,?)", (tid, json.dumps(layout))
            )
            plans = [
                data.fixtures[0] if m["stage"] == "group" else data.fixtures[-1]
                for m in layout["matches"]
            ]
        sizes = sorted(len(e["members"]) for e in roster)
        sizes_by_id = {e["id"]: len(e["members"]) for e in roster}
        for i, plan in enumerate(plans, 1):
            game = edition(db, plan.game)
            low = high = len(people)
            if layout:
                sources = layout["matches"][i - 1]["sources"]
                if all("entry" in src for src in sources):
                    low = high = sum(sizes_by_id[src["entry"]] for src in sources)
                else:
                    low, high = sum(sizes[:2]), sum(sizes[-2:])
            require(
                game["minimum"] <= low and high <= game["maximum"],
                f"Состав встречи не подходит для игры «{game['title']}»",
            )
            rounds = plan.rounds or len(game["cards"])
            require(rounds <= len(game["cards"]), "Слишком много раундов")
            require(
                plan.scale is None or plan.scale == sorted(plan.scale, reverse=True),
                "Баллы за места должны идти по убыванию",
            )
            db.execute(
                "INSERT INTO fixtures VALUES(?,?,?,?,?,?,NULL)",
                (tid, i, plan.game, game["version"], rounds, json.dumps(plan.scale)),
            )
    return dict(id=tid, organizer=token)


def fixture_rows(db, tid):
    return db.execute(
        """SELECT f.*,json_extract(e.body,'$.title') AS title,r.state FROM fixtures f
        JOIN editions e ON e.game=f.game AND e.version=f.version LEFT JOIN rooms r ON r.code=f.code
        WHERE tournament=? ORDER BY seq""",
        (tid,),
    ).fetchall()


def detail(db, t):
    roster = json.loads(t["roster"])
    totals = {e["id"]: Fraction(0) for e in roster}
    match_key = {e["name"] if t["mode"] == "team" else e["id"]: e["id"] for e in roster}
    layout = brackets.load_draw(db, t["id"])
    names = {e["id"]: e["name"] for e in roster}
    fixtures = []
    completed = 0
    groups = []
    for f in fixture_rows(db, t["id"]):
        state = json.loads(f["state"]) if f["state"] else {}
        scale = json.loads(f["scale"])
        changes = [
            dict(x)
            for x in db.execute(
                "SELECT entry,score,reason FROM adjustments WHERE tournament=? AND seq=? ORDER BY rowid",
                (t["id"], f["seq"]),
            )
        ]
        meta = layout["matches"][f["seq"] - 1] if layout else {}
        stage = meta.get("stage", "league")
        if stage == "knockout" and not groups:
            groups = brackets.group_tables(layout, fixtures)
        ranked = not layout or stage in layout["rankStages"]
        slots = [
            brackets.resolve(src, fixtures, names, groups)
            for src in meta.get("sources", [])
        ]
        winner = None
        results = []
        if state.get("phase") == "finished":
            completed += 1
            base = {match_key[e["id"]]: e["score"] for e in standings(state)}
            scores = {**base, **{a["entry"]: a["score"] for a in changes}}
            places = brackets.placements(
                scores, [match_key[e] for e in state.get("tieOrder", [])]
            )
            if stage == "knockout" and not brackets.unresolved(places, 1):
                winner = next(e for e, r in places.items() if r == 1)
            counts = Counter(scores.values())
            rank = 1
            for score in sorted(counts, reverse=True):
                count = counts[score]
                award = (
                    Fraction(score)
                    if scale is None
                    else Fraction(sum(scale[rank - 1 : rank - 1 + count]), count)
                )
                for eid in scores:
                    if scores[eid] == score:
                        if ranked:
                            totals[eid] += award
                        results.append(
                            dict(
                                entry=eid,
                                rank=rank,
                                original=base[eid],
                                score=score,
                                award=float(award) if ranked else 0,
                                place=places[eid],
                            )
                        )
                rank += count
        fixtures.append(
            dict(
                seq=f["seq"],
                stage=stage,
                label=meta.get("label", ""),
                level=meta.get("level", 0),
                slots=slots,
                winner=winner,
                ranked=ranked,
                ready=all(slot["id"] for slot in slots)
                and (
                    stage != "knockout"
                    or all(
                        m["phase"] == "finished"
                        for m in fixtures
                        if m["stage"] == "group"
                    )
                ),
                archived=[
                    dict(code=r["code"], changes=json.loads(r["changes"]))
                    for r in db.execute(
                        "SELECT code,changes FROM replayed_fixtures WHERE tournament=? AND seq=? ORDER BY rowid",
                        (t["id"], f["seq"]),
                    )
                ],
                title=f["title"],
                rounds=f["rounds"],
                scale=scale,
                code=f["code"],
                phase=state.get("phase", "planned"),
                results=results,
                changes=changes,
            )
        )
    table = [
        dict(
            id=e["id"],
            name=e["name"],
            points=float(totals[e["id"]]),
            rank=1 + sum(v > totals[e["id"]] for v in totals.values()),
        )
        for e in sorted(roster, key=lambda e: -totals[e["id"]])
    ]
    return dict(
        format=layout["format"] if layout else "league",
        rankStages=layout["rankStages"] if layout else ["league"],
        qualifiers=layout["qualifiers"] if layout else 0,
        groups=groups,
        champion=fixtures[-1]["winner"] if layout else None,
        byes=[
            dict(
                label=(slot := brackets.resolve(src, fixtures, names, groups))["label"],
                entry=slot["id"],
            )
            for src in layout["byes"]
        ]
        if layout
        else [],
        id=t["id"],
        title=t["title"],
        mode=t["mode"],
        entries=roster,
        fixtures=fixtures,
        table=table,
        completed=completed,
        finished=completed == len(fixtures),
    )


def listing(db, uid, credentials):
    return [
        {k: row[k] for k in row.keys() if k not in ("account_id", "owner")}
        for row in db.execute(
            """SELECT t.id,t.title,t.mode,t.account_id,t.owner,count(*) AS games,
          count(CASE WHEN json_extract(r.state,'$.phase')='finished' THEN 1 END) AS completed
          FROM tournaments t JOIN fixtures f ON f.tournament=t.id LEFT JOIN rooms r ON r.code=f.code
          WHERE t.account_id=? OR t.account_id IS NULL
          GROUP BY t.id ORDER BY t.created DESC""",
            (uid,),
        )
        if row["account_id"] == uid
        or hmac.compare_digest(row["owner"], digest(credentials.get(row["id"], "")))
    ]


@router.get("")
def all_owned(request: Request):
    return mine({}, request)


@router.post("/mine")
def mine(credentials: dict[str, str] | list[str], request: Request):
    with connection() as db:
        user = signed_in(db, request)
        return listing(
            db, user["id"], credentials if isinstance(credentials, dict) else {}
        )


@router.get("/{tid}")
def read(tid: str, request: Request, response: Response, x_organizer: str = Header("")):
    response.headers["Cache-Control"] = "no-store"
    with connection() as db:
        db.execute("BEGIN")
        t = get(db, tid)
        authorize(t, x_organizer, db, request)
        return dict(
            detail(db, t),
            isOrganizer=True,
        )


@router.post("/{tid}/games/{seq}/open")
def launch(tid: str, seq: int, request: Request, x_organizer: str = Header("")):
    with connection(True) as db:
        t = get(db, tid)
        authorize(t, x_organizer, db, request)
        f = db.execute(
            "SELECT * FROM fixtures WHERE tournament=? AND seq=?", (tid, seq)
        ).fetchone()
        if not f:
            raise HTTPException(404, "Встреча не найдена")
        token = hmac.new(
            (t["owner"] if t["account_id"] else x_organizer).encode(),
            f"{tid}:{seq}".encode(),
            hashlib.sha256,
        ).hexdigest()
        code = f["code"]
        if not code:
            if t["account_id"]:
                may_host(db, request, f["game"])
            roster = json.loads(t["roster"])
            layout = brackets.load_draw(db, tid)
            advance = 0
            if layout:
                match = detail(db, t)["fixtures"][seq - 1]
                require(
                    match["ready"],
                    "Сначала определите участников в предыдущих встречах",
                )
                selected = {slot["id"] for slot in match["slots"]}
                roster = [e for e in roster if e["id"] in selected]
                advance = layout["matches"][seq - 1]["advance"]
            teams = [e["name"] for e in roster] if t["mode"] == "team" else []
            code = create_room(
                db,
                edition(db, f["game"], f["version"]),
                f["rounds"],
                [p for e in roster for p in e["members"]],
                teams,
                token,
                tournament=tid,
                fixture=seq,
                advance=advance,
            )
            db.execute(
                "UPDATE rooms SET account_id=? WHERE code=?", (t["account_id"], code)
            )
            db.execute(
                "UPDATE fixtures SET code=? WHERE tournament=? AND seq=?",
                (code, tid, seq),
            )
        has_host = db.execute(
            "SELECT host FROM rooms WHERE code=?", (code,)
        ).fetchone()[0] == digest(token)
        return dict(code=code, host=token if has_host else None)


class GroupTiebreak(BaseModel):
    entry: str
    signature: str
    revision: int


@router.post("/{tid}/groups/{number}/tiebreak")
def group_tiebreak(
    tid: str,
    number: int,
    body: GroupTiebreak,
    request: Request,
    x_organizer: str = Header(""),
):
    with connection(True) as db:
        t = get(db, tid)
        authorize(t, x_organizer, db, request)
        layout = brackets.load_draw(db, tid)
        groups = detail(db, t)["groups"]
        require(1 <= number <= len(groups), "Группа не найдена")
        table = groups[number - 1]
        require(
            body.signature == table["signature"]
            and body.revision == len(table["order"])
            and body.entry in table["pending"],
            "Состав тай-брейка изменился",
        )
        group = layout["roundRobin"][number - 1]
        group.update(signature=table["signature"], order=[*table["order"], body.entry])
        db.execute(
            "UPDATE tournament_draws SET layout=? WHERE tournament=?",
            (json.dumps(layout), tid),
        )
        return {"ok": True}


class Adjustment(BaseModel):
    id: str = Field(pattern=r"^[a-f0-9]{32}$")
    entry: str
    score: int = Field(strict=True, ge=-(10**9), le=10**9)
    reason: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=180)
    ]
    revision: int = Field(ge=0)
    replay: bool = False
    code: str | None = None


@router.post("/{tid}/games/{seq}/correct")
def correct(
    tid: str,
    seq: int,
    body: Adjustment,
    request: Request,
    x_organizer: str = Header(""),
):
    with connection(True) as db:
        t = get(db, tid)
        authorize(t, x_organizer, db, request)
        if db.execute(
            "SELECT 1 FROM adjustments WHERE tournament=? AND id=?", (tid, body.id)
        ).fetchone():
            return {"ok": True}
        fixture = next((f for f in fixture_rows(db, tid) if f["seq"] == seq), None)
        require(
            fixture
            and fixture["state"]
            and json.loads(fixture["state"])["phase"] == "finished",
            "Сначала завершите встречу",
        )
        require(
            body.entry
            in {e["entry"] for e in detail(db, t)["fixtures"][seq - 1]["results"]},
            "Участник отсутствует",
        )
        count = db.execute(
            "SELECT count(*) FROM adjustments WHERE tournament=? AND seq=?", (tid, seq)
        ).fetchone()[0]
        require(count == body.revision, "Протокол обновлён. Проверьте исправление")
        db.execute(
            "INSERT INTO adjustments VALUES(?,?,?,?,?,?)",
            (tid, seq, body.id, body.entry, body.score, body.reason),
        )
        layout = brackets.load_draw(db, tid)
        if layout:
            require(body.code == fixture["code"], "Протокол встречи сменился")
            projected = detail(db, t)["fixtures"]
            adjusted = projected[seq - 1]
            require(
                not brackets.unresolved(
                    {r["entry"]: r["place"] for r in adjusted["results"]},
                    layout["matches"][seq - 1]["advance"],
                ),
                "Исправление оставляет ничью на проходном месте. Укажите счёт с учётом тай-брейка",
            )
            for downstream in projected[seq:]:
                if not downstream["code"]:
                    continue
                actual = {r["entry"] for r in downstream["results"]}
                old_state = json.loads(
                    db.execute(
                        "SELECT state FROM rooms WHERE code=?", (downstream["code"],)
                    ).fetchone()[0]
                )
                if not actual:
                    actual = {
                        e["id"]
                        for e in json.loads(t["roster"])
                        if any(
                            p["id"] == m["id"]
                            for p in old_state["players"]
                            for m in e["members"]
                        )
                    }
                expected = {
                    slot["id"] for slot in projected[downstream["seq"] - 1]["slots"]
                }
                if expected == actual:
                    continue
                require(
                    body.replay or old_state["phase"] == "lobby",
                    "Меняется состав начатой встречи. Подтвердите переигровку зависимых встреч",
                )
                archive_fixture(db, tid, downstream, old_state)
                projected = detail(db, t)["fixtures"]
        return {"ok": True}


def archive_fixture(db, tid, match, state):
    seq, code = match["seq"], match["code"]
    db.execute(
        "INSERT INTO replayed_fixtures VALUES(?,?,?,?)",
        (tid, seq, code, json.dumps(match["changes"])),
    )
    db.execute("DELETE FROM adjustments WHERE tournament=? AND seq=?", (tid, seq))
    db.execute("UPDATE fixtures SET code=NULL WHERE tournament=? AND seq=?", (tid, seq))
    state["superseded"] = True
    state["revision"] += 1
    db.execute("UPDATE rooms SET state=? WHERE code=?", (json.dumps(state), code))
