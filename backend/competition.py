"""Public and private state for board rounds and chip betting."""

from uuid import uuid4

from fastapi import HTTPException


def ensure(ok, message):
    if not ok:
        raise HTTPException(409, message)


def entries(state):
    return list(dict.fromkeys(p["team"] or p["id"] for p in state["players"]))


def event(state, entry, delta, reason):
    state["events"].append(
        dict(
            id=uuid4().hex,
            round=state["round"],
            entry=entry,
            delta=delta,
            reason=reason,
            automatic=True,
        )
    )


def begin(state, card):
    kind = card.get("kind")
    ids = entries(state)
    if kind == "board":
        state["activity"]["board"] = dict(
            phase="pick",
            chooser=ids[0],
            used=[],
            current=None,
            missed=[],
            responder=None,
            verdict="",
        )
    elif kind == "stock":
        if "wallets" not in state:
            starting = state.get("settings", {}).get("chips", 100)
            state["wallets"] = dict.fromkeys(ids, starting)
            for e in ids:
                event(state, e, starting, "Стартовый запас фишек")
        eligible = [e for e in ids if state["wallets"][e] > 0]
        state["activity"]["stock"] = dict(
            phase="numbers" if len(eligible) > 1 else "paid",
            eligible=eligible,
            guesses={},
            active=[],
            paidIn={},
            pending=[],
            hint=0,
            pot=0,
            payout={},
            log=[],
        )


def end_cell(b, verdict):
    b["used"].append(b["current"])
    b.update(phase="reveal", responder=None, verdict=verdict)


def board_action(state, card, cmd, entry, host, player=None):
    b = state["activity"]["board"]
    op = cmd.action
    if op == "pick":
        ensure(
            b["phase"] == "pick" and (host or entry == b["chooser"]),
            "Сейчас выбирает другой участник",
        )
        ensure(
            cmd.tile is not None
            and 0 <= cmd.tile < len(card["tiles"])
            and cmd.tile not in b["used"],
            "Карточка недоступна",
        )
        b.update(phase="read", current=cmd.tile, missed=[], responder=None, verdict="")
        b.pop("speaker", None)
        b.pop("submission", None)
    elif op == "buzz":
        ensure(
            not host and b["phase"] == "open" and entry not in b["missed"],
            "Кнопка уже закрыта",
        )
        b.update(phase="judge", responder=entry)
    elif op == "board_answer":
        ensure(
            not host
            and b["phase"] == "judge"
            and b["responder"] == entry
            and b.get("speakerId") == player["id"],
            "Ответ даёт нажавший кнопку",
        )
        tile = card["tiles"][b["current"]]
        mode = tile.get("mode", "oral")
        ensure(
            mode != "oral" and cmd.answer.strip() and "submission" not in b,
            "Ответ уже сдан или вопрос предполагает устный ответ",
        )
        ensure(
            mode != "choice" or cmd.answer in tile["options"],
            "Выберите предложенный вариант",
        )
        b["submission"] = cmd.answer
    else:
        ensure(host, "Требуется ведущий")
        if op == "open_buzz":
            ensure(b["phase"] == "read", "Кнопку сейчас нельзя открыть")
            b["phase"] = "open"
        elif op in ("correct", "wrong"):
            ensure(b["phase"] == "judge", "Сейчас никто не отвечает")
            e = b["responder"]
            tile = card["tiles"][b["current"]]
            ensure(
                op == "wrong"
                or tile.get("mode", "oral") == "oral"
                or b.get("submission"),
                "Дождитесь ответа на телефоне",
            )
            event(
                state,
                e,
                tile["price"] if op == "correct" else -tile["price"],
                f"{tile['topic']} · {tile['price']} · "
                + ("верно" if op == "correct" else "ошибка"),
            )
            if op == "correct":
                b["chooser"] = e
                end_cell(b, "Верный ответ")
            else:
                b["missed"].append(e)
                if len(b["missed"]) == len(entries(state)):
                    end_cell(b, "Ответов больше нет")
                else:
                    b.update(phase="read", responder=None)
                    b.pop("speaker", None)
                    b.pop("submission", None)
        elif op == "skip_cell":
            ensure(b["phase"] in ("read", "open"), "Сначала оцените ответ")
            end_cell(b, "Вопрос снят")
        elif op == "back_board":
            ensure(b["phase"] == "reveal", "Сначала завершите вопрос")
            b.update(
                phase="done" if len(b["used"]) == len(card["tiles"]) else "pick",
                current=None,
            )
        else:
            raise HTTPException(400, "Неизвестное действие поля")


