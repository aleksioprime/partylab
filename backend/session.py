import secrets
import time
from datetime import datetime, timezone

from fastapi import HTTPException
from . import rounds, competition

ACTIVE_PHASES = {"lobby", "playing", "paused"}


def require(condition, message):
    if not condition:
        raise HTTPException(409, message)


def standings(state):
    people = state["players"]
    entries = {
        p["team"] if state["teams"] else p["id"]: p["team"]
        if state["teams"]
        else p["name"]
        for p in people
    }
    totals = {key: 0 for key in entries}
    for event in state["events"]:
        totals[event["entry"]] += event["delta"]
    ordered = sorted(entries, key=lambda key: -totals[key])
    return [
        dict(
            id=key,
            name=entries[key],
            score=totals[key],
            rank=1 + sum(v > totals[key] for v in totals.values()),
        )
        for key in ordered
    ]


def add_player(state, name, maximum, team=None):
    require(state["phase"] == "lobby", "Состав уже зафиксирован")
    name = name.strip()
    require(0 < len(name) <= 48, "Введите имя до 48 символов")
    require(len(state["players"]) < maximum, "Комната заполнена")
    require(
        all(p["name"].casefold() != name.casefold() for p in state["players"]),
        "Это имя уже занято",
    )
    if state["teams"]:
        team = team or min(
            state["teams"], key=lambda t: sum(p["team"] == t for p in state["players"])
        )
        require(team in state["teams"], "Выберите команду")
    player = dict(
        id=secrets.token_hex(8), name=name, team=team if state["teams"] else None
    )
    state["players"].append(player)
    return player


def apply(state, cmd, game):
    op = cmd.action
    phase = state["phase"]
    require(
        not state.get("tournament") or op not in ("player", "team", "shuffle"),
        "Состав турнира зафиксирован",
    )
    require(
        cmd.revision == state["revision"],
        "Комната обновилась. Проверьте состояние и повторите действие.",
    )
    card = game["cards"][state["round"] - 1] if state["round"] else {}
    if op in (
        "pick",
        "open_buzz",
        "correct",
        "wrong",
        "skip_cell",
        "back_board",
        "open_trade",
        "hint",
        "payout",
        "fold",
    ):
        require(phase == "playing", "Сначала продолжите игру")
        if card.get("kind") == "board":
            competition.board_action(state, card, cmd, None, True)
            if op in ("pick", "back_board"):
                state["activity"].pop("playback", None)
        elif card.get("kind") == "stock":
            competition.stock_action(state, card, cmd, None, True)
        else:
            raise HTTPException(409, "Это действие недоступно в текущем раунде")
    elif op in (
        "timer",
        "close",
        "review",
        "measure",
        "award_trial",
        "media_play",
        "media_pause",
        "media_restart",
    ):
        require(state.get("activity"), "Раунд не поддерживает это действие")
        rounds.handle(state, card, cmd, {e["id"] for e in standings(state)})
    elif op == "player":
        add_player(state, cmd.name, game["maximum"], cmd.team)
    elif op == "team":
        require(
            phase == "lobby" and cmd.team in state["teams"], "Распределение недоступно"
        )
        player = next((p for p in state["players"] if p["id"] == cmd.entry), None)
        require(player, "Игрок отсутствует")
        player["team"] = cmd.team
        player["captain"] = False
    elif op == "captain":
        require(phase == "lobby" and state["teams"], "Состав уже зафиксирован")
        player = next((p for p in state["players"] if p["id"] == cmd.entry), None)
        require(player, "Игрок отсутствует")
        for p in state["players"]:
            if p["team"] == player["team"]:
                p["captain"] = p["id"] == cmd.entry
    elif op == "shuffle":
        require(phase == "lobby" and state["teams"], "Жеребьёвка недоступна")
        players = state["players"][:]
        secrets.SystemRandom().shuffle(players)
        for i, player in enumerate(players):
            player["team"] = state["teams"][i % len(state["teams"])]
            player["captain"] = False
    elif op == "start":
        require(
            phase == "lobby" and len(state["players"]) >= game["minimum"],
            "Недостаточно игроков для старта",
        )
        require(
            all(any(p["team"] == t for p in state["players"]) for t in state["teams"]),
            "Заполните обе команды",
        )
        state.update(phase="playing", round=1)
        rounds.begin(state, game["cards"][0])
    elif op in ("pause", "resume"):
        require(
            phase == ("playing" if op == "pause" else "paused"), "Действие недоступно"
        )
        if state.get("activity"):
            if op == "pause":
                rounds.pause_clock(state["activity"])
                if state["activity"].get("playback", {}).get("playing"):
                    playback = state["activity"]["playback"]
                    playback.update(
                        position=playback["position"] + time.time() - playback["at"],
                        playing=False,
                    )
            else:
                rounds.resume_clock(state["activity"])
        state["phase"] = "paused" if op == "pause" else "playing"
    elif op == "next":
        require(
            phase == "playing" and state["round"] < state["rounds"], "Раунд недоступен"
        )
        rounds.complete(state, card)
        state["round"] += 1
        rounds.begin(state, game["cards"][state["round"] - 1])
    elif op in ("score", "undo"):
        require(phase == "playing", "Начисление доступно во время игры")
        require(card.get("kind") != "stock", "Фишки начисляются по правилам торгов")
        events = state["events"]
        if op == "undo":
            reversed_ids = {e.get("undo") for e in events}
            last = next(
                (
                    e
                    for e in reversed(events)
                    if not e.get("automatic")
                    and not e.get("undo")
                    and e["id"] not in reversed_ids
                ),
                None,
            )
            require(last, "Нет начислений для отмены")
            if last.get("review"):
                record = (
                    state.get("activity")
                    if last["round"] == state["round"]
                    else state["round_records"][str(last["round"])]
                )
                record["sheets"][last["entry"]]["points"] = (
                    None if last["round"] == state["round"] else 0
                )
            event = dict(
                entry=last["entry"],
                round=last["round"],
                delta=-last["delta"],
                undo=last["id"],
                reason="Отмена",
            )
        else:
            require(
                any(e["id"] == cmd.entry for e in standings(state)) and cmd.delta,
                "Проверьте участника и число очков",
            )
            event = dict(
                entry=cmd.entry,
                round=state["round"],
                delta=cmd.delta,
                reason=cmd.reason.strip() or "Решение ведущего",
            )
        events.append(dict(id=cmd.id, **event))
    elif op == "finish":
        require(
            phase in ("playing", "paused"), "Игра ещё не началась или уже завершена"
        )
        rounds.complete(state, card)
        state.update(phase="finished", finished=datetime.now(timezone.utc).isoformat())
    elif op == "cancel_room":
        require(phase in ACTIVE_PHASES, "Комната уже закрыта")
        state.pop("activity", None)
        state.update(phase="cancelled", closedAt=datetime.now(timezone.utc).isoformat())
    else:
        raise HTTPException(400, "Неизвестная команда")
