import os
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from secrets import token_urlsafe

os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")

os.environ["APP_ENV"] = "demo"
os.environ["PRIVACY_MODE"] = "synthetic"
os.environ.pop("PRIVACY_CONFIG", None)

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.user import AuthSession, User
from app.models.demo_import import DemoImportRun  # noqa: F401

test_engine = create_engine(
    "sqlite+pysqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestSessionLocal = sessionmaker(
    bind=test_engine,
    autoflush=False,
    expire_on_commit=False,
)


def override_get_db():
    db = TestSessionLocal()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def prepare_database():
    Base.metadata.drop_all(test_engine)
    Base.metadata.create_all(test_engine)
    yield
    Base.metadata.drop_all(test_engine)


@pytest.fixture
def db_session():
    with TestSessionLocal() as session:
        yield session


@pytest.fixture
def user_session(db_session):
    def create(email):
        token = token_urlsafe(32)
        user = User(email=email)
        db_session.add(user)
        db_session.flush()
        db_session.add(AuthSession(
            user_id=user.id,
            token_digest=sha256(token.encode()).hexdigest(),
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        ))
        db_session.commit()
        return user, {"Authorization": f"Bearer {token}"}

    return create


@pytest.fixture
def authenticated_user(client, user_session):
    user, headers = user_session("authenticated@example.com")
    client.headers.update(headers)
    yield user
    del client.headers["Authorization"]


@pytest.fixture
def valid_activity():
    return {
        "activityName": "Spacer",
        "date": "2025-03-08T14:30:00+01:00",
        "categories": ["Ruch", "Relaks"],
        "locationType": "outdoor",
        "companyType": "alone",
        "moodBefore": 2,
        "moodAfter": 4,
        "rating": 5,
        "emotions": ["spokój", "radość"],
        "likes": "Świeże powietrze",
        "dislikes": None,
        "notes": "Spacer w parku",
    }


@pytest.fixture(autouse=True)
def captured_account_mail(monkeypatch):
    from app.api.routes.auth import rate_storage
    from app.services import account_mail

    rate_storage.reset()
    messages = []
    monkeypatch.setattr(account_mail, "send_mail", lambda *message: messages.append(message))
    monkeypatch.setenv("MAIL_PROVIDER", "mailpit")
    monkeypatch.setenv("ACCOUNT_LINK_ORIGIN", "http://127.0.0.1:8000")
    yield messages
    rate_storage.reset()


@pytest.fixture
def register_verified(client, captured_account_mail):
    def register(credentials):
        previous = len(captured_account_mail)
        response = client.post("/auth/register", json=credentials)
        if response.status_code == 202 and len(captured_account_mail) > previous:
            token = captured_account_mail[-1][2].split("#")[1].splitlines()[0]
            assert client.post("/auth/email/action/verify", data={
                "token": token,
            }).status_code == 200
        return response

    return register


@pytest.fixture(autouse=True)
def session_recovery_key(monkeypatch):
    from cryptography.fernet import Fernet

    monkeypatch.setenv("AUTH_RECOVERY_KEY", Fernet.generate_key().decode())
