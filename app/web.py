from pathlib import Path
import secrets

from fastapi import APIRouter, Depends, Form, HTTPException, Request, Response, status
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.database import get_db
from app.engine_service import NotebookServiceError, engine_service
from app.models import User
from app.security import verify_password

_TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
templates = Jinja2Templates(directory=str(_TEMPLATES_DIR))

router = APIRouter(include_in_schema=False)


def _get_session_user(request: Request) -> dict | None:
    """Return the authenticated user dict from the session, if present."""
    user = request.session.get("user")
    if isinstance(user, dict) and user.get("username"):
        return user
    return None


def _user_initials(username: str) -> str:
    """Build a 1-2 character uppercase avatar monogram from username."""
    alnum = "".join(ch for ch in username if ch.isalnum())
    return (alnum[:2] or "U").upper()


def _is_htmx(request: Request) -> bool:
    """Return True when the request originates from HTMX."""
    return request.headers.get("HX-Request") == "true"


def _login_error_response(
    request: Request, message: str, username: str = ""
) -> HTMLResponse:
    """Return either an HTMX alert partial or the full login page with an error."""
    if _is_htmx(request):
        return templates.TemplateResponse(
            request=request,
            name="partials/login_error.html",
            context={"error": message},
            status_code=status.HTTP_200_OK,
        )
    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={"error": message, "username": username},
        status_code=status.HTTP_401_UNAUTHORIZED,
    )


@router.get("/")
def index(request: Request) -> RedirectResponse:
    """Redirect root requests to the engine dashboard when signed in, else login."""
    target = "engine" if _get_session_user(request) else "login"
    return RedirectResponse(url=target, status_code=status.HTTP_303_SEE_OTHER)


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request) -> Response:
    """Render the IRA login page or redirect to /engine if already authenticated."""
    if _get_session_user(request):
        return RedirectResponse(url="engine", status_code=status.HTTP_303_SEE_OTHER)
    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={"error": None, "username": ""},
    )


@router.post("/ui/login")
def ui_login(
    request: Request,
    username: str = Form(""),
    password: str = Form(""),
    db: Session = Depends(get_db),
) -> Response:
    """Authenticate a web UI user against the user table and set a signed session."""
    cleaned_username = username.strip()
    if not cleaned_username or not password:
        return _login_error_response(
            request,
            "Username dan password wajib diisi.",
            cleaned_username,
        )

    try:
        user = db.scalar(select(User).where(User.username == cleaned_username))
    except OperationalError:
        return _login_error_response(
            request,
            "Database connection unavailable. Please verify your .env credentials and PostgreSQL connectivity.",
            cleaned_username,
        )

    if user is None or not verify_password(password, user.password):
        return _login_error_response(
            request,
            "Invalid username or password.",
            cleaned_username,
        )

    request.session.clear()
    request.session["user"] = {"id": user.id, "username": user.username}
    if _is_htmx(request):
        return Response(status_code=status.HTTP_200_OK, headers={"HX-Redirect": "engine"})
    return RedirectResponse(url="../engine", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/ui/logout")
def ui_logout(request: Request) -> Response:
    """Clear the active web session and redirect back to the login page."""
    request.session.clear()
    if _is_htmx(request):
        return Response(status_code=status.HTTP_200_OK, headers={"HX-Redirect": "login"})
    return RedirectResponse(url="../login" if request.url.path.startswith("/ui/") else "login", status_code=status.HTTP_303_SEE_OTHER)


@router.get("/engine", response_class=HTMLResponse)
def engine_page(request: Request) -> Response:
    """Render the SageMaker notebook control page for authenticated users."""
    user = _get_session_user(request)
    if user is None:
        return RedirectResponse(url="login", status_code=status.HTTP_303_SEE_OTHER)

    context = _engine_context(request)
    context.update({"user": user, "initials": _user_initials(user["username"])})
    return templates.TemplateResponse(
        request=request,
        name="engine.html",
        context=context,
    )


def _engine_context(request: Request) -> dict:
    token = request.session.get("csrf_token")
    if not isinstance(token, str) or not token:
        token = secrets.token_urlsafe(32)
        request.session["csrf_token"] = token
    try:
        state = engine_service.get_state()
        error = None
    except NotebookServiceError as exc:
        state = None
        error = str(exc)
    return {"engine": state, "error": error, "message": None, "csrf_token": token}


def _login_redirect(request: Request) -> Response:
    if _is_htmx(request):
        return Response(status_code=status.HTTP_200_OK, headers={"HX-Redirect": "login"})
    return RedirectResponse(url="../../login", status_code=status.HTTP_303_SEE_OTHER)


@router.get("/ui/engine/status", response_class=HTMLResponse)
def engine_status(request: Request) -> Response:
    """Refresh status from AWS without changing the notebook."""
    if _get_session_user(request) is None:
        return _login_redirect(request)
    return templates.TemplateResponse(
        request=request,
        name="partials/engine_control.html",
        context=_engine_context(request),
    )


@router.post("/ui/engine/start", response_class=HTMLResponse)
def start_engine(request: Request, csrf_token: str = Form("")) -> Response:
    """Request notebook startup for a logged-in user with a valid CSRF token."""
    if _get_session_user(request) is None:
        return _login_redirect(request)

    expected_token = request.session.get("csrf_token")
    if (
        not isinstance(expected_token, str)
        or not expected_token
        or not secrets.compare_digest(expected_token.encode(), csrf_token.encode())
    ):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid CSRF token")

    try:
        state, started = engine_service.start()
        error = None
        message = (
            "Permintaan start diterima. Menunggu status terbaru dari AWS."
            if started
            else "Notebook tidak dalam status Stopped; tidak ada permintaan start baru."
        )
    except NotebookServiceError as exc:
        state = None
        error = str(exc)
        message = None

    return templates.TemplateResponse(
        request=request,
        name="partials/engine_control.html",
        context={
            "engine": state,
            "error": error,
            "message": message,
            "csrf_token": expected_token,
        },
    )
