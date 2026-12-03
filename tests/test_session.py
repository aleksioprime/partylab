import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from account_fixture import local_client, setup_admin
from backend import storage


class Evening(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        old = storage.DATA
        self.addCleanup(setattr, storage, "DATA", old)
        storage.DATA = Path(tmp.name)
        self.client = local_client().__enter__()
        setup_admin(self.client)
        self.addCleanup(self.client.__exit__, None, None, None)

    def test_evening(self):
        client = self.client
        created = client.post(
            "/api/rooms", json=dict(game=2, rounds=2, teams=True)
        ).json()
        base = "/api/rooms/" + created["code"]
        auth = {"x-host": created["host"]}
        ticket = client.post(base + "/invite", headers=auth).json()
        new = client.post(base + "/claim", json=ticket).json()["host"]
        self.assertEqual(client.post(base + "/claim", json=ticket).status_code, 409)
        self.assertFalse(client.get(base, headers=auth).json()["isHost"])
        auth = {"x-host": new}
        for name in ["Ева", "Макс"]:
            player = dict(name=name, key=uuid4().hex)
            first = client.post(base + "/join", json=player).json()
            self.assertEqual(first, client.post(base + "/join", json=player).json())

        def send(action, **kw):
            cmd = dict(
                action=action,
                revision=client.get(base).json()["revision"],
                id=uuid4().hex,
                **kw,
            )
            self.assertEqual(client.post(base + "/commands", json=cmd).status_code, 403)
            r = client.post(base + "/commands", headers=auth, json=cmd)
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(
                client.post(base + "/commands", headers=auth, json=cmd).status_code, 200
            )

        send("start")
        self.assertEqual(client.get(base).json()["answer"], "")
        self.assertTrue(client.get(base, headers=auth).json()["answer"])
        send("score", entry="Янтарь", delta=4)
        send("undo")
        send("next")
        send("pause")
        send("resume")
        send("score", entry="Индиго", delta=3)
        send("finish")
        storage.initialize()
        result = client.get("/api/history").json()[0]
        self.assertEqual(result["standings"][0]["name"], "Индиго")
        self.assertEqual([e["score"] for e in result["standings"]], [3, 0])

    def test_catalog_versions(self):
        client = self.client
        visitor = self.enterContext(local_client())
        game = client.get("/api/games/1?editing=true").json()
        publish = f"/api/games?id=1&version={game['version']}"
        self.assertEqual(visitor.post(publish, json=game).status_code, 401)
        room = client.post("/api/rooms", json=dict(game=1, rounds=1)).json()
        game["rules"] = "Новая редакция"
        client.post(publish, json=game).raise_for_status()
        self.assertEqual(
            client.get("/api/games/1").json()["version"], game["version"] + 1
        )
        self.assertNotEqual(
            client.get("/api/rooms/" + room["code"]).json()["rules"], game["rules"]
        )
        self.assertNotIn("answer", client.get("/api/games/1").json()["cards"][0])
