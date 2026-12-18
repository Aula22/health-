"""The website's database user needs only to read and write rows (manual Part XIII, "least privilege").

On MariaDB/MySQL this test creates a throw-away database and two users: an owner that builds the tables (what `init-db` or a migration
does) and an application user that is granted only SELECT, INSERT, UPDATE and DELETE. Then the whole account, community, moderation,
privacy and administration journey runs as that application user. If any of it needed to create, alter or drop a table, or to grant
anything, the database would refuse it and this test would fail, so the recommended grants in docs/SECURITY.md are proven, not guessed.

It runs only when GA_TEST_ROOT_DATABASE_URL names an account that may create databases and users, for example
    mysql+pymysql://root@localhost/?unix_socket=/var/run/mysqld/mysqld.sock&charset=utf8mb4
"""
import os

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app import models
from app.config import Settings  # noqa: F401
from app.database import Base, make_engine
from app.main import create_app
from app.seed import seed_reference_data
from tests.conftest import PASSWORD, Person, make_settings
from tests.test_account_email import mailbox  # noqa: F401  (a real local SMTP server, as a fixture)

ROOT_URL = os.environ.get("GA_TEST_ROOT_DATABASE_URL")
pytestmark = pytest.mark.skipif(not ROOT_URL, reason="needs a MariaDB/MySQL administrator account (GA_TEST_ROOT_DATABASE_URL)")

DB, APP_USER, OWNER_USER, HOST = "global_awareness_priv", "ga_priv_app", "ga_priv_owner", "127.0.0.1"
APP_PW, OWNER_PW = "app-test-only-pw-1", "owner-test-only-pw-1"
GRANTS = "SELECT, INSERT, UPDATE, DELETE"


def _url(user, password, database=""):
    return f"mysql+pymysql://{user}:{password}@{HOST}:3306/{database}?charset=utf8mb4"


@pytest.fixture()
def databases():
    root = create_engine(ROOT_URL, isolation_level="AUTOCOMMIT")
    with root.connect() as c:
        for statement in (f"DROP DATABASE IF EXISTS {DB}", f"CREATE DATABASE {DB} CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci",
                          f"DROP USER IF EXISTS '{APP_USER}'@'{HOST}'", f"DROP USER IF EXISTS '{OWNER_USER}'@'{HOST}'",
                          f"CREATE USER '{APP_USER}'@'{HOST}' IDENTIFIED BY '{APP_PW}'",
                          f"CREATE USER '{OWNER_USER}'@'{HOST}' IDENTIFIED BY '{OWNER_PW}'",
                          f"GRANT ALL PRIVILEGES ON {DB}.* TO '{OWNER_USER}'@'{HOST}'",
                          f"GRANT {GRANTS} ON {DB}.* TO '{APP_USER}'@'{HOST}'"):
            c.execute(text(statement))
    owner = make_engine(_url(OWNER_USER, OWNER_PW, DB))
    Base.metadata.create_all(owner)
    with Session(owner) as s:
        seed_reference_data(s)
    application = make_engine(_url(APP_USER, APP_PW, DB))
    yield owner, application
    application.dispose()
    owner.dispose()
    with root.connect() as c:
        for statement in (f"DROP DATABASE IF EXISTS {DB}", f"DROP USER IF EXISTS '{APP_USER}'@'{HOST}'", f"DROP USER IF EXISTS '{OWNER_USER}'@'{HOST}'"):
            c.execute(text(statement))
    root.dispose()


def test_the_application_user_really_is_limited(databases):
    """Guards the test itself: if this user could change the schema, the journey below would prove nothing."""
    _, application = databases
    forbidden = ["CREATE TABLE sneaky (id INT)", "ALTER TABLE users ADD COLUMN sneaky INT", "DROP TABLE posts", "TRUNCATE TABLE users",
                 "CREATE INDEX sneaky_ix ON users (email)", f"GRANT ALL ON {DB}.* TO '{APP_USER}'@'{HOST}'", "SELECT user, authentication_string FROM mysql.user",
                 "CREATE DATABASE sneaky", "CREATE USER sneaky"]
    for statement in forbidden:
        with application.connect() as c:
            with pytest.raises(DBAPIError):
                c.execute(text(statement))
    with application.connect() as c:
        assert c.execute(text("SELECT COUNT(*) FROM countries")).scalar() > 0


