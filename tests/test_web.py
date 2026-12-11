from collections.abc import Generator
import re
from urllib.parse import urljoin

import pytest
from botocore.exceptions import ClientError, ReadTimeoutError
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.engine_service import engine_service
from app.main import app


class FakeSageMaker:
    def __init__(self) -> None:
        self.status = "Stopped"
        self.start_calls = 0

    def describe_notebook_instance(self, *, NotebookInstanceName: str) -> dict:
        assert NotebookInstanceName == "lab-notebook"
        return {"NotebookInstanceStatus": self.status, "InstanceType": "ml.t3.medium"}

    def start_notebook_instance(self, *, NotebookInstanceName: str) -> None:
        assert NotebookInstanceName == "lab-notebook"
        self.start_calls += 1
        self.status = "Pending"


@pytest.fixture()
def fake_sagemaker(monkeypatch: pytest.MonkeyPatch) -> FakeSageMaker:
    client = FakeSageMaker()
    monkeypatch.setenv("IRA_NOTEBOOK", "lab-notebook")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "ap-southeast-3")
    monkeypatch.setattr(engine_service, "_client", lambda _region: client)
    return client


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
    db_session_factory: sessionmaker[Session], fake_sagemaker: FakeSageMaker
) -> Generator[TestClient, None, None]:
    with TestClient(app) as client:
        yield client


def _create_user(client: TestClient, username: str = "satria", password: str = "SecretPass123") -> None:
    res = client.post("/register", json={"username": username, "password": password})
    assert res.status_code == 201


def test_unauthenticated_root_and_engine_redirect_to_login(web_client: TestClient) -> None:
    root_res = web_client.get("/", follow_redirects=False)
    assert root_res.status_code == 303
    assert urljoin(str(root_res.request.url), root_res.headers["location"]) == "http://testserver/login"

    engine_res = web_client.get("/engine", follow_redirects=False)
    assert engine_res.status_code == 303
    assert urljoin(str(engine_res.request.url), engine_res.headers["location"]) == "http://testserver/login"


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
    assert urljoin(str(still_logged_out.request.url), still_logged_out.headers["location"]) == "http://testserver/login"


def test_ui_login_success_and_authenticated_redirects(web_client: TestClient) -> None:
    _create_user(web_client, "satria", "ValidPass123")

    login_res = web_client.post(
        "/ui/login",
        data={"username": "satria", "password": "ValidPass123"},
        headers={"HX-Request": "true"},
    )
    assert login_res.status_code == 200
    assert urljoin("http://testserver/login", login_res.headers["HX-Redirect"]) == "http://testserver/engine"

    root_res = web_client.get("/", follow_redirects=False)
    assert root_res.status_code == 303
    assert urljoin(str(root_res.request.url), root_res.headers["location"]) == "http://testserver/engine"

    login_page_res = web_client.get("/login", follow_redirects=False)
    assert login_page_res.status_code == 303
    assert urljoin(str(login_page_res.request.url), login_page_res.headers["location"]) == "http://testserver/engine"


def test_engine_page_start_refresh_and_logout(
    web_client: TestClient, fake_sagemaker: FakeSageMaker
) -> None:
    _create_user(web_client, "arif", "AdminPass123")
    login_res = web_client.post(
        "/ui/login",
        data={"username": "arif", "password": "AdminPass123"},
        headers={"HX-Request": "true"},
    )
    assert urljoin("http://testserver/login", login_res.headers["HX-Redirect"]) == "http://testserver/engine"

    engine_res = web_client.get("/engine")
    assert engine_res.status_code == 200
    assert "arif" in engine_res.text
    assert "Stopped" in engine_res.text
    assert "lab-notebook" in engine_res.text
    assert "ap-southeast-3" in engine_res.text
    assert "every 15s" in engine_res.text
    token = re.search(r'name="csrf_token" value="([^"]+)"', engine_res.text)
    assert token is not None

    turn_on = web_client.post(
        "/ui/engine/start",
        data={"csrf_token": token.group(1)},
        headers={"HX-Request": "true"},
    )
    assert turn_on.status_code == 200
    assert "Permintaan start diterima" in turn_on.text
    assert "Start requested" in turn_on.text
    assert fake_sagemaker.start_calls == 1

    refreshed = web_client.get("/ui/engine/status", headers={"HX-Request": "true"})
    assert "Pending" in refreshed.text
    assert "disabled" in refreshed.text
    repeat = web_client.post("/ui/engine/start", data={"csrf_token": token.group(1)})
    assert "tidak ada permintaan start baru" in repeat.text
    assert fake_sagemaker.start_calls == 1
    fake_sagemaker.status = "InService"
    assert "InService" in web_client.get("/ui/engine/status").text

    logout_res = web_client.post("/ui/logout", headers={"HX-Request": "true"})
    assert logout_res.status_code == 200
    assert urljoin("http://testserver/engine", logout_res.headers["HX-Redirect"]) == "http://testserver/login"

    after_logout = web_client.get("/engine", follow_redirects=False)
    assert after_logout.status_code == 303
    assert urljoin(str(after_logout.request.url), after_logout.headers["location"]) == "http://testserver/login"


