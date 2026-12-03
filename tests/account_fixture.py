from fastapi.testclient import TestClient
from backend.main import app


def local_client():
    return TestClient(app, base_url="http://localhost", client=("127.0.0.1", 50000))


def setup_admin(client):
    from backend.accounts import Registration, create_account
    from backend.storage import connection

    data = Registration(
        name="Администратор",
        email="admin@example.test",
        password="testing-admin-password",
    )
    with connection(True) as db:
        create_account(db, data, is_admin=True)
    client.post(
        "/api/account/login", json=dict(login=data.email, password=data.password)
    ).raise_for_status()
