from pathlib import Path

from fastapi import APIRouter, Depends, Form, HTTPException, Request, Response, status
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.database import get_db
from app.engine_service import engine_service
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
    """Render the SageMaker Engine control page for authenticated users."""
    user = _get_session_user(request)
    if user is None:
        return RedirectResponse(url="login", status_code=status.HTTP_303_SEE_OTHER)

    return templates.TemplateResponse(
        request=request,
        name="engine.html",
        context={
            "user": user,
            "initials": _user_initials(user["username"]),
            "engine": engine_service.get_state(),
            "toast_message": None,
            "toast_variant": "success",
        },
    )


@router.post("/ui/engine/toggle", response_class=HTMLResponse)
async def toggle_engine(
    request: Request,
    target_state: str = Form(...),
) -> Response:
    """Toggle the simulated SageMaker engine ON or OFF and return the updated partial."""
    user = _get_session_user(request)
    if user is None:
        if _is_htmx(request):
            return Response(
                status_code=status.HTTP_200_OK, headers={"HX-Redirect": "login"}
            )
        return RedirectResponse(url="../../login", status_code=status.HTTP_303_SEE_OTHER)

    normalized = target_state.strip().lower()
    if normalized not in {"on", "off"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="target_state must be 'on' or 'off'",
        )

    state = await engine_service.set_power(
        enabled=(normalized == "on"),
        actor=user["username"],
    )
    toast_message = (
        "SageMaker engine is now ON."
        if state["is_running"]
        else "SageMaker engine has been turned OFF."
    )
    toast_variant = "success" if state["is_running"] else "neutral"

    return templates.TemplateResponse(
        request=request,
        name="partials/engine_control.html",
        context={
            "engine": state,
            "toast_message": toast_message,
            "toast_variant": toast_variant,
        },
    )
