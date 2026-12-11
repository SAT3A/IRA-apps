from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware

from app.config import get_session_https_only, get_session_secret
from app.database import get_db
from app.models import User
from app.schemas import (
    AutoRegisterRequest,
    AutoRegisterResponse,
    LoginRequest,
    LoginResponse,
    RegisterRequest,
    RegisterResponse,
    UserInfo,
)
from app.security import generate_password, hash_password, verify_password
from app.web import router as web_router

app = FastAPI(
    title="Login Test API",
    description="Backend service untuk login & registrasi (manual & auto-generated password)",
    version="1.0.0",
    docs_url=None,
    servers=[{"url": "."}],
)

app.add_middleware(
    SessionMiddleware,
    secret_key=get_session_secret(),
    same_site="lax",
    https_only=get_session_https_only(),
    max_age=86400,
)

_STATIC_DIR = Path(__file__).resolve().parent / "static"
app.mount("/static", StaticFiles(directory=str(_STATIC_DIR)), name="static")
app.include_router(web_router)


@app.get("/docs", include_in_schema=False)
def swagger_docs():
    return get_swagger_ui_html(openapi_url="openapi.json", title=f"{app.title} - Swagger UI")


@app.exception_handler(OperationalError)
def handle_database_operational_error(_request: Request, _exc: OperationalError) -> JSONResponse:
    """Return a clean 503 response when the PostgreSQL database is unreachable or misconfigured."""
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={
            "detail": (
                "Database connection unavailable. "
                "Please verify your .env credentials and AWS EC2 PostgreSQL connectivity."
            )
        },
    )


def _create_user(db: Session, username: str, raw_password: str) -> User:
    """Create and persist a new User with a hashed password."""
    existing = db.scalar(select(User).where(User.username == username))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Username already exists",
        )

    new_user = User(
        username=username,
        password=hash_password(raw_password),
    )
    db.add(new_user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Username already exists",
        ) from exc

    db.refresh(new_user)
    return new_user


@app.post(
    "/login",
    response_model=LoginResponse,
    status_code=status.HTTP_200_OK,
    summary="Login user",
)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> LoginResponse:
    """Authenticate an existing user by verifying the bcrypt password hash."""
    user = db.scalar(select(User).where(User.username == payload.username))
    if user is None or not verify_password(payload.password, user.password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
        )

    return LoginResponse(
        message="Login berhasil",
        user=UserInfo(id=user.id, username=user.username),
    )


@app.post(
    "/register",
    response_model=RegisterResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Registrasi user (password manual)",
)
def register(payload: RegisterRequest, db: Session = Depends(get_db)) -> RegisterResponse:
    """Register a new user with a user-provided password (stored hashed)."""
    new_user = _create_user(db, payload.username, payload.password)
    return RegisterResponse(
        message="Registrasi berhasil",
        id=new_user.id,
        username=new_user.username,
    )


@app.post(
    "/register/auto-password",
    response_model=AutoRegisterResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Registrasi user (auto-generate password)",
)
def register_auto_password(
    payload: AutoRegisterRequest, db: Session = Depends(get_db)
) -> AutoRegisterResponse:
    """Register a new user with an auto-generated password, returning plaintext once and storing the hash."""
    raw_password = generate_password(12)
    new_user = _create_user(db, payload.username, raw_password)
    return AutoRegisterResponse(
        message="Registrasi berhasil",
        id=new_user.id,
        username=new_user.username,
        generated_password=raw_password,
    )
