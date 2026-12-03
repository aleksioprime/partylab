import test_tournament
import unittest


class Brackets(unittest.TestCase):
    setUp = test_tournament.League.setUp
    open = test_tournament.League.open
    command = test_tournament.League.command

    def create(self, fmt="knockout", size=6, teams=False, **options):
        entries = [
            dict(name=f"Заявка {i + 1}", members=[f"Игрок {i + 1}"] if teams else [])
            for i in range(size)
        ]
        plan = dict(game=2, rounds=1, scale=[5, 2])
        r = self.client.post(
            "/api/tournaments",
            json=dict(
                title="Кубок",
                format=fmt,
                mode="team" if teams else "individual",
                entries=entries,
                fixtures=[plan] * (2 if fmt == "groups" else 1),
                **options,
            ),
        )
        self.assertEqual(r.status_code, 200, r.text)
        self.t = "/api/tournaments/" + r.json()["id"]
        self.org = {"x-organizer": r.json()["organizer"]}

    def state(self):
        return self.client.get(self.t).json()

    def play(self, seq, tied=False):
        room, host = self.open(seq)
        self.command(room, host, "start")
        s = self.client.get(room).json()
        e = s["standings"][0]["id"]
        if tied:
            self.command(room, host, "finish", 409)
            self.command(room, host, "tiebreak", entry=e)
        else:
            self.command(room, host, "score", entry=e, delta=2)
        self.command(room, host, "finish")
        return room, host

    def test_six_entries_and_correction(self):
        self.create()
        draw = self.state()
        self.assertEqual(len(draw["byes"]), 2)
        self.assertEqual(len(draw["fixtures"]), 5)
        self.assertEqual(
            self.client.post(self.t + "/games/5/open", headers=self.org).status_code,
            409,
        )
        self.play(1, True)
        self.play(2)
        third = self.state()["fixtures"][2]
        self.assertTrue(third["ready"])
        first = self.state()["fixtures"][0]
        loser = next(r for r in first["results"] if r["entry"] != first["winner"])
        from uuid import uuid4

        def fix(score, rev, replay=False):
            return self.client.post(
                self.t + "/games/1/correct",
                headers=self.org,
                json=dict(
                    code=first["code"],
                    entry=loser["entry"],
                    score=score,
                    reason="Исправление",
                    id=uuid4().hex,
                    revision=rev,
                    replay=replay,
                ),
            )

        fix(3, 0).raise_for_status()
        self.assertIn(
            loser["entry"], [s["id"] for s in self.state()["fixtures"][2]["slots"]]
        )
        old, host = self.play(3)
        self.play(4)
        self.play(5)
        self.assertTrue(self.state()["champion"])
        self.assertEqual(fix(-2, 1).status_code, 409)
        fix(-2, 1, True).raise_for_status()
        draw = self.state()
        self.assertIsNone(draw["champion"])
        self.assertEqual(draw["completed"], 3)
        self.assertEqual(draw["fixtures"][2]["archived"][0]["code"], old.split("/")[-1])
        self.assertTrue(self.client.get(old).json()["superseded"])
        self.command(old, host, "score", 409, entry=loser["entry"], delta=1)
        self.play(3)
        self.play(5)
        self.assertTrue(self.state()["finished"])

    def test_groups_and_separate_rating(self):
        self.create(
            "groups", size=6, teams=True, groups=2, qualifiers=2, rank_stages=["group"]
        )
        for seq in [1, 2]:
            room, host = self.open(seq)
            self.command(room, host, "start")
            state = self.client.get(room).json()
            self.assertEqual(len(state["players"]), 3)
            e = state["standings"][0]["id"]
            self.command(room, host, "score", entry=e, delta=1)
            self.command(room, host, "finish", 409)
            self.command(room, host, "tiebreak", entry=state["standings"][2]["id"])
            self.command(room, host, "finish")
        d = self.state()
        g1, g2, semi1, semi2, final = d["fixtures"]

        def ranked(f):
            return [r["entry"] for r in sorted(f["results"], key=lambda r: r["place"])]

        self.assertEqual(
            [s["id"] for s in semi1["slots"]], [ranked(g1)[0], ranked(g2)[1]]
        )
        self.assertEqual(
            [s["id"] for s in semi2["slots"]], [ranked(g2)[0], ranked(g1)[1]]
        )
        for seq in [3, 4, 5]:
            self.play(seq)
        result = self.state()
        self.assertEqual(result["table"], d["table"])
        self.assertEqual(result["champion"], result["fixtures"][-1]["winner"])
        self.assertEqual(
            self.client.post("/api/tournaments/mine", json=[]).json()[0]["id"],
            result["id"],
        )
        self.assertEqual(
            self.client.post("/api/tournaments/mine", json=[result["id"]]).json()[0][
                "completed"
            ],
            5,
        )

    def test_two_entries_no_parallel_ranking(self):
        self.create(size=2, rank_stages=[], seeding="random")
        self.assertEqual(self.state()["byes"], [])
        room, host = self.play(1, True)
        self.assertEqual(self.state()["rankStages"], [])
        code = room.split("/")[-1]
        records = self.client.post(
            "/api/library/rooms", json={code: host["x-host"]}
        ).json()
        self.assertEqual(records[0]["phase"], "finished")
        self.assertTrue(records[0]["isHost"])

    def test_round_robin_and_group_tiebreak(self):
        self.create(
            "groups", group_mode="round_robin", qualifiers=1, rank_stages=["group"]
        )
        draw = self.state()
        self.assertEqual([len(g["matches"]) for g in draw["groups"]], [3, 3])
        self.assertFalse(draw["fixtures"][-1]["ready"])
        for seq in range(1, 7):
            room, host = self.open(seq)
            self.command(room, host, "start")
            self.command(room, host, "finish")
        draw = self.state()
        awarded = draw["table"]
        self.assertFalse(draw["fixtures"][-1]["ready"])
        for i, group in enumerate(draw["groups"], 1):
            self.assertEqual([r["points"] for r in group["rows"]], [2, 2, 2])
            self.client.post(
                f"{self.t}/groups/{i}/tiebreak",
                headers=self.org,
                json=dict(
                    entry=group["pending"][0], signature=group["signature"], revision=0
                ),
            ).raise_for_status()
        self.assertTrue(self.state()["fixtures"][-1]["ready"])
        self.play(7)
        final = self.state()
        self.assertTrue(final["champion"])
        self.assertEqual(final["table"], awarded)

    def test_close_room_and_reopen_tournament_fixture(self):
        self.create(size=2)
        room, host = self.open(1)
        invite = self.client.post(room + "/invite", headers=host).json()
        self.command(room, host, "start")
        self.command(room, host, "cancel_room")
        result = self.client.get(room).json()
        self.assertEqual(result["phase"], "cancelled")
        self.assertTrue(result["closedAt"])
        self.command(room, host, "finish", 409)
        self.assertEqual(
            self.client.post(room + "/claim", json=invite).status_code, 409
        )
        self.assertEqual(
            self.client.post(room + "/invite", headers=host).status_code, 409
        )
        self.assertEqual(self.state()["table"][0]["points"], 0)
        self.assertEqual(self.state()["fixtures"][0]["phase"], "planned")
        new_room, new_host = self.open(1)
        self.assertNotEqual(room, new_room)
        self.command(new_room, new_host, "start")
