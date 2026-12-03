import tempfile
import unittest
from pathlib import Path
from uuid import uuid4
from PIL import Image
from io import BytesIO
from account_fixture import local_client, setup_admin
from backend import storage
from backend.backup import transfer


class Operations(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.addCleanup(setattr, storage, "DATA", storage.DATA)
        storage.DATA = self.work / "live"
        self.admin = self.enterContext(local_client())
        setup_admin(self.admin)
        self.member = self.enterContext(local_client())
        self.visitor = self.enterContext(local_client())
        self.original = dict(
            name="Анна Петрова",
            email="anna@example.test",
            password="test-member-password",
        )
        self.user = self.admin.post("/api/admin/users", json=self.original).json()
        self.member.post(
            "/api/account/login",
            json=dict(login=self.original["email"], password=self.original["password"]),
        ).raise_for_status()
        self.uid = self.user["id"]

    def permissions(self, **changes):
        rows = self.admin.get("/api/admin/users").json()
        row = next(u for u in rows if u["id"] == self.uid)
        return self.admin.post("/api/admin/users/" + self.uid, json={**row, **changes})

    def test_permissions_profile_and_restore(self):
        m, a, v = self.member, self.admin, self.visitor
        setup = dict(game=5, rounds=1)
        self.assertEqual(v.post("/api/rooms", json=setup).status_code, 401)
        self.assertEqual(m.post("/api/rooms", json=setup).status_code, 403)
        self.assertEqual(m.get("/api/admin/users").status_code, 403)
        self.assertEqual(m.get("/api/games/5?editing=true").status_code, 403)
        self.permissions(games=[5]).raise_for_status()
        room = m.post("/api/rooms", json=setup).json()
        base = "/api/rooms/" + room["code"]
        self.assertTrue(m.get(base, headers={"x-host": "account"}).json()["isHost"])
        self.assertEqual(a.get(base, headers={"x-host": room["host"]}).status_code, 403)
        for path in (
            base,
            "/api/games",
            "/api/games/5",
            "/api/network",
            "/api/history",
            "/api/tournaments",
            "/api/admin/users",
            "/quiz-media/mosaic.png",
        ):
            self.assertEqual(v.get(path).status_code, 401, path)
        from starlette.websockets import WebSocketDisconnect

        with (
            self.assertRaises(WebSocketDisconnect),
            v.websocket_connect("/api/live/" + room["code"]),
        ):
            self.fail("Анонимный WebSocket подключился")
        self.assertEqual(
            v.post("/api/account/register", json=self.original).status_code, 401
        )
        self.assertEqual(v.get(base, headers={"x-host": "account"}).status_code, 401)
        self.assertNotIn("standings", v.get(base + "/entry").json())
        self.assertFalse(m.get(base).json()["isHost"])
        self.assertEqual(
            m.post("/api/rooms", json={**setup, "game": 2}).status_code, 403
        )
        v.post(
            base + "/join", json=dict(name="Участник", key=uuid4().hex)
        ).raise_for_status()
        for op in ["start", "score", "finish"]:
            state = v.get(base).json()
            cmd = dict(
                id=uuid4().hex,
                action=op,
                revision=state["revision"],
                delta=1,
                entry=state["players"][0]["id"],
            )
            self.assertEqual(v.post(base + "/commands", json=cmd).status_code, 401)
            m.post(
                base + "/commands", headers={"x-host": "account"}, json=cmd
            ).raise_for_status()
        result = v.get(base).json()
        image = Path("frontend/public/quiz-media/mosaic.png").read_bytes()
        m.post("/api/account/avatar", content=image).raise_for_status()
        avatar = m.get("/api/account/avatar").content
        self.assertEqual(Image.open(BytesIO(avatar)).size, (256, 256))
        p = m.get("/api/account").json()
        m.post(
            "/api/account/profile",
            json=dict(
                name="Анна Соколова",
                email="new@example.test",
                current_password=self.original["password"],
                revision=p["revision"],
            ),
        ).raise_for_status()
        m.post(
            "/api/account/password",
            json=dict(
                current_password=self.original["password"], password="new-test-password"
            ),
        ).raise_for_status()
        copy = self.work / "backup"
        dest = self.work / "restored"
        transfer(storage.DATA, copy)
        transfer(copy, dest, True)
        storage.DATA = dest
        storage.initialize()
        self.assertEqual(m.get("/api/account").json()["name"], "Анна Соколова")
        self.assertEqual(m.get("/api/account/avatar").content, avatar)
        self.assertEqual(v.get(base).json()["events"], result["events"])
        self.assertEqual(v.get(base).json()["standings"], result["standings"])
        m.post("/api/account/logout", json={}).raise_for_status()
        m.post(
            "/api/account/login",
            json=dict(login="new@example.test", password="new-test-password"),
        ).raise_for_status()
        self.assertEqual(
            m.post("/api/library/rooms", json={}).json()[0]["code"], room["code"]
        )
        self.permissions(blocked=True).raise_for_status()
        self.assertIsNone(m.get("/api/account").json())
        self.permissions(blocked=False, is_admin=True).raise_for_status()
        m.post(
            "/api/account/login",
            json=dict(login="new@example.test", password="new-test-password"),
        ).raise_for_status()
        m.get("/api/admin/users").raise_for_status()
        self.assertEqual(
            a.post("/api/account/setup", json=self.original).status_code, 405
        )

    def test_history_is_private_for_two_organizers(self):
        self.permissions(games=[1]).raise_for_status()
        games = {}
        cups = {}
        for organizer in (self.admin, self.member):
            room = organizer.post("/api/rooms", json=dict(game=1, rounds=1)).json()
            code = room["code"]
            games[organizer] = code
            base = f"/api/rooms/{code}"
            for name in ("Ира", "Олег"):
                self.visitor.post(
                    base + "/join", json=dict(name=name, key=uuid4().hex)
                ).raise_for_status()
            headers = {"x-host": "account"}
            for action in ("start", "finish"):
                state = organizer.get(base, headers=headers).json()
                organizer.post(
                    base + "/commands",
                    headers=headers,
                    json=dict(
                        id=uuid4().hex, action=action, revision=state["revision"]
                    ),
                ).raise_for_status()
            tournament = organizer.post(
                "/api/tournaments",
                json=dict(
                    title="Вечер",
                    entries=[dict(name="Ира"), dict(name="Олег")],
                    fixtures=[dict(game=1, rounds=1)] * 2,
                ),
            )
            tournament.raise_for_status()
            cups[organizer] = tournament.json()["id"]
        for organizer, other in ((self.admin, self.member), (self.member, self.admin)):
            self.assertEqual(
                [r["code"] for r in organizer.get("/api/history").json()],
                [games[organizer]],
            )
            self.assertEqual(
                [
                    r["code"]
                    for r in organizer.post(
                        "/api/library/rooms", json={games[other]: "account"}
                    ).json()
                ],
                [games[organizer]],
            )
            self.assertEqual(
                organizer.get(f"/api/rooms/{games[other]}").status_code, 403
            )
            self.assertEqual(
                organizer.get(f"/api/rooms/{games[organizer]}").status_code, 200
            )
            self.assertEqual(
                [t["id"] for t in organizer.get("/api/tournaments").json()],
                [cups[organizer]],
            )
            self.assertEqual(
                organizer.get(f"/api/tournaments/{cups[other]}").status_code, 403
            )

    def test_backup_upload_and_corruption(self):
        sample = Path("frontend/public/quiz-media/pulse.wav").read_bytes()
        media = self.admin.post(
            "/api/media", headers={"content-type": "audio/wav"}, content=sample
        ).json()
        game = self.admin.get("/api/games/5?editing=true").json()
        game["cards"][0]["media"] = media
        self.assertEqual(self.admin.post("/api/games", json=game).status_code, 405)
        self.admin.post("/api/games?id=5&version=1", json=game).raise_for_status()
        copy = self.work / "backup"
        dst = self.work / "recovered"
        transfer(storage.DATA, copy)
        transfer(copy, dst, True)
        self.assertEqual((dst / media["url"].lstrip("/")).read_bytes(), sample)
        with self.assertRaises(ValueError):
            transfer(copy, dst, True)
        (copy / media["url"].lstrip("/")).write_bytes(b"changed")
        with self.assertRaises(ValueError):
            transfer(copy, self.work / "invalid", True)
        self.assertFalse((self.work / "invalid").exists())
