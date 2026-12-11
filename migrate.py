import sys

from sqlalchemy import Engine, inspect, text
from sqlalchemy.exc import OperationalError

from app.database import Base, engine
from app.models import User


def run_migration(target_engine: Engine = engine) -> list[str]:
    """Rename legacy login_test table if needed, create missing tables, and return columns of 'user'."""
    inspector = inspect(target_engine)
    existing_tables = set(inspector.get_table_names())

    if "login_test" in existing_tables and User.__tablename__ not in existing_tables:
        pk = inspector.get_pk_constraint("login_test")
        with target_engine.begin() as conn:
            conn.execute(text('ALTER TABLE login_test RENAME TO "user"'))
            if target_engine.dialect.name == "postgresql":
                if pk and pk.get("name") == "login_test_pkey":
                    conn.execute(
                        text('ALTER TABLE "user" RENAME CONSTRAINT login_test_pkey TO user_pkey')
                    )
                conn.execute(text("ALTER INDEX IF EXISTS ix_login_test_id RENAME TO ix_user_id"))
                conn.execute(
                    text("ALTER INDEX IF EXISTS ix_login_test_username RENAME TO ix_user_username")
                )
                conn.execute(text("ALTER SEQUENCE IF EXISTS login_test_id_seq RENAME TO user_id_seq"))

    Base.metadata.create_all(bind=target_engine)
    inspector = inspect(target_engine)
    return [col["name"] for col in inspector.get_columns(User.__tablename__)]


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
        f"Migration berhasil: tabel '{User.__tablename__}' siap dengan kolom: {columns}"
    )
