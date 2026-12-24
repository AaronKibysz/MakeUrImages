import os

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://makeurimages:makeurimages@localhost:5433/makeurimages")
os.environ.setdefault("JWT_SECRET", "test-secret-for-tests-0123456789abcdef")
os.environ.setdefault("R2_ACCOUNT_ID", "acct")
os.environ.setdefault("R2_ACCESS_KEY_ID", "ak")
os.environ.setdefault("R2_SECRET_ACCESS_KEY", "sk")
os.environ.setdefault("R2_BUCKET_NAME", "bucket")
os.environ.setdefault("R2_ENDPOINT_URL", "https://acct.r2.cloudflarestorage.com")

import pytest

from app.db.session import engine


@pytest.fixture(autouse=True)
async def _dispose_engine():
    yield
    await engine.dispose()
