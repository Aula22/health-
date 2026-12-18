import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app import models  # noqa: F401
from app.config import Settings
from app.database import Base, make_engine
from app.main import create_app
from app.seed import seed_reference_data

# Set GA_TEST_DATABASE_URL to run the same suite against MySQL/MariaDB.
TEST_DB_URL = os.environ.get("GA_TEST_DATABASE_URL", "sqlite://")


@pytest.fixture()
def engine():
    engine = make_engine(TEST_DB_URL)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield engine
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture()
def session(engine):
    with Session(engine) as s:
        yield s


@pytest.fixture()
def seeded(engine, session):
    seed_reference_data(session)
    return session


@pytest.fixture()
def client(engine, seeded):
    app = create_app(Settings(serve_frontend=True), engine=engine)
    with TestClient(app) as c:
        yield c


# ---------------------------------------------------------------------------------------- community / accounts
PASSWORD = "Violet-Harbor-Lantern-42"
LOOSE_LIMITS = dict(
    registrations_per_hour_per_client=10_000, logins_per_10min_per_client=10_000, posts_per_hour_per_user=10_000,
    comments_per_hour_per_user=10_000, reactions_per_hour_per_user=10_000, content_reports_per_hour_per_user=10_000,
    privacy_requests_per_day_per_client=10_000,
)


def make_settings(**overrides) -> Settings:
    """Settings for fast tests: cheap password hashing, no mail, rate limits that do not get in the way."""
    values = dict(serve_frontend=False, insecure_fast_password_hash=True, **LOOSE_LIMITS)
    values.update(overrides)
    return Settings(**values)


class Person:
    """One visitor with their own cookie jar, talking to the app the way a browser would."""

    def __init__(self, app, name: str, email: str | None = None, password: str = PASSWORD):
        self.client = TestClient(app, base_url="http://testserver")
        self.name, self.password = name, password
        self.email = email or f"{name.lower().replace(' ', '.')}@example.org"
        self.csrf: str | None = None
        self.user_id: int | None = None

    def call(self, method: str, path: str, json=None, headers=None, **kwargs):
        sent = {"X-CSRF-Token": self.csrf} if self.csrf else {}
        sent.update(headers or {})
        return self.client.request(method, path, json=json, headers=sent, **kwargs)

    def get(self, path, **kw):
        return self.call("GET", path, **kw)

    def post(self, path, json=None, **kw):
        return self.call("POST", path, json=json if json is not None else {}, **kw)

    def put(self, path, json=None, **kw):
        return self.call("PUT", path, json=json if json is not None else {}, **kw)

    def delete(self, path, **kw):
        return self.call("DELETE", path, **kw)

    def register(self):
        r = self.client.post("/api/auth/register", json={"email": self.email, "password": self.password,
                                                         "display_name": self.name, "accept_terms": True})
        assert r.status_code == 201, r.text
        body = r.json()
        self.csrf = body["csrf_token"]
        return r

    def login(self):
        r = self.client.post("/api/auth/login", json={"email": self.email, "password": self.password})
        if r.status_code == 200:
            self.csrf = r.json()["csrf_token"]
        return r

    def new_post(self, title="A question about clean water", content="How do rural clinics keep supplies safe from contamination?",
                 category="global_healthcare", **extra):
        return self.post("/api/community/posts", {"title": title, "content": content, "category": category, **extra})


@pytest.fixture()
def app(engine, seeded):
    return create_app(make_settings(), engine=engine)


@pytest.fixture()
def people(app, engine):
    """people("Ada Reader", role="moderator") -> a registered (and, if asked, promoted) person."""
    made: list[Person] = []

    def make(name: str, role: str = "user", **kwargs) -> Person:
        person = Person(app, name, **kwargs)
        person.register()
        with Session(engine) as s:
            row = s.query(models.User).filter(models.User.display_name == name).one()
            person.user_id = row.user_id
            if role != "user":
                row.role = role
                s.commit()
        made.append(person)
        return person

    return make


@pytest.fixture()
def visitor(app):
    return Person(app, "Nobody Signedin")
