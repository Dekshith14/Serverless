from __future__ import annotations

import os
from pathlib import Path
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import declarative_base, sessionmaker

DEFAULT_DB_PATH = Path(__file__).resolve().parent / "serverless.db"
DEFAULT_DB_PATH.parent.mkdir(parents=True, exist_ok=True)


def get_database_url() -> str:
    url = os.getenv("DATABASE_URL") or os.getenv("SQLALCHEMY_DATABASE_URL")
    if not url:
        return f"sqlite:///{DEFAULT_DB_PATH.as_posix()}"
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql://", 1)
    return url


SQLALCHEMY_DATABASE_URL = get_database_url()
connect_args = {"check_same_thread": False} if SQLALCHEMY_DATABASE_URL.startswith("sqlite") else {}

engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args=connect_args,
    pool_pre_ping=True,
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def ensure_schema_columns(target_engine=engine) -> None:
    """
    Safely migrate an existing SQLite/Postgres database by adding any newly
    introduced columns if they are missing.
    """
    inspector = inspect(target_engine)
    tables = set(inspector.get_tables() if hasattr(inspector, "get_tables") else inspector.get_table_names())

    migrations = {
        "functions": [
            ("memory_limit_mb", "INTEGER DEFAULT 128"),
            ("cpu_quota", "FLOAT DEFAULT 0.5"),
            ("network_enabled", "BOOLEAN DEFAULT 0"),
            ("env_vars", "TEXT DEFAULT '{}'"),
            ("version", "INTEGER DEFAULT 1"),
            ("build_status", "VARCHAR DEFAULT 'ready'"),
            ("build_log", "TEXT DEFAULT ''"),
            ("created_at", "FLOAT"),
            ("updated_at", "FLOAT"),
        ],
        "executions": [
            ("version", "INTEGER DEFAULT 1"),
            ("init_time_ms", "FLOAT DEFAULT 0.0"),
            ("exec_duration_ms", "FLOAT DEFAULT 0.0"),
            ("is_cold_start", "BOOLEAN DEFAULT 0"),
            ("stdout", "TEXT DEFAULT ''"),
            ("stderr", "TEXT DEFAULT ''"),
            ("memory_peak_mb", "FLOAT"),
            ("request_payload", "TEXT"),
            ("response_payload", "TEXT"),
        ],
    }

    with target_engine.begin() as conn:
        for table_name, cols in migrations.items():
            if table_name not in tables:
                continue
            existing = {c["name"] for c in inspector.get_columns(table_name)}
            for col_name, col_def in cols:
                if col_name not in existing:
                    conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_def}"))


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
