import sys

from sqlalchemy import Engine, inspect
from sqlalchemy.exc import OperationalError

from app.database import Base, engine
from app.models import LoginTest


def run_migration(target_engine: Engine = engine) -> list[str]:
    """Create missing tables in target_engine and return columns of login_test."""
    Base.metadata.create_all(bind=target_engine)
    inspector = inspect(target_engine)
    return [col["name"] for col in inspector.get_columns(LoginTest.__tablename__)]


if __name__ == "__main__":
    url = engine.url
    try:
        columns = run_migration()
    except OperationalError as exc:
        print(
            f"Migration gagal: tidak bisa terhubung ke {url.host}:{url.port}/{url.database}.\n"
            f"Detail: {exc.orig}"
        )
        sys.exit(1)

    print(
        f"Migration berhasil: tabel '{LoginTest.__tablename__}' siap dengan kolom: {columns}"
    )
