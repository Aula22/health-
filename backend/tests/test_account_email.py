"""E-mail verification and password reset, run against a real (local) SMTP server, so the whole path is exercised."""
import datetime as dt
import email
import logging
import re
import socket

import pytest
from aiosmtpd.controller import Controller
from sqlalchemy.orm import Session

from app import clock, models
from app.main import create_app
from tests.conftest import PASSWORD, Person, make_settings


class Mailbox:
    def __init__(self):
        self.messages = []

    async def handle_DATA(self, server, session, envelope):
        self.messages.append((envelope.rcpt_tos, email.message_from_bytes(envelope.content)))
        return "250 Message accepted"

    def token(self, index=-1):
        body = self.messages[index][1].get_payload(decode=True).decode()
        found = re.search(r"#token=([A-Za-z0-9_-]+)", body)
        assert found, body
        return found.group(1)


@pytest.fixture()
def mailbox():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    box = Mailbox()
    controller = Controller(box, hostname="127.0.0.1", port=port)
    controller.start()
    box.port = port
    yield box
    controller.stop()


@pytest.fixture()
def mail_app(engine, seeded, mailbox):
    return create_app(make_settings(smtp_host="127.0.0.1", smtp_port=mailbox.port, smtp_from="Global Awareness <noreply@example.org>",
                                    smtp_security="none", public_base_url="https://www.example.org"), engine=engine)


def code(response):
    return response.json()["detail"]["code"]


def test_verification_mail_is_sent_and_unlocks_writing(mail_app, mailbox, engine):
    ada = Person(mail_app, "Ada Reader")
    body = ada.register().json()
    assert body["email_enabled"] is True and body["user"]["can_write"] is False
    rcpt, message = mailbox.messages[0]
    assert rcpt == ["ada.reader@example.org"] and "Confirm your email" in message["Subject"]
    text = message.get_payload(decode=True).decode()
    token = mailbox.token()
    assert f"https://www.example.org/verify.html#token={token}" in text and "?token" not in text   # the secret sits after the #
    assert code(ada.new_post()) == "email_not_verified"
    with Session(engine) as s:
        stored = s.query(models.EmailToken).one()
        assert stored.token_hash != token and len(stored.token_hash) == 64 and stored.used_at is None
    assert ada.post("/api/auth/verify-email", {"token": token}).status_code == 200
    me = ada.get("/api/auth/me").json()["user"]
    assert me["email_verified"] is True and me["can_write"] is True
    assert ada.new_post().status_code == 201
    assert code(ada.post("/api/auth/verify-email", {"token": token})) == "token_invalid"     # one use only


def test_bad_expired_and_replaced_verification_tokens(mail_app, mailbox, monkeypatch):
    ada = Person(mail_app, "Ada Reader")
    ada.register()
    first = mailbox.token()
    assert code(ada.post("/api/auth/verify-email", {"token": "x" * 43})) == "token_invalid"
    assert ada.post("/api/auth/verify-email", {"token": "short"}).status_code == 422
    assert ada.post("/api/auth/resend-verification").status_code == 202
    second = mailbox.token()
    assert second != first and len(mailbox.messages) == 2
    assert code(ada.post("/api/auth/verify-email", {"token": first})) == "token_invalid"     # a newer link replaces the older one
    now = clock.utcnow()
    monkeypatch.setattr(clock, "utcnow", lambda: now + dt.timedelta(hours=25))
    assert code(ada.post("/api/auth/verify-email", {"token": second})) == "token_invalid"    # and links expire after 24 hours
    monkeypatch.setattr(clock, "utcnow", lambda: now + dt.timedelta(hours=23))
    assert ada.post("/api/auth/verify-email", {"token": second}).status_code == 200


def test_changing_the_address_requires_confirming_the_new_one(mail_app, mailbox):
    ada = Person(mail_app, "Ada Reader")
    ada.register()
    ada.post("/api/auth/verify-email", {"token": mailbox.token()})
    assert ada.new_post().status_code == 201
    r = ada.post("/api/account/email", {"password": PASSWORD, "new_email": "new.address@example.org"})
    assert r.json()["user"]["email_verified"] is False and mailbox.messages[-1][0] == ["new.address@example.org"]
    assert code(ada.new_post(title="Another post here")) == "email_not_verified"
    ada.post("/api/auth/verify-email", {"token": mailbox.token()})
    assert ada.new_post(title="Another post here").status_code == 201


