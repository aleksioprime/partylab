"""State and role-specific views for timed challenges and quiz rounds."""

import time
from . import competition

from fastapi import HTTPException


def check(condition, message):
    if not condition:
        raise HTTPException(409, message)


def begin(state, card):
    now = time.time()
    kind = card.get("kind", "manual")
    seconds = card.get("seconds", 0)
    state["activity"] = dict(
        deadline=now + seconds if kind == "quiz" and seconds else None,
        remaining=None,
        closed=False,
        sheets={},
        measurements=[],
    )
    competition.begin(state, card)


def closed(activity, now):
    deadline = activity.get("deadline")
    return activity["closed"] or (deadline is not None and deadline <= now)


def pause_clock(activity):
    if activity.get("deadline") is not None:
        activity["remaining"] = max(0, activity["deadline"] - time.time())
        activity["closed"] |= activity["remaining"] == 0
        activity["deadline"] = None


def resume_clock(activity):
    remaining = activity.get("remaining")
    if remaining is not None:
        activity["deadline"] = time.time() + remaining
        activity["remaining"] = None


def entry_for(state, player):
    return player["team"] if state["teams"] else player["id"]


def can_submit(state, player):
    if not player:
        return False
    if not state["teams"]:
        return True
    members = [p for p in state["players"] if p["team"] == player["team"]]
    captain = next((p for p in members if p.get("captain")), None)
    # When no captain was assigned, the first connected team member can submit.
    representative = captain or next((p for p in members if p.get("connected")), None)
    return representative is None or representative["id"] == player["id"]


def submit(state, card, player, body):
    check(
        body.round == state["round"] and card.get("kind") == "quiz",
        "Этот раунд уже закрыт",
    )
    check(can_submit(state, player), "Бланк команды сдаёт капитан")
    entry = entry_for(state, player)
    activity = state["activity"]
    existing = activity["sheets"].get(entry)
    if existing:
        check(existing["answers"] == body.answers, "Бланк уже сдан")
        return False
    check(
        state["phase"] == "playing" and not closed(activity, time.time()),
        "Приём ответов закрыт",
    )
    questions = card["questions"]
    check(len(body.answers) == len(questions), "Заполните весь бланк")
    for question, answer in zip(questions, body.answers):
        check(answer.strip() and len(answer) <= 500, "Введите ответ до 500 символов")
        check(
            not question["options"] or answer in question["options"],
            "Выберите предложенный вариант",
        )
    activity["sheets"][entry] = dict(
        entry=entry, author=player["id"], answers=body.answers, points=None
    )
    return True


def complete(state, card):
    a = state.get("activity")
    if not a:
        return
    if "board" in a:
        check(
            a["board"]["phase"] in ("pick", "reveal", "done"),
            "Сначала завершите открытую карточку",
        )
    if "stock" in a:
        check(
            a["stock"]["phase"] in ("paid", "numbers") and not a["stock"]["pot"],
            "Сначала разыграйте банк",
        )
    if card.get("kind") == "quiz":
        check(closed(a, time.time()), "Сначала закройте приём ответов")
        check(
            all(s["points"] is not None for s in a["sheets"].values()),
            "Проверьте все сданные бланки",
        )
    state.setdefault("round_records", {})[str(state["round"])] = a
    del state["activity"]


def visible_media(state, card, is_host=False, player=None):
    if card.get("kind") == "private" and not is_host:
        players = state["players"]
        if not players or player != players[(state["round"] - 1) % len(players)]:
            return None
    board = state.get("activity", {}).get("board")
    if board and board["current"] is not None:
        media = card["tiles"][board["current"]].get("media")
        if media:
            return media
    return card.get("media")


def handle(state, card, cmd, entries):
    a = state["activity"]
    check(state["phase"] == "playing", "Сначала продолжите игру")
    if cmd.action == "timer":
        check(card.get("kind") == "trial", "Таймер недоступен")
        a.update(deadline=time.time() + card["seconds"], remaining=None, closed=False)
    elif cmd.action == "measure":
        check(
            card.get("kind") == "trial"
            and cmd.entry in entries
            and cmd.value is not None
            and not a.get("trialAwarded"),
            "Проверьте результат попытки",
        )
        a["measurements"].append(
            dict(entry=cmd.entry, value=cmd.value, unit=card["unit"])
        )
    elif cmd.action == "award_trial":
        settings = state.get("settings", {})
        order = settings.get("trial_order", "manual")
        measurements = a["measurements"]
        check(
            card.get("kind") == "trial"
            and order != "manual"
            and measurements
            and not a.get("trialAwarded"),
            "Начисление за замер недоступно",
        )
        best = (min if order == "lower" else max)(m["value"] for m in measurements)
        for entry in dict.fromkeys(
            m["entry"] for m in measurements if m["value"] == best
        ):
            competition.event(state, entry, settings["trial_points"], "Лучший замер")
        a["trialAwarded"] = True
    elif cmd.action in ("media_play", "media_pause", "media_restart"):
        media = visible_media(state, card, True)
        check(
            media
            and media["kind"] in ("audio", "video")
            and card.get("kind") != "private",
            "У раунда нет общего медиаплеера",
        )
        now = time.time()
        previous = a.get("playback", {})
        position = previous.get("position", 0)
        if previous.get("playing"):
            position += max(0, now - previous["at"])
        a["playback"] = dict(
            playing=cmd.action != "media_pause",
            position=0 if cmd.action == "media_restart" else position,
            at=now,
        )
    elif cmd.action == "close":
        check(card.get("kind") == "quiz", "Этот раунд без бланков")
        a.update(closed=True, deadline=None)
    elif cmd.action == "review":
        check(
            card.get("kind") == "quiz" and closed(a, time.time()),
            "Сначала закройте приём ответов",
        )
        sheet = a["sheets"].get(cmd.entry)
        check(sheet and sheet["points"] is None, "Бланк отсутствует или уже проверен")
        sheet["points"] = cmd.delta
        state["events"].append(
            dict(
                id=cmd.id,
                entry=cmd.entry,
                delta=cmd.delta,
                round=state["round"],
                reason="Проверка бланка",
                review=True,
            )
        )


def view(state, card, is_host, player):
    now = time.time()
    a = state.get("activity", {})
    sheets = a.get("sheets", {})
    kind = card.get("kind", "manual")
    private = kind == "private"
    recipient = (
        state["players"][(state["round"] - 1) % len(state["players"])]
        if private and state["players"]
        else {}
    )
    return dict(
        kind=kind,
        board=competition.board_view(
            state,
            card,
            a["board"],
            entry_for(state, player) if player else None,
            is_host,
            player,
        )
        if "board" in a
        else None,
        stock=competition.stock_view(
            state, card, a["stock"], entry_for(state, player) if player else None
        )
        if "stock" in a
        else None,
        media=visible_media(state, card, is_host, player),
        playback=a.get("playback"),
        trialAwarded=a.get("trialAwarded", False),
        personal=card.get("answer", "") if private and player == recipient else "",
        recipient=recipient.get("name", ""),
        questions=card.get("questions", []) if kind == "quiz" else [],
        seconds=card.get("seconds", 0),
        unit=card.get("unit", ""),
        deadline=a.get("deadline"),
        remaining=a.get("remaining"),
        serverTime=now,
        closed=closed(a, now) if a else True,
        canSubmit=can_submit(state, player),
        mySheet=sheets.get(entry_for(state, player)) if player else None,
        sheets=list(sheets.values()) if is_host else [],
        measurements=a.get("measurements", []),
    )
