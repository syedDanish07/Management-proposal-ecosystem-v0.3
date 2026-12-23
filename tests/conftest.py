"""Shared test fixtures: reset the database before each test for isolation."""
import os
import tempfile
from pathlib import Path

TMP_DB = Path(tempfile.gettempdir()) / "mpe_test_shared.db"
os.environ["MPE_DB_PATH"] = str(TMP_DB)
os.environ["SEED_DEMO_DATA"] = "true"

import pytest  # noqa: E402
from app.config import settings  # noqa: E402
from app.database import init_db, get_db  # noqa: E402
from app.services.bootstrap import seed_all  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_db():
    # point settings at the shared temp DB and rebuild it before each test
    settings.DB_PATH = TMP_DB
    if TMP_DB.exists():
        TMP_DB.unlink()
    conn = init_db()
    seed_all(conn)
    conn.close()
    yield
