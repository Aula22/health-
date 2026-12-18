"""The database enforces the community rules itself, even for code that bypasses the API (SQLite and MariaDB)."""
import datetime as dt

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DataError, IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app import models

REFUSED = (IntegrityError, OperationalError, DataError)   # MariaDB reports a failed CHECK as OperationalError 4025
NOW = dt.datetime(2026, 12, 18, 12, 0)


def refuses(engine, sql, **params):
    with Session(engine) as s:
        with pytest.raises(REFUSED):
            s.execute(text(sql), params)
            s.commit()


def user(session, n=1, **kw):
    row = models.User(email=f"u{n}@example.org", password_hash="$argon2id$test", display_name=f"User {n}", display_name_key=f"user{n}", created_at=NOW, **kw)
    session.add(row)
    session.flush()
    return row


def test_unique_email_and_display_name(engine, session):
    user(session, 1)
    session.commit()
    session.add(models.User(email="U1@example.org".lower(), password_hash="x", display_name="Other", display_name_key="other", created_at=NOW))
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()
    session.add(models.User(email="u9@example.org", password_hash="x", display_name="USER 1", display_name_key="user1", created_at=NOW))
    with pytest.raises(IntegrityError):
        session.commit()


@pytest.mark.parametrize("column,value", [("role", "owner"), ("status", "vanished")])
def test_user_enums_are_checked_by_the_database(engine, column, value):
    sql = ("INSERT INTO users (email, password_hash, display_name, display_name_key, created_at, {c}) "
           "VALUES ('e@example.org', 'h', 'Name', 'name', '2026-12-18 12:00:00', :v)").format(c=column)
    refuses(engine, sql, v=value)


def test_a_deleted_account_must_hold_no_personal_data(engine):
    base = "INSERT INTO users (email, password_hash, display_name, display_name_key, created_at, status, deleted_at) VALUES ({e}, {p}, 'x', 'x', '2026-12-18 12:00:00', {s}, {d})"
    refuses(engine, base.format(e="'e@example.org'", p="NULL", s="'deleted'", d="'2026-12-18 12:00:00'"))   # still has an e-mail
    refuses(engine, base.format(e="NULL", p="'hash'", s="'deleted'", d="'2026-12-18 12:00:00'"))            # still has a password
    refuses(engine, base.format(e="NULL", p="NULL", s="'deleted'", d="NULL"))                                # no deletion date
    refuses(engine, base.format(e="NULL", p="NULL", s="'active'", d="NULL"))                                 # an active account must have both
    with Session(engine) as s:
        s.execute(text(base.format(e="NULL", p="NULL", s="'deleted'", d="'2026-12-18 12:00:00'")))
        s.commit()


@pytest.mark.parametrize("table_sql", [
    "INSERT INTO posts (user_id, title, content, category, created_at, updated_at) VALUES (1, 't', 'c', 'gossip', '2026-12-18', '2026-12-18')",
    "INSERT INTO posts (user_id, title, content, category, moderation_status, created_at, updated_at) VALUES (1, 't', 'c', 'questions', 'maybe', '2026-12-18', '2026-12-18')",
    "INSERT INTO post_reactions (user_id, post_id, reaction_type, created_at) VALUES (1, 1, 'angry', '2026-12-18')",
    "INSERT INTO content_reports (reporter_user_id, content_type, content_id, report_reason, created_at) VALUES (1, 'post', 1, 'dislike', '2026-12-18')",
    "INSERT INTO content_reports (reporter_user_id, content_type, content_id, report_reason, created_at) VALUES (1, 'user', 1, 'other', '2026-12-18')",
    "INSERT INTO moderation_actions (target_type, target_id, action_type, reason, created_at) VALUES ('post', 1, 'erase_all', 'r', '2026-12-18')",
    "INSERT INTO moderation_actions (target_type, target_id, action_type, reason, created_at) VALUES ('forum', 1, 'hide', 'r', '2026-12-18')",
    "INSERT INTO email_tokens (token_hash, user_id, purpose, created_at, expires_at) VALUES ('h', 1, 'magic', '2026-12-18', '2026-12-19')",
    "INSERT INTO privacy_requests (kind, contact, details, created_at) VALUES ('sell_data', 'a@example.org', 'd', '2026-12-18')",
])
def test_every_enum_column_refuses_unknown_values(engine, session, table_sql):
    user(session)
    session.add(models.Post(user_id=1, title="t", content="c", category="questions", created_at=NOW, updated_at=NOW))
    session.commit()
    refuses(engine, table_sql)


