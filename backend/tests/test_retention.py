"""Records that can never be used again are removed, and nothing that still works is touched (manual Part IX, data retention)."""
import datetime as dt

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import accounts, cli, clock, models
from app.config import Settings
from app.database import make_engine
from tests.conftest import make_settings

NOW = dt.datetime(2026, 12, 18, 12, 0)


def add_session(s, user_id, name, *, last_seen, expires):
    s.add(models.UserSession(token_hash=name.ljust(64, "0"), user_id=user_id, csrf_token="c" * 64, created_at=last_seen, last_seen_at=last_seen, expires_at=expires))


def add_token(s, user_id, name, *, expires, used=None):
    s.add(models.EmailToken(token_hash=name.ljust(64, "0"), user_id=user_id, purpose="reset_password", created_at=NOW, expires_at=expires, used_at=used))


@pytest.fixture()
def one_user(session):
    row = models.User(email="u@example.org", password_hash="$argon2id$test", display_name="Ada Reader", display_name_key="adareader", created_at=NOW)
    session.add(row)
    session.commit()
    return row.user_id


def test_only_records_that_can_never_be_used_again_are_deleted(session, one_user, monkeypatch):
    monkeypatch.setattr(clock, "utcnow", lambda: NOW)
    day = dt.timedelta(days=1)
    add_session(session, one_user, "live", last_seen=NOW - day, expires=NOW + 10 * day)
    add_session(session, one_user, "ended", last_seen=NOW - 3 * day, expires=NOW - day)                 # past its end
    add_session(session, one_user, "idle", last_seen=NOW - 8 * day, expires=NOW + 5 * day)             # unused for more than seven days
    add_session(session, one_user, "almost", last_seen=NOW - 6 * day, expires=NOW + 5 * day)           # still inside both limits
    add_token(session, one_user, "fresh", expires=NOW + dt.timedelta(minutes=30))
    add_token(session, one_user, "stale", expires=NOW - dt.timedelta(minutes=1))
    add_token(session, one_user, "spent", expires=NOW + dt.timedelta(minutes=30), used=NOW - dt.timedelta(minutes=5))
    session.commit()

    removed = accounts.purge_expired(session, make_settings())
    assert removed == {"sessions": 2, "email_tokens": 2}
    assert {r.token_hash[:6] for r in session.scalars(select(models.UserSession))} == {"live00", "almost"}
    assert {r.token_hash[:5] for r in session.scalars(select(models.EmailToken))} == {"fresh"}
    assert accounts.purge_expired(session, make_settings()) == {"sessions": 0, "email_tokens": 0}      # and again changes nothing


def test_a_purge_never_signs_in_people_out(app, people, engine, monkeypatch):
    ada = people("Ada Reader")
    with Session(engine) as s:
        accounts.purge_expired(s, make_settings())
    assert ada.get("/api/auth/me").json()["user"]["display_name"] == "Ada Reader"


def test_the_command_line_does_it_and_says_what_it_removed(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("GA_DATABASE_URL", f"sqlite:///{tmp_path / 'retention.db'}")
    cli.main(["init-db"])
    with Session(make_engine(Settings().database_url)) as s:
        row = models.User(email="u@example.org", password_hash="x", display_name="Ada Reader", display_name_key="adareader", created_at=NOW)
        s.add(row)
        s.flush()
        add_session(s, row.user_id, "ended", last_seen=NOW - dt.timedelta(days=30), expires=NOW - dt.timedelta(days=16))
        add_token(s, row.user_id, "stale", expires=NOW - dt.timedelta(days=2))
        s.commit()
    cli.main(["purge-expired"])
    assert "Removed 1 finished session(s) and 1 spent or expired e-mail link(s)." in capsys.readouterr().out
