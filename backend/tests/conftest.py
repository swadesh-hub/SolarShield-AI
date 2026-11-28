import os, sys, tempfile, pathlib
tmp = pathlib.Path(tempfile.mkdtemp())
os.environ["DATABASE_URL"] = f"sqlite:///{(tmp / 't.db').as_posix()}"
os.environ["MODEL_DIR"] = str(tmp / "models")
os.environ["WEATHER_ENABLED"] = "0"
os.environ["DATA_SOURCE"] = "sim"
os.environ["ANTHROPIC_API_KEY"] = ""
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="session")
def client():
    from app.main import app
    with TestClient(app) as c:      # startup seeds DB + trains models
        yield c


def login(client, email, pw):
    r = client.post("/auth/login", json={"email": email, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["access_token"]}


@pytest.fixture(scope="session")
def admin(client): return login(client, "admin@solarshield.ai", "admin123")
@pytest.fixture(scope="session")
def operator(client): return login(client, "operator@solarshield.ai", "operator123")
@pytest.fixture(scope="session")
def maint(client): return login(client, "maintenance@solarshield.ai", "maint123")
@pytest.fixture(scope="session")
def manager(client): return login(client, "manager@solarshield.ai", "manager123")
@pytest.fixture(scope="session")
def owner(client): return login(client, "owner@solarshield.ai", "owner123")
