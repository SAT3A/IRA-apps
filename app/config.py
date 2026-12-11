import os
import secrets
from dotenv import load_dotenv
from sqlalchemy.engine import URL

load_dotenv()

_FALLBACK_SESSION_SECRET = secrets.token_urlsafe(32)


def get_database_url() -> str | URL:
    """Build the SQLAlchemy PostgreSQL connection URL from environment variables."""
    database_url = os.getenv("DATABASE_URL", "").strip()
    if database_url:
        if database_url.startswith("postgres://"):
            return "postgresql+psycopg://" + database_url[len("postgres://"):]
        if database_url.startswith("postgresql://"):
            return "postgresql+psycopg://" + database_url[len("postgresql://"):]
        return database_url

    host = os.getenv("DB_HOST", "localhost").strip()
    port = int(os.getenv("DB_PORT", "5432").strip() or "5432")
    database = os.getenv("DB_NAME", "postgres").strip()
    username = os.getenv("DB_USER", "postgres").strip()
    password = os.getenv("DB_PASSWORD", "")
    sslmode = os.getenv("DB_SSLMODE", "prefer").strip()

    query = {"sslmode": sslmode} if sslmode else {}

    return URL.create(
        drivername="postgresql+psycopg",
        username=username,
        password=password,
        host=host,
        port=port,
        database=database,
        query=query,
    )


def get_session_secret() -> str:
    """Return the signing key for web session cookies."""
    return os.getenv("SESSION_SECRET", "").strip() or _FALLBACK_SESSION_SECRET


def get_session_https_only() -> bool:
    """Return whether session cookies require HTTPS."""
    return os.getenv("SESSION_HTTPS_ONLY", "false").strip().lower() == "true"


def get_engine_transition_seconds() -> float:
    """Return the simulated SageMaker engine transition delay in seconds."""
    raw = os.getenv("ENGINE_TRANSITION_SECONDS", "2.2").strip()
    try:
        value = float(raw)
    except ValueError:
        return 2.2
    return max(0.0, value)


def get_sagemaker_metadata() -> dict[str, str]:
    """Return display metadata for the configured SageMaker inference endpoint."""
    return {
        "endpoint_name": os.getenv("SAGEMAKER_ENDPOINT_NAME", "ira-sagemaker-inference-prod").strip()
        or "ira-sagemaker-inference-prod",
        "instance_type": os.getenv("SAGEMAKER_INSTANCE_TYPE", "ml.g4dn.xlarge").strip()
        or "ml.g4dn.xlarge",
        "region": os.getenv("AWS_REGION", "ap-southeast-1").strip() or "ap-southeast-1",
    }
