import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

from account_fixture import local_client, setup_admin
from backend import storage


class Competition(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        old = storage.DATA
        self.addCleanup(setattr, storage, "DATA", old)
        storage.DATA = Path(tmp)
        self.client = self.enterContext(local_client())
        setup_admin(self.client)

    def start(self, game, teams=False, **settings):
        result = self.client.post(
            "/api/rooms", json=dict(game=game, rounds=1, teams=teams, settings=settings)
        ).json()
        self.base = "/api/rooms/" + result["code"]
        self.host = {"x-host": result["host"]}
        self.headers = []
        self.ids = []
        for name in ["Ева", "Макс", "Тим"]:
            key = uuid4().hex
            self.headers.append({"x-player": key})
            self.ids.append(
                self.client.post(
                    self.base + "/join", json=dict(name=name, key=key)
                ).json()["player"]
            )
        self.command("start")

    def view(self, headers=None):
        return self.client.get(self.base, headers=headers).json()

    def command(self, action, expect=200, **fields):
        body = dict(
            id=uuid4().hex, revision=self.view()["revision"], action=action, **fields
        )
        r = self.client.post(self.base + "/commands", headers=self.host, json=body)
        self.assertEqual(r.status_code, expect, r.text)
        if expect == 200:
            self.client.post(
                self.base + "/commands", headers=self.host, json=body
            ).raise_for_status()

    def move(self, i, action, expect=200, **fields):
        body = dict(
            id=uuid4().hex,
            round=1,
            revision=self.view()["revision"],
            action=action,
            **fields,
        )
        r = self.client.post(self.base + "/moves", headers=self.headers[i], json=body)
        self.assertEqual(r.status_code, expect, r.text)
        if expect == 200:
            self.client.post(
                self.base + "/moves", headers=self.headers[i], json=body
            ).raise_for_status()

    def test_field(self):
        self.start(6)
        self.move(1, "pick", 409, tile=1)
        self.move(0, "pick", tile=0)
        self.assertNotIn("Дуб", str(self.view()))
        self.move(0, "buzz", 409)
        self.command("open_buzz")
        rev = self.view()["revision"]

        def buzz(i):
            return self.client.post(
                self.base + "/moves",
                headers=self.headers[i],
                json=dict(round=1, id=uuid4().hex, revision=rev, action="buzz"),
            ).status_code

        with ThreadPoolExecutor(2) as pool:
            codes = list(pool.map(buzz, [0, 1]))
        self.assertEqual(sorted(codes), [200, 409])
        first = codes.index(200)
        self.command("wrong")
        self.command("open_buzz")
        self.move(first, "buzz", 409)
        self.move(2, "buzz")
        self.command("correct")
        self.assertEqual(self.view()["activity"]["board"]["answer"], "Дуб")
        self.command("back_board")
        self.move(2, "pick", 409, tile=0)
        self.move(2, "pick", tile=1)
        self.command("skip_cell")
        self.command("finish")
        self.assertEqual(self.view()["standings"][0]["score"], 100)

    def test_bank(self):
        self.start(7)
        for i, n in enumerate([15839, 15841, 9]):
            self.move(i, "number", number=n)
        self.move(0, "number", 409, number=15840)
        self.assertEqual(self.view(self.headers[1])["activity"]["stock"]["mine"], 15841)
        for headers in [None, self.host]:
            stock = self.view(headers)["activity"]["stock"]
            self.assertEqual(stock["guesses"], {})
            self.assertIsNone(stock["target"])
            self.assertIsNone(stock["mine"])
            self.assertEqual(stock["hints"], [])
        self.command("open_trade")
        self.command("finish", 409)
        self.command("hint")
        self.move(1, "raise", 409, amount=4)
        self.move(0, "raise", 409, amount=101)
        self.move(0, "raise", amount=4)
        storage.initialize()
        h = self.view(self.headers[0])["activity"]["stock"]
        self.assertEqual(
            (h["wallets"][self.ids[0]], h["paidIn"][self.ids[0]], h["pot"]), (96, 4, 6)
        )
        self.move(1, "call")
        self.move(2, "fold")
        self.command("hint")
        self.move(0, "check")
        self.move(1, "check")
        self.command("payout")
        self.command("payout", 409)
        h = self.view()["activity"]["stock"]
        self.assertEqual(h["payout"], {self.ids[0]: 5, self.ids[1]: 4})
        self.assertNotIn(self.ids[2], h["guesses"])
        self.assertEqual(h["pot"] + sum(h["wallets"].values()), 300)
        self.command("finish")
        self.assertEqual(sum(e["score"] for e in self.view()["standings"]), 300)

    def test_phone_answers_and_media_in_board_cells(self):
        game = self.client.get("/api/games/6?editing=true").json()
        tiles = game["cards"][0]["tiles"]
        tiles[0].update(
            mode="choice",
            options=["Дуб", "Ясень"],
            media=dict(kind="audio", url="/quiz-media/rhythm.wav"),
        )
        tiles[1]["mode"] = "text"
        self.client.post(
            f"/api/games?id=6&version={game['version']}", json=game
        ).raise_for_status()
        self.start(6)
        self.move(0, "pick", tile=0)
        self.command("media_restart")
        self.assertTrue(self.view()["activity"]["playback"]["playing"])
        self.command("media_pause")
        self.assertFalse(self.view()["activity"]["playback"]["playing"])
        self.command("open_buzz")
        self.move(0, "buzz")
        self.command("correct", 409)
        self.move(1, "board_answer", 409, answer="Дуб")
        self.move(0, "board_answer", 409, answer="Вариант вне списка")
        self.move(0, "board_answer", answer="Ясень")
        self.assertEqual(
            self.view(self.host)["activity"]["board"]["submission"], "Ясень"
        )
        self.assertEqual(self.view()["activity"]["board"]["submission"], "")
        self.assertEqual(
            self.view(self.headers[1])["activity"]["board"]["submission"], ""
        )
        self.command("wrong")
        self.command("skip_cell")
        self.command("back_board")
        self.assertIsNone(self.view()["activity"]["playback"])
        self.move(0, "pick", tile=1)
        self.command("open_buzz")
        self.move(1, "buzz")
        self.move(1, "board_answer", answer="Мой текстовый ответ")
        self.command("correct")
        self.command("finish")

    def test_room_chips_and_trial_scoring(self):
        self.start(7, chips=20, ante=3)
        for i in range(3):
            self.move(i, "number", number=15840 + i)
        self.command("open_trade")
        self.assertEqual(self.view()["activity"]["stock"]["pot"], 9)
        self.start(3, trial_order="lower", trial_points=4)
        for i, outcome in enumerate((3, 5, 3)):
            self.command("measure", entry=self.ids[i], value=outcome)
        self.command("award_trial")
        self.command("award_trial", 409)
        self.assertEqual([e["score"] for e in self.view()["standings"]], [4, 4, 0])

    def test_team_fold(self):
        self.start(7, True)
        self.move(2, "number", 409, number=12)
        self.move(0, "number", number=-10)
        self.move(1, "number", number=100)
        self.command("open_trade")
        self.command("hint")
        self.move(0, "fold")
        h = self.view()["activity"]["stock"]
        self.assertEqual(h["wallets"], {"Янтарь": 99, "Индиго": 101})
        self.assertEqual(h["payout"], {"Индиго": 2})
