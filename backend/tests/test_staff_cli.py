"""Creating the first administrator and changing roles from the command line."""
import getpass

import pytest
from sqlalchemy.orm import Session

from app import cli
from app.config import Settings
from app.database import make_engine
from app.models import AuditLog, ModerationAction, User
from tests.conftest import PASSWORD


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("GA_DATABASE_URL", f"sqlite:///{tmp_path / 'staff.db'}")
    monkeypatch.delenv("GA_NEW_PASSWORD", raising=False)
    cli.main(["init-db"])
    return tmp_path


def run(*argv):
    cli.main(list(argv))


def db():
    return Session(make_engine(Settings().database_url))


def test_create_the_first_administrator_with_a_password_from_the_environment(env, monkeypatch, capsys):
    monkeypatch.setenv("GA_NEW_PASSWORD", PASSWORD)
    run("create-staff", "--email", "Owner@Example.org", "--name", "Site Admin")
    assert "Created admin 'Site Admin'" in capsys.readouterr().out
    with db() as s:
        user = s.query(User).one()
        assert user.role == "admin" and user.email == "owner@example.org" and user.email_verified_at is not None
        assert user.password_hash.startswith("$argon2id$") and PASSWORD not in user.password_hash
        entry = s.query(AuditLog).one()
        assert entry.actor == "cli" and "example.org" not in (entry.detail or "")
    run("staff-list")
    listing = capsys.readouterr().out
    assert "admin" in listing and "Site Admin" in listing and "example.org" not in listing


def test_the_password_is_prompted_for_when_not_in_the_environment(env, monkeypatch, capsys):
    answers = iter([PASSWORD, PASSWORD])
    monkeypatch.setattr(getpass, "getpass", lambda prompt="": next(answers))
    run("create-staff", "--email", "mod@example.org", "--name", "Kind Reviewer", "--role", "moderator")
    with db() as s:
        assert s.query(User).one().role == "moderator"
    answers = iter([PASSWORD, "something else entirely"])
    with pytest.raises(SystemExit, match="differ"):
        run("create-staff", "--email", "other@example.org", "--name", "Other Person")


@pytest.mark.parametrize("email,name,password,expect", [
    ("nonsense", "Site Admin", PASSWORD, "email_invalid"), ("a@example.org", "x", PASSWORD, "display_name_invalid"),
    ("a@example.org", "Site Admin", "short", "password_too_short"), ("a@example.org", "Site Admin", "passwordpassword", "password_common"),
])
def test_bad_input_stops_with_a_plain_message(env, monkeypatch, email, name, password, expect):
    monkeypatch.setenv("GA_NEW_PASSWORD", password)
    with pytest.raises(SystemExit, match=expect):
        run("create-staff", "--email", email, "--name", name)
    with db() as s:
        assert s.query(User).count() == 0


def test_duplicates_are_refused(env, monkeypatch):
    monkeypatch.setenv("GA_NEW_PASSWORD", PASSWORD)
    run("create-staff", "--email", "owner@example.org", "--name", "Site Admin")
    with pytest.raises(SystemExit, match="email_taken"):
        run("create-staff", "--email", "OWNER@example.org", "--name", "Another Name")
    with pytest.raises(SystemExit, match="display_name_taken"):
        run("create-staff", "--email", "second@example.org", "--name", "site-admin")


def test_set_role_logs_and_protects_the_last_administrator(env, monkeypatch):
    monkeypatch.setenv("GA_NEW_PASSWORD", PASSWORD)
    run("create-staff", "--email", "owner@example.org", "--name", "Site Admin")
    with pytest.raises(SystemExit, match="last_admin"):
        run("set-role", "--email", "owner@example.org", "user", "--reason", "Stepping down for a while")
    run("create-staff", "--email", "second@example.org", "--name", "Second Owner")
    run("set-role", "--email", "second@example.org", "moderator", "--reason", "Moving to community work")
    with pytest.raises(SystemExit, match="no_change"):
        run("set-role", "--email", "second@example.org", "moderator", "--reason", "Moving to community work")
    with pytest.raises(SystemExit, match="user_not_found"):
        run("set-role", "--email", "ghost@example.org", "user", "--reason", "No such person here")
    with pytest.raises(SystemExit, match="reason_required"):
        run("set-role", "--email", "second@example.org", "user", "--reason", "no")
    with db() as s:
        assert s.query(User).filter_by(email="second@example.org").one().role == "moderator"
        assert s.query(ModerationAction).one().moderator_id is None
        assert [a.action for a in s.query(AuditLog).order_by(AuditLog.audit_id)] == ["user.create_staff", "user.create_staff", "user.role"]
