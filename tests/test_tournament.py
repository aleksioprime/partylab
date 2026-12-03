import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

from account_fixture import local_client, setup_admin
from backend import storage
from backend.main import app


class League(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        old = storage.DATA
        self.addCleanup(setattr, storage, "DATA", old)
        storage.DATA = Path(tmp)
        self.client = self.enterContext(local_client())
        setup_admin(self.client)

    def create(self, team=False):
        entries = (
            [
                {"name": "Север", "members": ["Ева", "Олег"]},
                {"name": "Юг", "members": ["Рая", "Ян"]},
            ]
            if team
            else [{"name": s} for s in ["Ева", "Макс", "Тим"]]
        )
        data = dict(
            title="Игровой вечер",
            mode="team" if team else "individual",
            entries=entries,
            fixtures=[
                dict(game=2, rounds=1, scale=[5, 2]),
                dict(game=3, rounds=1, scale=None),
            ],
        )
        r = self.client.post("/api/tournaments", json=data)
        self.assertEqual(r.status_code, 200, r.text)
        self.t = "/api/tournaments/" + r.json()["id"]
        self.org = {"x-organizer": r.json()["organizer"]}

    def open(self, seq):
        r = self.client.post(f"{self.t}/games/{seq}/open", headers=self.org).json()
        return "/api/rooms/" + r["code"], {"x-host": r["host"]}

    def command(self, room, auth, action, expect=200, **fields):
        data = dict(
            action=action,
            id=uuid4().hex,
            revision=self.client.get(room).json()["revision"],
            **fields,
        )
        r = self.client.post(room + "/commands", headers=auth, json=data)
        self.assertEqual(r.status_code, expect, r.text)
        if expect == 200:
            self.client.post(
                room + "/commands", headers=auth, json=data
            ).raise_for_status()

    def test_league(self):
        self.create()
        self.assertEqual(
            self.enterContext(local_client())
            .post(self.t + "/games/1/open")
            .status_code,
            401,
        )
        with ThreadPoolExecutor(2) as pool:
            a, b = pool.map(self.open, [1, 1])
        self.assertEqual(a, b)
        room, host = a
        view = lambda: self.client.get(self.t).json()
        ids = [e["id"] for e in view()["entries"]]
        self.command(room, host, "player", 409, name="Другой")
        self.command(room, host, "start")
        for eid in ids[:2]:
            self.command(room, host, "score", entry=eid, delta=8)
        self.assertEqual(view()["completed"], 0)
        self.command(room, host, "finish")
        self.assertEqual([x["points"] for x in view()["table"]], [3.5, 3.5, 0])
        self.assertEqual(self.client.get(room).json()["tournament"], view()["id"])
        second, auth = self.open(2)
        self.command(second, auth, "start")
        self.command(second, auth, "score", entry=ids[2], delta=4)
        self.command(second, auth, "finish")
        storage.initialize()
        self.assertTrue(view()["finished"])
        self.assertEqual(view()["table"][0]["id"], ids[2])
        correction = dict(
            id=uuid4().hex, entry=ids[0], score=9, reason="Уточнение судьи", revision=0
        )
        url = self.t + "/games/1/correct"
        self.assertEqual(
            self.enterContext(local_client()).post(url, json=correction).status_code,
            401,
        )
        for _ in range(2):
            self.client.post(url, json=correction, headers=self.org).raise_for_status()
        self.assertEqual(
            self.client.post(
                url, json={**correction, "id": uuid4().hex}, headers=self.org
            ).status_code,
            409,
        )
        self.assertEqual([e["points"] for e in view()["table"]], [5, 4, 2])
        f = view()["fixtures"][0]
        self.assertEqual(len(f["changes"]), 1)
        self.assertEqual(f["results"][0]["original"], 8)
        self.assertEqual(self.client.get("/api/tournaments").json()[0]["completed"], 2)

    def test_team_roster(self):
        self.create(True)
        room, auth = self.open(1)
        key = uuid4().hex
        for _ in range(2):
            self.client.post(
                room + "/join", json=dict(key=key, name="Ева")
            ).raise_for_status()
        self.assertEqual(
            self.client.post(
                room + "/join", json=dict(key=uuid4().hex, name="Ева")
            ).status_code,
            409,
        )
        self.command(room, auth, "shuffle", 409)
        self.command(room, auth, "start")
        self.command(room, auth, "score", entry="Юг", delta=1)
        self.command(room, auth, "finish")
        t = self.client.get(self.t).json()
        self.assertEqual(t["table"][0]["name"], "Юг")
        self.assertEqual(t["table"][0]["points"], 5)
        self.assertEqual(len(self.client.get(room).json()["players"]), 4)
