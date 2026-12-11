import os
from dotenv import load_dotenv
from sqlalchemy.engine import URL

load_dotenv()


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
