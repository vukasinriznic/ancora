"""
Shared test fixtures.

The database under test is chosen by the TEST_DATABASE_URL environment variable:
- unset  -> in-memory SQLite (fast, used for local runs)
- set    -> that URL, e.g. a Postgres service in CI

The same tests therefore run on both engines. SQLite needs PRAGMA foreign_keys=ON to
enforce ON DELETE CASCADE; Postgres enforces it natively.
"""
import os

# The app runs create_all at import time. Force a throwaway DB here so importing the app
# never touches the real database configured in backend/.env.
os.environ["DATABASE_URL"] = "sqlite://"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.routers.auth as auth_module
import app.routers.chats as chats_module
from app.core.security import create_access_token, hash_password
from app.database import Base, get_db
from app.main import app
from app.models.user import User

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL", "sqlite://")
_IS_SQLITE = TEST_DATABASE_URL.startswith("sqlite")


def _build_engine():
    if _IS_SQLITE:
        eng = create_engine(
            TEST_DATABASE_URL,
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,  # one shared in-memory connection
        )

        @event.listens_for(eng, "connect")
        def _enable_sqlite_fk(dbapi_conn, _record):
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.close()

        return eng
    return create_engine(TEST_DATABASE_URL, pool_pre_ping=True)


engine = _build_engine()
TestSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


@pytest.fixture(autouse=True)
def _db_schema():
    """Fresh schema per test (works the same on SQLite and Postgres)."""
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)


@pytest.fixture(autouse=True)
def _wire_app(monkeypatch):
    """Point the app at the test DB and stub the AI title generator."""
    def _override_get_db():
        db = TestSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    # The streaming route opens its own session via SessionLocal to persist the reply.
    monkeypatch.setattr(chats_module, "SessionLocal", TestSessionLocal)
    # Chat creation calls the AI for a title; keep tests offline and deterministic.
    monkeypatch.setattr(chats_module, "generate_title", lambda description: "Test title")
    yield
    app.dependency_overrides.clear()


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def captured_emails(monkeypatch):
    """Stub Brevo email sends; record (kind, to, token) so tests can read the token."""
    calls = []

    def _fake_verify(to_email, first_name, token, language="en"):
        calls.append(("verify", to_email, token))

    def _fake_reset(to_email, first_name, token, language="en"):
        calls.append(("reset", to_email, token))

    monkeypatch.setattr(auth_module, "send_verification_email", _fake_verify)
    monkeypatch.setattr(auth_module, "send_reset_email", _fake_reset)
    return calls


@pytest.fixture()
def session_factory():
    """Direct access to the test DB (for asserting cascade deletes, etc.)."""
    return TestSessionLocal


@pytest.fixture()
def make_user():
    """Factory that inserts a verified user and returns (user_id, auth headers)."""
    def _make(email="user@example.com", first_name="Ana"):
        with TestSessionLocal() as s:
            user = User(
                first_name=first_name,
                last_name="Test",
                email=email,
                hashed_password=hash_password("password123"),
                description="x" * 40,
                is_verified=True,
            )
            s.add(user)
            s.commit()
            s.refresh(user)
            user_id = user.id
        return user_id, {"Authorization": f"Bearer {create_access_token(user_id)}"}

    return _make


@pytest.fixture()
def set_stream(monkeypatch):
    """Replace the Gemini stream with a fixed list of chunks."""
    def _set(chunks):
        async def _gen(system_prompt, history):
            for chunk in chunks:
                yield chunk
        monkeypatch.setattr(chats_module, "stream_reply", _gen)
    return _set


@pytest.fixture()
def set_stream_raises(monkeypatch):
    """Make the Gemini stream raise (to exercise the error-sentinel path)."""
    def _set(exc):
        async def _gen(system_prompt, history):
            raise exc
            yield  # unreachable; keeps this an async generator
        monkeypatch.setattr(chats_module, "stream_reply", _gen)
    return _set