def test_a_person_can_react_only_once_to_a_post_or_a_comment(engine, session):
    ada, bob = user(session, 1), user(session, 2)
    post = models.Post(user_id=ada.user_id, title="t", content="c", category="questions", created_at=NOW, updated_at=NOW)
    session.add(post)
    session.flush()
    comment = models.Comment(post_id=post.post_id, user_id=ada.user_id, content="c", created_at=NOW, updated_at=NOW)
    session.add(comment)
    session.commit()
    on_post = "INSERT INTO post_reactions (user_id, post_id, reaction_type, created_at) VALUES (:u, :t, 'helpful', '2026-12-18')"
    on_comment = "INSERT INTO comment_reactions (user_id, comment_id, reaction_type, created_at) VALUES (:u, :t, 'helpful', '2026-12-18')"
    for sql, target in ((on_post, post.post_id), (on_comment, comment.comment_id)):
        with Session(engine) as s:
            s.execute(text(sql), dict(u=bob.user_id, t=target))
            s.commit()
        refuses(engine, sql, u=bob.user_id, t=target)                  # twice
        refuses(engine, sql, u=bob.user_id, t=99999)                   # a target that does not exist
        refuses(engine, sql, u=99999, t=target)                        # a person who does not exist


def test_one_report_per_person_and_per_content(engine, session):
    ada = user(session)
    session.add(models.ContentReport(reporter_user_id=ada.user_id, content_type="post", content_id=5, report_reason="other", created_at=NOW))
    session.commit()
    session.add(models.ContentReport(reporter_user_id=ada.user_id, content_type="post", content_id=5, report_reason="spam_or_fraud", created_at=NOW))
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()
    session.add(models.ContentReport(reporter_user_id=ada.user_id, content_type="comment", content_id=5, report_reason="other", created_at=NOW))
    session.commit()   # the same number under another kind of content is a different thing


def test_closed_reports_and_decided_appeals_name_who_decided(engine, session):
    ada = user(session)
    action = models.ModerationAction(moderator_id=None, target_type="user", target_id=ada.user_id, affected_user_id=ada.user_id,
                                     action_type="warn", reason="r", created_at=NOW)
    session.add(action)
    session.flush()
    session.commit()
    refuses(engine, "INSERT INTO content_reports (reporter_user_id, content_type, content_id, report_reason, status, created_at) "
                    "VALUES (1, 'post', 1, 'other', 'upheld', '2026-12-18')")
    refuses(engine, "INSERT INTO appeals (user_id, action_id, message, status, created_at) VALUES (1, 1, 'm', 'overturned', '2026-12-18')")
    with Session(engine) as s:
        s.execute(text("INSERT INTO appeals (user_id, action_id, message, status, decided_by, decided_at, created_at) "
                       "VALUES (1, 1, 'm', 'overturned', 1, '2026-12-18', '2026-12-18')"))
        s.commit()
    refuses(engine, "INSERT INTO appeals (user_id, action_id, message, created_at) VALUES (1, 1, 'again', '2026-12-18')")   # one per action


def test_deleting_things_cascades_the_right_way(engine, session):
    ada, bob = user(session, 1), user(session, 2)
    post = models.Post(user_id=ada.user_id, title="t", content="c", category="questions", created_at=NOW, updated_at=NOW)
    session.add(post)
    session.flush()
    parent = models.Comment(post_id=post.post_id, user_id=bob.user_id, content="c", created_at=NOW, updated_at=NOW)
    session.add(parent)
    session.flush()
    child = models.Comment(post_id=post.post_id, user_id=ada.user_id, parent_comment_id=parent.comment_id, content="c", created_at=NOW, updated_at=NOW)
    session.add_all([child, models.PostReaction(user_id=bob.user_id, post_id=post.post_id, reaction_type="helpful", created_at=NOW),
                     models.UserSession(token_hash="a" * 64, user_id=bob.user_id, csrf_token="c", created_at=NOW, last_seen_at=NOW, expires_at=NOW)])
    session.commit()
    with Session(engine) as s:   # removing a person keeps their posts but forgets who wrote them, and drops their sessions
        s.execute(text("DELETE FROM users WHERE user_id = :u"), {"u": bob.user_id})
        s.commit()
        assert s.query(models.Post).one().user_id == ada.user_id
        assert s.query(models.Comment).filter_by(comment_id=parent.comment_id).one().user_id is None
        assert s.query(models.PostReaction).count() == 0 and s.query(models.UserSession).count() == 0
    with Session(engine) as s:   # removing a post removes its comments (and replies) and reactions
        s.execute(text("DELETE FROM posts WHERE post_id = :p"), {"p": post.post_id})
        s.commit()
        assert s.query(models.Comment).count() == 0


def test_emoji_and_non_latin_text_round_trip(engine, session):
    ada = user(session)
    text_ = "Здоровье детей 儿童健康 صحة الأطفال 🌍💧 – naïve café"
    session.add(models.Post(user_id=ada.user_id, title="Многоязычный заголовок 🌍", content=text_, category="questions", created_at=NOW, updated_at=NOW))
    session.commit()
    with Session(engine) as s:
        post = s.query(models.Post).one()
        assert post.content == text_ and post.title == "Многоязычный заголовок 🌍"
