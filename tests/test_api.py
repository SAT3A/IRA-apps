import string
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models import LoginTest
from app.security import verify_password
from migrate import run_migration


@pytest.fixture()
def db_session_factory() -> Generator[sessionmaker[Session], None, None]:
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    Base.metadata.create_all(bind=test_engine)

    def override_get_db() -> Generator[Session, None, None]:
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        yield TestingSessionLocal
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(bind=test_engine)
        test_engine.dispose()


@pytest.fixture()
def client(db_session_factory: sessionmaker[Session]) -> TestClient:
    return TestClient(app)


def test_register_manual_hashes_password(
    client: TestClient, db_session_factory: sessionmaker[Session]
) -> None:
    raw_password = "MySecretPassword123"
    response = client.post(
        "/register",
        json={"username": "satria", "password": raw_password},
    )

    assert response.status_code == 201
    data = response.json()
    assert data["message"] == "Registrasi berhasil"
    assert isinstance(data["id"], int)
    assert data["username"] == "satria"
    assert "password" not in data

    with db_session_factory() as db:
        user = db.scalar(select(LoginTest).where(LoginTest.username == "satria"))
        assert user is not None
        assert user.password != raw_password
        assert verify_password(raw_password, user.password) is True


def test_register_manual_duplicate_username(client: TestClient) -> None:
    first = client.post("/register", json={"username": "budi", "password": "password123"})
    assert first.status_code == 201

    second = client.post("/register", json={"username": "budi", "password": "otherpassword"})
    assert second.status_code == 409
    assert second.json()["detail"] == "Username already exists"


def test_register_auto_password(
    client: TestClient, db_session_factory: sessionmaker[Session]
) -> None:
    response = client.post("/register/auto-password", json={"username": "auto_user"})

    assert response.status_code == 201
    data = response.json()
    assert data["message"] == "Registrasi berhasil"
    assert isinstance(data["id"], int)
    assert data["username"] == "auto_user"

    generated_password = data["generated_password"]
    assert len(generated_password) == 12
    assert any(c in string.ascii_uppercase for c in generated_password)
    assert any(c in string.ascii_lowercase for c in generated_password)
    assert any(c in string.digits for c in generated_password)
    assert any(c in "!@#$%&*_-" for c in generated_password)

    with db_session_factory() as db:
        user = db.scalar(select(LoginTest).where(LoginTest.username == "auto_user"))
        assert user is not None
        assert user.password != generated_password
        assert verify_password(generated_password, user.password) is True


def test_register_auto_password_duplicate_username(client: TestClient) -> None:
    first = client.post("/register/auto-password", json={"username": "citra"})
    assert first.status_code == 201

    second = client.post("/register/auto-password", json={"username": "citra"})
    assert second.status_code == 409
    assert second.json()["detail"] == "Username already exists"


def test_login_manual_and_auto_users(client: TestClient) -> None:
    manual_reg = client.post(
        "/register", json={"username": "manual_u", "password": "ManualPass99"}
    )
    assert manual_reg.status_code == 201
    manual_id = manual_reg.json()["id"]

    auto_reg = client.post("/register/auto-password", json={"username": "auto_u"})
    assert auto_reg.status_code == 201
    auto_id = auto_reg.json()["id"]
    auto_password = auto_reg.json()["generated_password"]

    login_manual = client.post(
        "/login", json={"username": "manual_u", "password": "ManualPass99"}
    )
    assert login_manual.status_code == 200
    assert login_manual.json() == {
        "message": "Login berhasil",
        "user": {"id": manual_id, "username": "manual_u"},
    }

    login_auto = client.post(
        "/login", json={"username": "auto_u", "password": auto_password}
    )
    assert login_auto.status_code == 200
    assert login_auto.json() == {
        "message": "Login berhasil",
        "user": {"id": auto_id, "username": "auto_u"},
    }


def test_login_invalid_credentials(client: TestClient) -> None:
    reg = client.post("/register", json={"username": "andi", "password": "CorrectPassword1"})
    assert reg.status_code == 201

    wrong_pw = client.post("/login", json={"username": "andi", "password": "WrongPassword"})
    assert wrong_pw.status_code == 401
    assert wrong_pw.json()["detail"] == "Invalid username or password"

    unknown_user = client.post(
        "/login", json={"username": "tidak_ada", "password": "CorrectPassword1"}
    )
    assert unknown_user.status_code == 401
    assert unknown_user.json()["detail"] == "Invalid username or password"


def test_root_redirects_to_docs(client: TestClient) -> None:
    res = client.get("/", follow_redirects=False)
    assert res.status_code == 307
    assert res.headers["location"] == "/docs"

    followed = client.get("/", follow_redirects=True)
    assert followed.status_code == 200
    assert followed.url.path == "/docs"


def test_swagger_docs_available(client: TestClient) -> None:
    docs_res = client.get("/docs")
    assert docs_res.status_code == 200

    openapi_res = client.get("/openapi.json")
    assert openapi_res.status_code == 200
    paths = openapi_res.json()["paths"]
    assert "/" not in paths
    assert "/login" in paths
    assert "/register" in paths
    assert "/register/auto-password" in paths


def test_run_migration_creates_login_test_table() -> None:
    fresh_engine = create_engine("sqlite://", poolclass=StaticPool)
    try:
        cols = run_migration(fresh_engine)
        assert cols == ["id", "username", "password"]

        # Verify idempotency on second run
        cols_second = run_migration(fresh_engine)
        assert cols_second == ["id", "username", "password"]
    finally:
        fresh_engine.dispose()
