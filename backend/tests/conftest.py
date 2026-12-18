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