def board_view(state, card, b, entry, host, player):
    tiles = card["tiles"]
    current = tiles[b["current"]] if b["current"] is not None else {}
    return dict(
        **{k: v for k, v in b.items() if k not in ("speakerId", "submission")},
        entry=entry,
        tiles=[dict(topic=t["topic"], price=t["price"]) for t in tiles],
        question=current.get("prompt", ""),
        answer=current.get("answer", "") if host or b["phase"] == "reveal" else "",
        mode=current.get("mode", "oral"),
        options=current.get("options", []),
        canAnswer=bool(player and player["id"] == b.get("speakerId")),
        submission=b.get("submission", "")
        if host or (player and player["id"] == b.get("speakerId"))
        else "",
    )


def pay_in(state, h, e, amount):
    ensure(0 <= amount <= state["wallets"][e], "Недостаточно фишек")
    state["wallets"][e] -= amount
    h["paidIn"][e] = h["paidIn"].get(e, 0) + amount
    h["pot"] += amount
    if amount:
        event(state, e, -amount, "Вклад в банк")


def settle(state, h, card):
    active = h["active"]
    diff = min(abs(h["guesses"][e] - card["target"]) for e in active)
    winners = [e for e in active if abs(h["guesses"][e] - card["target"]) == diff]
    share, extra = divmod(h["pot"], len(winners))
    for i, e in enumerate(winners):
        chips = share + int(i < extra)
        h["payout"][e] = chips
        state["wallets"][e] += chips
        event(state, e, chips, "Выигрыш банка")
    h.update(phase="paid", pot=0, pending=[])


def price_limits(state, h):
    if not h["active"]:
        return 0, 0
    return (
        max(h["paidIn"][e] for e in h["active"]),
        min(h["paidIn"][e] + state["wallets"][e] for e in h["active"]),
    )


def stock_action(state, card, cmd, entry, host):
    h = state["activity"]["stock"]
    op = cmd.action
    if op == "number":
        ensure(
            not host
            and h["phase"] == "numbers"
            and entry in h["eligible"]
            and entry not in h["guesses"],
            "Число уже зафиксировано или приём закрыт",
        )
        ensure(cmd.number is not None, "Введите целое число")
        h["guesses"][entry] = cmd.number
        return
    if op == "open_trade":
        ensure(
            host and h["phase"] == "numbers" and h["guesses"],
            "Дождитесь хотя бы одного числа",
        )
        h["active"] = [e for e in h["eligible"] if e in h["guesses"]]
        ante = min(
            state.get("settings", {}).get("ante", 1),
            *(state["wallets"][e] for e in h["active"]),
        )
        for e in h["active"]:
            pay_in(state, h, e, ante)
        if len(h["active"]) == 1:
            settle(state, h, card)
            return
        h["phase"] = "hint"
        return
    if op == "hint":
        ensure(host and h["phase"] == "hint", "Сначала завершите круг торгов")
        h["hint"] += 1
        h.update(phase="trade", pending=h["active"][:])
        return
    if op == "payout":
        ensure(host and h["phase"] == "showdown", "Торги ещё идут")
        settle(state, h, card)
        return
    ensure(h["phase"] == "trade" and h["pending"], "Торги закрыты")
    e = h["pending"][0]
    ensure(
        (not host and entry == e) or (host and op == "fold"), "Дождитесь своего хода"
    )
    price, limit = price_limits(state, h)
    if op == "fold":
        h["active"].remove(e)
        h["pending"].pop(0)
    else:
        ensure(op in ("check", "call", "raise"), "Выберите действие торгов")
        due = price - h["paidIn"][e]
        if op == "raise":
            ensure(
                cmd.amount is not None and price < cmd.amount <= limit,
                "Повышение превышает доступный лимит или текущую ставку",
            )
            pay_in(state, h, e, cmd.amount - h["paidIn"][e])
            i = h["active"].index(e)
            h["pending"] = h["active"][i + 1 :] + h["active"][:i]
        else:
            ensure(
                (op == "check" and due == 0) or (op == "call" and due > 0),
                "Проверьте размер текущей ставки",
            )
            pay_in(state, h, e, due)
            h["pending"].pop(0)
    h["log"].append(dict(entry=e, action=op, total=h["paidIn"][e], hint=h["hint"]))
    if len(h["active"]) == 1:
        settle(state, h, card)
    elif not h["pending"]:
        h["phase"] = "showdown" if h["hint"] == len(card["hints"]) else "hint"


def stock_view(state, card, h, entry):
    price, limit = price_limits(state, h)
    reveal = h["phase"] == "paid"
    return dict(
        phase=h["phase"],
        entry=entry,
        eligible=h["eligible"],
        submitted=list(h["guesses"]),
        mine=h["guesses"].get(entry),
        active=h["active"],
        paidIn=h["paidIn"],
        wallets=state["wallets"],
        pot=h["pot"],
        price=price,
        limit=limit,
        hints=card["hints"][: h["hint"]],
        turn=next(iter(h["pending"]), None),
        log=h["log"],
        payout=h["payout"],
        guesses={e: h["guesses"][e] for e in h["active"]} if reveal else {},
        target=card["target"] if reveal else None,
    )