def test_the_whole_journey_works_without_any_schema_privilege(databases, mailbox):  # noqa: F811
    owner, application = databases
    app = create_app(make_settings(smtp_host="127.0.0.1", smtp_port=mailbox.port, smtp_from="Global Awareness <noreply@example.org>",
                                   smtp_security="none", public_base_url="https://www.example.org"), engine=application)
    ada, bob, kind, boss = (Person(app, n) for n in ("Ada Reader", "Bob Reader", "Kind Reviewer", "Site Owner"))
    for person in (ada, bob, kind, boss):
        person.register()
    with Session(owner) as s:      # staff are appointed from the command line, by the owner account, never through the website
        for name, role in (("Kind Reviewer", "moderator"), ("Site Owner", "admin")):
            s.query(models.User).filter(models.User.display_name == name).one().role = role
        for person in (ada, bob, kind, boss):
            person.user_id = s.query(models.User).filter(models.User.display_name == person.name).one().user_id
        s.commit()

    # e-mail verification (tokens are rows that are written, read and deleted); only verified people may write
    for index, (recipients, _) in enumerate(mailbox.messages):
        person = next(p for p in (ada, bob, kind, boss) if p.email in recipients)
        assert person.client.post("/api/auth/verify-email", json={"token": mailbox.token(index)}).status_code == 200
    assert len(mailbox.messages) == 4
    assert ada.client.post("/api/auth/forgot-password", json={"email": ada.email}).status_code == 202
    assert ada.client.post("/api/auth/reset-password", json={"token": mailbox.token(), "password": PASSWORD + "-new"}).status_code == 200
    ada.password = PASSWORD + "-new"
    assert ada.login().status_code == 200

    # community
    pid = ada.new_post().json()["post"]["id"]
    assert ada.put(f"/api/community/posts/{pid}", {"title": "A question about clean water", "content": "How do clinics keep supplies safe?"}).status_code == 200
    cid = bob.post(f"/api/community/posts/{pid}/comments", {"content": "Cold storage and regular checks help a great deal."}).json()["comment"]["id"]
    assert bob.put(f"/api/community/posts/{pid}/reaction", {"reaction": "helpful"}).status_code in (200, 201)
    assert bob.delete(f"/api/community/posts/{pid}/reaction").status_code == 200
    assert ada.get("/api/community/posts").status_code == 200
    r = ada.post(f"/api/community/comments/{cid}/reports", {"reason": "misinformation", "details": "No source is given."})
    assert r.status_code == 201, r.text
    held = ada.new_post(title="Contact me directly", content="Email jane@example.org to learn more about this.")
    assert held.status_code in (200, 201)

    # moderation, appeals and the decision trail
    assert kind.get("/api/moderation/queue").status_code == 200
    action = kind.post(f"/api/moderation/content/post/{pid}/action", {"action": "hide", "reason": "Contains a personal attack."})
    assert action.status_code == 200, action.text
    notice = ada.get("/api/account/notices").json()
    aid = next(n["action_id"] for n in notice["items"] if n["can_appeal"])
    assert ada.post("/api/account/appeals", {"action_id": aid, "message": "I was quoting the person, not agreeing."}).status_code == 201
    appeal_id = boss.get("/api/moderation/appeals").json()["items"][0]["appeal_id"]     # someone else decides an appeal against a moderator
    assert boss.post(f"/api/moderation/appeals/{appeal_id}/decide", {"decision": "overturned", "note": "The quote was in context."}).status_code == 200
    assert kind.post(f"/api/moderation/users/{bob.user_id}/sanction", {"action": "warn", "reason": "Please keep to the guidelines."}).status_code == 200

    # privacy requests and the administrator pages
    anonymous = Person(app, "Nobody Signedin")
    assert anonymous.client.post("/api/privacy-requests", json={"kind": "delete_data", "contact": "someone@example.org", "details": "Please delete the account I made last week."}).status_code == 202
    request_id = boss.get("/api/admin/privacy-requests").json()["items"][0]["request_id"]
    assert boss.post(f"/api/admin/privacy-requests/{request_id}", {"status": "done"}).status_code == 200
    for path in ("/api/admin/overview", "/api/admin/health", "/api/admin/users", f"/api/admin/users/{ada.user_id}", "/api/admin/audit", "/api/admin/data-review"):
        assert boss.get(path).status_code == 200, path
    assert boss.post(f"/api/admin/users/{bob.user_id}/role", {"role": "moderator", "reason": "Trusted for a long time."}).status_code == 200

    # a person's own data: change, export, leave
    assert ada.post("/api/account/display-name", {"display_name": "Ada Lovelace Reader"}).status_code == 200
    assert ada.get("/api/account/export").status_code == 200
    assert ada.post("/api/account/sign-out-everywhere").status_code == 200
    assert ada.login().status_code == 200
    assert ada.post("/api/account/delete", {"password": ada.password, "delete_content": True}).status_code == 200
    assert bob.post("/api/account/delete", {"password": PASSWORD}).status_code == 200

    with Session(owner) as s:      # and the data really changed in the database
        assert s.query(models.User).filter(models.User.display_name == "Ada Lovelace Reader").count() == 0
        assert s.query(models.User).filter(models.User.status == "deleted").count() == 2
        assert s.query(models.ModerationAction).count() >= 2


def test_the_deployment_check_accepts_the_application_user_and_warns_about_the_owner(databases):
    from app import deployment

    owner, application = databases
    assert deployment.database_privilege_problems(application) == []
    warned = deployment.database_privilege_problems(owner)
    assert len(warned) == 1 and warned[0].level == "warning" and "ALL PRIVILEGES" in warned[0].message
    root = create_engine(ROOT_URL, isolation_level="AUTOCOMMIT")
    with root.connect() as c:      # one extra schema right on the application account is noticed too
        c.execute(text(f"GRANT CREATE ON {DB}.* TO '{APP_USER}'@'{HOST}'"))
    root.dispose()
    careless = make_engine(_url(APP_USER, APP_PW, DB))
    assert "CREATE" in deployment.database_privilege_problems(careless)[0].message
    careless.dispose()
