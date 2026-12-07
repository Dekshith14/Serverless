from __future__ import annotations

import os
import tempfile
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# Point initial engine to a temp file so module import never touches dev serverless.db
_INIT_DB = Path(tempfile.gettempdir()) / "serverless_test_init.db"
os.environ["DATABASE_URL"] = f"sqlite:///{_INIT_DB.as_posix()}"

import backend.app as app_module  # noqa: E402
import backend.db.database as db_module  # noqa: E402


@pytest.fixture()
def client(tmp_path):
    db_file = tmp_path / "test.db"
    test_engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False},
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)

    orig_db_engine = db_module.engine
    orig_db_session = db_module.SessionLocal
    orig_app_engine = app_module.engine
    orig_app_session = app_module.SessionLocal

    db_module.engine = test_engine
    db_module.SessionLocal = TestingSessionLocal
    app_module.engine = test_engine
    app_module.SessionLocal = TestingSessionLocal

    db_module.Base.metadata.create_all(bind=test_engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app_module.app.dependency_overrides[db_module.get_db] = override_get_db
    with TestClient(app_module.app) as test_client:
        yield test_client

    app_module.app.dependency_overrides.clear()
    test_engine.dispose()

    db_module.engine = orig_db_engine
    db_module.SessionLocal = orig_db_session
    app_module.engine = orig_app_engine
    app_module.SessionLocal = orig_app_session