def test_unauthenticated_start_does_not_call_aws(
    web_client: TestClient, fake_sagemaker: FakeSageMaker
) -> None:
    htmx_res = web_client.post(
        "/ui/engine/start",
        headers={"HX-Request": "true"},
    )
    assert htmx_res.status_code == 200
    assert urljoin("http://testserver/engine", htmx_res.headers["HX-Redirect"]) == "http://testserver/login"
    assert fake_sagemaker.start_calls == 0

    regular_res = web_client.post(
        "/ui/engine/start",
        follow_redirects=False,
    )
    assert regular_res.status_code == 303
    assert urljoin(str(regular_res.request.url), regular_res.headers["location"]) == "http://testserver/login"
    assert fake_sagemaker.start_calls == 0
    status_res = web_client.get("/ui/engine/status", headers={"HX-Request": "true"})
    assert urljoin("http://testserver/engine", status_res.headers["HX-Redirect"]) == "http://testserver/login"


def test_start_requires_csrf(web_client: TestClient, fake_sagemaker: FakeSageMaker) -> None:
    _create_user(web_client)
    web_client.post("/ui/login", data={"username": "satria", "password": "SecretPass123"})
    web_client.get("/engine")
    response = web_client.post("/ui/engine/start", data={"csrf_token": "invalid"})
    assert response.status_code == 403
    response = web_client.post("/ui/engine/start", data={"csrf_token": "tidak-valid-😃"})
    assert response.status_code == 403
    assert fake_sagemaker.start_calls == 0


def test_aws_access_denied_is_shown_without_enabling_start(
    web_client: TestClient, fake_sagemaker: FakeSageMaker, monkeypatch: pytest.MonkeyPatch
) -> None:
    _create_user(web_client)
    web_client.post("/ui/login", data={"username": "satria", "password": "SecretPass123"})

    def denied(**_kwargs):
        raise ClientError({"Error": {"Code": "AccessDeniedException", "Message": "private"}}, "Describe")

    monkeypatch.setattr(fake_sagemaker, "describe_notebook_instance", denied)
    response = web_client.get("/engine")
    assert "Akses SageMaker ditolak" in response.text
    assert "private" not in response.text
    assert 'name="csrf_token"' not in response.text
    assert fake_sagemaker.start_calls == 0


def test_start_timeout_is_not_reported_as_success(
    web_client: TestClient, fake_sagemaker: FakeSageMaker, monkeypatch: pytest.MonkeyPatch
) -> None:
    _create_user(web_client)
    web_client.post("/ui/login", data={"username": "satria", "password": "SecretPass123"})
    response = web_client.get("/engine")
    token = re.search(r'name="csrf_token" value="([^"]+)"', response.text)
    assert token is not None

    def timed_out(**_kwargs):
        raise ReadTimeoutError(endpoint_url="https://example.invalid", error="timeout")

    monkeypatch.setattr(fake_sagemaker, "start_notebook_instance", timed_out)
    response = web_client.post("/ui/engine/start", data={"csrf_token": token.group(1)})
    assert "Hasil permintaan start tidak diketahui" in response.text
    assert "Permintaan start diterima" not in response.text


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
