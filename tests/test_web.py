from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.engine_service import engine_service
from app.main import app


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
def web_client(
    db_session_factory: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> Generator[TestClient, None, None]:
    engine_service.reset()
    monkeypatch.setenv("ENGINE_TRANSITION_SECONDS", "0")
    with TestClient(app) as client:
        yield client
    engine_service.reset()


def _create_user(client: TestClient, username: str = "satria", password: str = "SecretPass123") -> None:
    res = client.post("/register", json={"username": username, "password": password})
    assert res.status_code == 201


def test_unauthenticated_root_and_engine_redirect_to_login(web_client: TestClient) -> None:
    root_res = web_client.get("/", follow_redirects=False)
    assert root_res.status_code == 303
    assert root_res.headers["location"] == "/login"

    engine_res = web_client.get("/engine", follow_redirects=False)
    assert engine_res.status_code == 303
    assert engine_res.headers["location"] == "/login"


def test_login_page_renders_ira_form_without_demo_buttons(web_client: TestClient) -> None:
    res = web_client.get("/login")
    assert res.status_code == 200
    assert "Image Recognition Ajinomoto" in res.text
    assert 'name="username"' in res.text
    assert 'name="password"' in res.text
    assert "Demo accounts" not in res.text
    assert "Use Reviewer account" not in res.text
    assert "Use Admin account" not in res.text


def test_ui_login_rejects_invalid_credentials(web_client: TestClient) -> None:
    _create_user(web_client, "andi", "CorrectPass99")

    htmx_fail = web_client.post(
        "/ui/login",
        data={"username": "andi", "password": "WrongPassword"},
        headers={"HX-Request": "true"},
    )
    assert htmx_fail.status_code == 200
    assert "Invalid username or password." in htmx_fail.text
    assert "HX-Redirect" not in htmx_fail.headers

    form_fail = web_client.post(
        "/ui/login",
        data={"username": "andi", "password": "WrongPassword"},
        follow_redirects=False,
    )
    assert form_fail.status_code == 401
    assert "Invalid username or password." in form_fail.text

    still_logged_out = web_client.get("/engine", follow_redirects=False)
    assert still_logged_out.status_code == 303
    assert still_logged_out.headers["location"] == "/login"


def test_ui_login_success_and_authenticated_redirects(web_client: TestClient) -> None:
    _create_user(web_client, "satria", "ValidPass123")

    login_res = web_client.post(
        "/ui/login",
        data={"username": "satria", "password": "ValidPass123"},
        headers={"HX-Request": "true"},
    )
    assert login_res.status_code == 200
    assert login_res.headers["HX-Redirect"] == "/engine"

    root_res = web_client.get("/", follow_redirects=False)
    assert root_res.status_code == 303
    assert root_res.headers["location"] == "/engine"

    login_page_res = web_client.get("/login", follow_redirects=False)
    assert login_page_res.status_code == 303
    assert login_page_res.headers["location"] == "/engine"


def test_engine_page_and_toggle_on_off_and_logout(web_client: TestClient) -> None:
    _create_user(web_client, "arif", "AdminPass123")
    login_res = web_client.post(
        "/ui/login",
        data={"username": "arif", "password": "AdminPass123"},
        headers={"HX-Request": "true"},
    )
    assert login_res.headers["HX-Redirect"] == "/engine"

    engine_res = web_client.get("/engine")
    assert engine_res.status_code == 200
    assert "arif" in engine_res.text
    assert "Engine Stopped" in engine_res.text
    assert 'aria-checked="false"' in engine_res.text
    assert 'id="engine-loading-modal"' in engine_res.text

    turn_on = web_client.post(
        "/ui/engine/toggle",
        data={"target_state": "on"},
        headers={"HX-Request": "true"},
    )
    assert turn_on.status_code == 200
    assert "Engine Running" in turn_on.text
    assert 'aria-checked="true"' in turn_on.text
    assert "Turned ON" in turn_on.text
    assert "Triggered by arif" in turn_on.text
    assert "SageMaker engine is now ON." in turn_on.text

    turn_off = web_client.post(
        "/ui/engine/toggle",
        data={"target_state": "off"},
        headers={"HX-Request": "true"},
    )
    assert turn_off.status_code == 200
    assert "Engine Stopped" in turn_off.text
    assert 'aria-checked="false"' in turn_off.text
    assert "Turned OFF" in turn_off.text
    assert "SageMaker engine has been turned OFF." in turn_off.text

    logout_res = web_client.post("/ui/logout", headers={"HX-Request": "true"})
    assert logout_res.status_code == 200
    assert logout_res.headers["HX-Redirect"] == "/login"

    after_logout = web_client.get("/engine", follow_redirects=False)
    assert after_logout.status_code == 303
    assert after_logout.headers["location"] == "/login"


def test_unauthenticated_toggle_does_not_mutate_state(web_client: TestClient) -> None:
    htmx_res = web_client.post(
        "/ui/engine/toggle",
        data={"target_state": "on"},
        headers={"HX-Request": "true"},
    )
    assert htmx_res.status_code == 200
    assert htmx_res.headers["HX-Redirect"] == "/login"
    assert engine_service.get_state()["is_running"] is False

    regular_res = web_client.post(
        "/ui/engine/toggle",
        data={"target_state": "on"},
        follow_redirects=False,
    )
    assert regular_res.status_code == 303
    assert regular_res.headers["location"] == "/login"
    assert engine_service.get_state()["is_running"] is False


def test_static_assets_served(web_client: TestClient) -> None:
    for path in (
        "/static/css/ira.css",
        "/static/js/htmx.min.js",
        "/static/img/login-bg.webp",
        "/static/img/favicon.png",
        "/static/fonts/inter-var.woff2",
        "/static/fonts/manrope-var.woff2",
    ):
        res = web_client.get(path)
        assert res.status_code == 200, f"Expected 200 for {path}, got {res.status_code}"
        assert len(res.content) > 0
