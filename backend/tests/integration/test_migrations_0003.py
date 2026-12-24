"""Tests de integracion para la migracion Alembic 0003 (T-006)."""

import os
import sqlite3
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[2]
REQUIRED_TABLES = {
    "generation_jobs",
    "generation_results",
    "saved_results",
    "editable_projects",
    "publication_intents",
    "library_assets",
}


def test_alembic_upgrade_head_creates_t006_tables():
    db_path = Path(tempfile.gettempdir()) / f"makeurimages_test_{uuid.uuid4().hex}.db"
    if db_path.exists():
        db_path.unlink()

    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite+aiosqlite:///{db_path.as_posix()}"
    env["JWT_SECRET"] = "test-secret-key-at-least-32-characters-long"

    try:
        result = subprocess.run(
            [sys.executable, "-m", "alembic", "-c", "alembic.ini", "upgrade", "head"],
            cwd=str(BACKEND_DIR),
            env=env,
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, f"alembic failed:\nSTDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}"

        conn = sqlite3.connect(str(db_path))
        try:
            tables = {row[0] for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )}
        finally:
            conn.close()

        assert REQUIRED_TABLES.issubset(tables), f"Tablas faltantes: {REQUIRED_TABLES - tables}"
    finally:
        for suffix in ("", "-wal", "-shm", "-journal"):
            p = Path(str(db_path) + suffix)
            if p.exists():
                p.unlink()