import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from account_fixture import local_client, setup_admin
from backend import storage
from backend.main import app


class Quiz(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        old = storage.DATA
        self.addCleanup(setattr, storage, "DATA", old)
        storage.DATA = Path(tmp.name)
        self.client = self.enterContext(local_client())
        self.now = 2000000000
        self.enterContext(
            patch("backend.rounds.time.time", side_effect=lambda: self.now)
        )
        setup_admin(self.client)

    def create(self, game=5, teams=False):
        result = self.client.post(
            "/api/rooms",
            json=dict(
                game=game,
                rounds=len(self.client.get(f"/api/games/{game}").json()["cards"]),
                teams=teams,
            ),
        ).json()
        self.base = "/api/rooms/" + result["code"]
        self.host = {"x-host": result["host"]}
        self.guests = []
        self.ids = []
        for name in ["Ева", "Макс", "Тим"]:
            key = uuid4().hex
            self.guests.append({"x-player": key})
            r = self.client.post(self.base + "/join", json=dict(key=key, name=name))
            self.ids.append(r.json()["player"])

    def view(self, headers=None):
        return self.client.get(self.base, headers=headers).json()

    def cmd(self, action, expect=200, **fields):
        data = dict(
            action=action, id=uuid4().hex, revision=self.view()["revision"], **fields
        )
        r = self.client.post(self.base + "/commands", headers=self.host, json=data)
        self.assertEqual(r.status_code, expect, r.text)
        if expect == 200:
            self.client.post(
                self.base + "/commands", headers=self.host, json=data
            ).raise_for_status()

    def submit(self, idx, answers, expect=200):
        data = dict(round=self.view()["round"], answers=answers)
        r = self.client.post(
            self.base + "/answers", json=data, headers=self.guests[idx]
        )
        self.assertEqual(r.status_code, expect, r.text)

    def test_rounds(self):
        self.create()
        self.cmd("start")
        self.cmd("timer")
        self.now += 10
        self.cmd("pause")
        self.assertEqual(self.view()["activity"]["remaining"], 20)
        self.now += 120
        self.cmd("resume")
        self.assertEqual(self.view()["activity"]["deadline"], self.now + 20)
        self.cmd("measure", entry=self.ids[0], value=8)
        self.cmd("next")
        self.assertEqual(self.view()["activity"]["media"]["kind"], "image")
        self.submit(0, ["unknown"], 409)
        self.assertEqual(
            self.client.post(
                self.base + "/answers", json=dict(round=2, answers=["3"])
            ).status_code,
            403,
        )
        self.cmd("pause")
        self.submit(0, ["3"], 409)
        self.now += 100
        self.cmd("resume")
        self.now += 59.9
        self.submit(0, ["3"])
        self.submit(0, ["3"])
        self.submit(0, ["2"], 409)
        self.assertIsNone(self.view(self.guests[1])["activity"]["mySheet"])
        self.assertEqual(self.view()["activity"]["sheets"], [])
        self.cmd("review", entry=self.ids[0], delta=4, expect=409)
        self.now += 0.1
        self.submit(1, ["4"], 409)
        self.cmd("next", expect=409)
        self.assertTrue(self.view()["activity"]["closed"])
        self.cmd("review", entry=self.ids[0], delta=4)
        self.cmd("review", entry=self.ids[0], delta=4, expect=409)
        self.cmd("undo")
        self.cmd("review", entry=self.ids[0], delta=2)
        self.cmd("next")
        self.submit(1, ["четыре"])
        self.cmd("close")
        self.cmd("review", entry=self.ids[1], delta=1)
        self.cmd("next")
        self.submit(0, ["По часовой стрелке"], 409)
        self.submit(0, ["По часовой стрелке", "круг"])
        self.cmd("close")
        self.cmd("review", entry=self.ids[0], delta=2)
        self.cmd("finish")
        result = self.view()
        self.assertEqual(result["standings"][0]["score"], 4)
        self.assertEqual(result["trials"][0]["value"], 8)
        self.assertNotIn("round_records", result)

    def test_team_and_private_card(self):
        game = self.client.get("/api/games/5?editing=true").json()
        game["cards"] = [
            dict(prompt="Объясните слово", kind="private", answer="Маяк"),
            game["cards"][1],
        ]
        gid = self.client.post("/api/games?id=5&version=1", json=game).json()["id"]
        self.create(gid, teams=True)
        self.cmd("captain", entry=self.ids[2])
        self.cmd("start")
        self.assertEqual(self.view(self.guests[0])["activity"]["personal"], "Маяк")
        self.assertEqual(self.view(self.guests[1])["activity"]["personal"], "")
        self.assertNotIn("Маяк", str(self.view()))
        self.cmd("next")
        self.submit(0, ["3"], 409)
        self.submit(2, ["3"])
        self.assertEqual(
            self.view(self.guests[0])["activity"]["mySheet"]["author"], self.ids[2]
        )
        self.cmd("close")
        self.cmd("review", entry="Янтарь", delta=2)
        self.cmd("finish")

    def test_editor_upload(self):
        image = (
            Path(__file__).resolve().parents[1]
            / "frontend/public/quiz-media/mosaic.png"
        ).read_bytes()
        r = self.enterContext(local_client()).post(
            "/api/media", headers={"content-type": "image/png"}, content=image
        )
        self.assertEqual(r.status_code, 401)
        r = self.client.post(
            "/api/media",
            headers={"content-type": "image/png"},
            content=image,
        )
        self.assertEqual(self.client.get(r.json()["url"]).content, image)
        self.assertEqual(r.json()["kind"], "image")
