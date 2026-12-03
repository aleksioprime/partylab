"""Single-elimination draw. A source is an entry or a place in an earlier fixture."""

import json
import secrets
from collections import Counter
from itertools import combinations

from .session import require


def draw(roster, config):
    seeds = [e["id"] for e in roster]
    if config.seeding == "random":
        secrets.SystemRandom().shuffle(seeds)
    matches = []
    byes = []
    groups = []

    def add(stage, label, level, sources, advance):
        matches.append(
            dict(
                stage=stage, label=label, level=level, sources=sources, advance=advance
            )
        )
        return len(matches)

    entrants = [dict(entry=e) for e in seeds]
    if config.format == "groups":
        require(
            2 <= config.groups <= len(seeds) // 2,
            "В каждой группе нужно хотя бы две заявки",
        )
        require(
            config.qualifiers <= len(seeds) // config.groups,
            "Проходных мест больше, чем заявок в группе",
        )
        for i in range(config.groups):
            label = f"Группа {i + 1}"
            members = entrants[i :: config.groups]
            if config.group_mode == "round_robin":
                pairs = [
                    add("group", label, 0, pair, 0) for pair in combinations(members, 2)
                ]
                groups.append(
                    dict(
                        label=label,
                        entries=[e["entry"] for e in members],
                        matches=pairs,
                    )
                )
            else:
                add("group", label, 0, members, config.qualifiers)
        entrants = [
            {"group" if groups else "match": g, "place": k}
            for k in range(1, config.qualifiers + 1)
            for g in range(1, config.groups + 1)
        ]
    size = 1 << (len(entrants) - 1).bit_length()
    order = [1, 2]
    while len(order) < size:
        complement = len(order) * 2 + 1
        order = [x for seed in order for x in (seed, complement - seed)]
    current = [entrants[n - 1] if n <= len(entrants) else None for n in order]
    level = 0
    while len(current) > 1:
        level += 1
        label = {2: "Финал", 4: "Полуфинал", 8: "Четвертьфинал"}.get(
            len(current), f"1/{len(current) // 2} финала"
        )
        following = []
        for a, b in zip(current[::2], current[1::2]):
            if a is None or b is None:
                source = a or b
                byes.append(source)
                following.append(source)
            else:
                seq = add("knockout", label, level, [a, b], 1)
                following.append(dict(match=seq, place=1))
        current = following
    return dict(
        format=config.format,
        rankStages=[
            stage
            for stage in dict.fromkeys(config.rank_stages)
            if config.format == "groups" or stage == "knockout"
        ],
        matches=matches,
        byes=byes,
        roundRobin=groups,
        qualifiers=config.qualifiers if config.format == "groups" else 0,
    )


def load_draw(db, tid):
    row = db.execute(
        "SELECT layout FROM tournament_draws WHERE tournament=?", (tid,)
    ).fetchone()
    return json.loads(row[0]) if row else None


def placements(scores, decisions):
    priority = {entry: i for i, entry in enumerate(decisions)}
    keys = {e: (-score, priority.get(e, len(priority))) for e, score in scores.items()}
    ordered = sorted(keys, key=keys.get)
    return {e: 1 + sum(keys[other] < keys[e] for other in ordered) for e in ordered}


def unresolved(places, k):
    counts = Counter(places.values())
    return [e for e, v in places.items() if v <= k and counts[v] > 1]


def group_tables(layout, fixtures):
    tables = []
    if not layout:
        return tables
    for group in layout.get("roundRobin", []):
        scores = {e: [0, 0] for e in group["entries"]}
        complete = True
        for seq in group["matches"]:
            if seq > len(fixtures) or not fixtures[seq - 1]["results"]:
                complete = False
                continue
            a, b = fixtures[seq - 1]["results"]
            difference = a["score"] - b["score"]
            scores[a["entry"]][0] += 3 if difference > 0 else int(difference == 0)
            scores[b["entry"]][0] += 3 if difference < 0 else int(difference == 0)
            scores[a["entry"]][1] += difference
            scores[b["entry"]][1] -= difference
        signature = json.dumps(scores, sort_keys=True)
        decisions = (
            group.get("order", []) if group.get("signature") == signature else []
        )
        priority = {e: i for i, e in enumerate(decisions)}
        keys = {
            e: (-p, -d, priority.get(e, len(priority))) for e, (p, d) in scores.items()
        }
        placed = {
            e: 1 + sum(other < keys[e] for other in keys.values()) for e in scores
        }
        pending = unresolved(placed, layout["qualifiers"]) if complete else []
        tables.append(
            dict(
                label=group["label"],
                matches=group["matches"],
                complete=complete,
                pending=pending,
                signature=signature,
                order=decisions,
                rows=[
                    dict(
                        entry=e,
                        points=scores[e][0],
                        difference=scores[e][1],
                        place=placed[e],
                    )
                    for e in sorted(scores, key=keys.get)
                ],
            )
        )
    return tables


def resolve(source, fixtures, roster, groups=()):
    if "entry" in source:
        eid = source["entry"]
        return dict(id=eid, label=roster[eid])
    if "group" in source:
        group = groups[source["group"] - 1]
        result = next((r for r in group["rows"] if r["place"] == source["place"]), None)
        if group["complete"] and result and result["entry"] not in group["pending"]:
            return dict(id=result["entry"], label=roster[result["entry"]])
        return dict(id=None, label=f"{source['place']}-е место · {group['label']}")
    match = fixtures[source["match"] - 1]
    result = next((r for r in match["results"] if r["place"] == source["place"]), None)
    eid = result["entry"] if result else None
    label = (
        f"{source['place']}-е место · {match['label']}"
        if match["stage"] == "group"
        else f"Победитель встречи {source['match']}"
    )
    return dict(id=eid, label=roster[eid] if eid else label)