def test_password_reset_end_to_end(mail_app, mailbox):
    ada, phone = Person(mail_app, "Ada Reader"), Person(mail_app, "Ada Reader")
    ada.register()
    phone.email = ada.email
    phone.login()
    ada.post("/api/auth/logout")
    r = ada.client.post("/api/auth/forgot-password", json={"email": ada.email})
    assert r.status_code == 202 and r.json() == {"ok": True}
    assert "Reset your" in mailbox.messages[-1][1]["Subject"] and mailbox.messages[-1][0] == [ada.email]
    token = mailbox.token()
    assert "reset.html#token=" in mailbox.messages[-1][1].get_payload(decode=True).decode()
    weak = ada.client.post("/api/auth/reset-password", json={"token": token, "password": "short"})
    assert code(weak) == "password_too_short"
    assert ada.client.post("/api/auth/reset-password", json={"token": token, "password": "Another-Green-Kettle-77"}).status_code == 200   # still usable after a rejected password
    assert phone.get("/api/auth/me").json()["user"] is None                  # every session ended
    assert code(ada.client.post("/api/auth/reset-password", json={"token": token, "password": "Yet-Another-Plum-Tree-5"})) == "token_invalid"
    assert ada.login().status_code == 401
    ada.password = "Another-Green-Kettle-77"
    assert ada.login().status_code == 200
    assert ada.get("/api/auth/me").json()["user"]["email_verified"] is True  # they proved they own the address


def test_reset_clears_a_lockout(mail_app, mailbox):
    ada = Person(mail_app, "Ada Reader")
    ada.register()
    for _ in range(5):
        ada.client.post("/api/auth/login", json={"email": ada.email, "password": "Wrong-Password-99"})
    assert code(ada.client.post("/api/auth/login", json={"email": ada.email, "password": PASSWORD})) == "account_locked"
    ada.client.post("/api/auth/forgot-password", json={"email": ada.email})
    ada.client.post("/api/auth/reset-password", json={"token": mailbox.token(), "password": "Another-Green-Kettle-77"})
    ada.password = "Another-Green-Kettle-77"
    assert ada.login().status_code == 200


def test_reset_links_expire_after_an_hour(mail_app, mailbox, monkeypatch):
    ada = Person(mail_app, "Ada Reader")
    ada.register()
    ada.client.post("/api/auth/forgot-password", json={"email": ada.email})
    token = mailbox.token()
    now = clock.utcnow()
    monkeypatch.setattr(clock, "utcnow", lambda: now + dt.timedelta(minutes=61))
    assert code(ada.client.post("/api/auth/reset-password", json={"token": token, "password": "Another-Green-Kettle-77"})) == "token_invalid"


def test_a_verification_link_cannot_reset_a_password_and_the_reverse(mail_app, mailbox):
    ada = Person(mail_app, "Ada Reader")
    ada.register()
    verify = mailbox.token()
    assert code(ada.client.post("/api/auth/reset-password", json={"token": verify, "password": "Another-Green-Kettle-77"})) == "token_invalid"
    ada.client.post("/api/auth/forgot-password", json={"email": ada.email})
    reset = mailbox.token()
    assert code(ada.post("/api/auth/verify-email", {"token": reset})) == "token_invalid"


def test_forgot_password_does_not_reveal_which_addresses_have_accounts(mail_app, mailbox):
    Person(mail_app, "Ada Reader").register()
    sent_before = len(mailbox.messages)
    stranger = Person(mail_app, "Nobody")
    known = stranger.client.post("/api/auth/forgot-password", json={"email": "ada.reader@example.org"})
    unknown = stranger.client.post("/api/auth/forgot-password", json={"email": "ghost@example.org"})
    garbage = stranger.client.post("/api/auth/forgot-password", json={"email": "not an address"})
    assert known.status_code == unknown.status_code == garbage.status_code == 202 and known.json() == unknown.json() == garbage.json()
    assert len(mailbox.messages) == sent_before + 1                      # only the real account got a message


def test_reset_requests_and_token_guesses_are_rate_limited(mail_app):
    stranger = Person(mail_app, "Nobody")
    for _ in range(5):
        assert stranger.client.post("/api/auth/forgot-password", json={"email": "ghost@example.org"}).status_code == 202
    r = stranger.client.post("/api/auth/forgot-password", json={"email": "ghost@example.org"})
    assert r.status_code == 429 and "retry-after" in r.headers
    for _ in range(30):
        assert stranger.client.post("/api/auth/verify-email", json={"token": "g" * 43}).status_code == 400
    assert stranger.client.post("/api/auth/verify-email", json={"token": "g" * 43}).status_code == 429


def test_mail_failures_never_break_sign_up_or_leak_secrets(engine, seeded, caplog):
    app = create_app(make_settings(smtp_host="127.0.0.1", smtp_port=1, smtp_from="noreply@example.org", smtp_security="none"), engine=engine)
    ada = Person(app, "Ada Reader")
    with caplog.at_level(logging.DEBUG):
        assert ada.register().status_code == 201                          # the account exists; "send again" can be used later
    logged = " ".join(r.getMessage() for r in caplog.records)
    assert "ada.reader" not in logged and "example.org" not in logged
    with Session(engine) as s:
        raw_candidates = [t.token_hash for t in s.query(models.EmailToken)]
    assert all(c not in logged for c in raw_candidates)
