"""Optional community accounts: sign-up, sign-in, sessions, e-mail links, account changes, deletion and export.

Nothing here is needed to read the site. Rules in force (manual Part IX): collect as little as possible
(an e-mail address used only to sign in and to send the two kinds of message in mailer.py, a display name, a
password hash); never show the e-mail; allow the person to change or delete everything they gave us.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import clock, mailer, security
from .charity import audit
from .config import Settings
from .errors import ApiError
from .models import (
    Appeal, Comment, CommentReaction, ContentReport, EmailToken, ModerationAction, Post, PostReaction, User, UserSession,
)

MAX_SESSIONS_PER_USER = 10
VERIFY_TOKEN_HOURS, RESET_TOKEN_MINUTES = 24, 60
TOUCH_EVERY = dt.timedelta(minutes=5)


@dataclass
class Current:
    user: User
    session: UserSession


# ---------------------------------------------------------------------------------------------- state
def refresh_status(db: Session, user: User) -> None:
    """A temporary suspension ends by itself once its time has passed."""
    if user.status == "suspended" and user.restricted_until and user.restricted_until <= clock.utcnow():
        user.status, user.restricted_until = "active", None
        db.commit()


def is_restricted(user: User) -> bool:
    return user.status in ("suspended", "banned")


def needs_verification(settings: Settings, user: User) -> bool:
    return settings.email_enabled and user.email_verified_at is None


def can_write(settings: Settings, user: User) -> bool:
    return user.status == "active" and not needs_verification(settings, user)


def public_view(settings: Settings, user: User) -> dict:
    """What a person may see about their own account (no hash, never anyone else's e-mail)."""
    return {
        "display_name": user.display_name,
        "email": user.email,
        "email_verified": user.email_verified_at is not None,
        "needs_verification": needs_verification(settings, user),
        "role": user.role,
        "status": user.status,
        "restricted_until": user.restricted_until.isoformat() if user.restricted_until else None,
        "created_at": user.created_at.isoformat(),
        "can_write": can_write(settings, user),
    }


# ------------------------------------------------------------------------------------------- sessions
def create_session(db: Session, settings: Settings, user: User) -> tuple[str, UserSession]:
    now = clock.utcnow()
    db.execute(delete(UserSession).where(UserSession.user_id == user.user_id, UserSession.expires_at <= now))
    older = db.scalars(select(UserSession).where(UserSession.user_id == user.user_id)
                       .order_by(UserSession.last_seen_at.desc()).offset(MAX_SESSIONS_PER_USER - 1)).all()
    for row in older:
        db.delete(row)
    raw, hashed = security.new_token()
    csrf, _ = security.new_token()
    row = UserSession(token_hash=hashed, user_id=user.user_id, csrf_token=csrf, created_at=now, last_seen_at=now,
                      expires_at=now + dt.timedelta(days=settings.session_lifetime_days))
    db.add(row)
    db.commit()
    return raw, row


def load_session(db: Session, settings: Settings, raw: str | None) -> Current | None:
    if not raw or len(raw) > 100:
        return None
    row = db.scalar(select(UserSession).where(UserSession.token_hash == security.token_hash(raw)))
    if row is None:
        return None
    now = clock.utcnow()
    if row.expires_at <= now or row.last_seen_at + dt.timedelta(days=settings.session_idle_days) <= now:
        db.delete(row)
        db.commit()
        return None
    user = db.get(User, row.user_id)
    if user is None or user.status == "deleted":
        return None
    refresh_status(db, user)
    if now - row.last_seen_at > TOUCH_EVERY:
        row.last_seen_at = now
        db.commit()
    return Current(user, row)


def end_session(db: Session, current: Current) -> None:
    db.delete(current.session)
    db.commit()


def end_all_sessions(db: Session, user_id: int, except_session_id: int | None = None) -> None:
    stmt = delete(UserSession).where(UserSession.user_id == user_id)
    if except_session_id is not None:
        stmt = stmt.where(UserSession.session_id != except_session_id)
    db.execute(stmt)
    db.commit()


def purge_expired(db: Session, settings: Settings) -> dict[str, int]:
    """Deletes sign-in records that can never be used again: sessions past their end or idle limit, and spent or expired e-mail links.

    Nothing is deleted that still works, so running it never signs anybody out. It is meant for a daily scheduled job (docs/SECURITY.md).
    """
    now = clock.utcnow()
    idle_before = now - dt.timedelta(days=settings.session_idle_days)
    sessions = db.execute(delete(UserSession).where((UserSession.expires_at <= now) | (UserSession.last_seen_at <= idle_before))).rowcount
    tokens = db.execute(delete(EmailToken).where((EmailToken.expires_at <= now) | (EmailToken.used_at.is_not(None)))).rowcount
    db.commit()
    return {"sessions": sessions or 0, "email_tokens": tokens or 0}


# ------------------------------------------------------------------------------------------- tokens
def issue_token(db: Session, user: User, purpose: str) -> str:
    now = clock.utcnow()
    db.execute(delete(EmailToken).where(EmailToken.user_id == user.user_id, EmailToken.purpose == purpose))
    raw, hashed = security.new_token()
    life = dt.timedelta(hours=VERIFY_TOKEN_HOURS) if purpose == "verify_email" else dt.timedelta(minutes=RESET_TOKEN_MINUTES)
    db.add(EmailToken(token_hash=hashed, user_id=user.user_id, purpose=purpose, created_at=now, expires_at=now + life))
    db.commit()
    return raw


def use_token(db: Session, raw: str, purpose: str) -> User:
    row = db.scalar(select(EmailToken).where(EmailToken.token_hash == security.token_hash(raw[:100]),
                                             EmailToken.purpose == purpose))
    now = clock.utcnow()
    if row is None or row.used_at is not None or row.expires_at <= now:
        raise ApiError("token_invalid")
    user = db.get(User, row.user_id)
    if user is None or user.status == "deleted":
        raise ApiError("token_invalid")
    row.used_at = now
    return user


# ---------------------------------------------------------------------------------------------- sign-up
def register(db: Session, settings: Settings, email: str, password: str, display_name: str, accepted: bool) -> User:
    if not accepted:
        raise ApiError("terms_not_accepted")
    clean_email = security.normalize_email(email)
    if clean_email is None:
        raise ApiError("email_invalid")
    name, error = security.clean_display_name(display_name)
    if error:
        raise ApiError(error)
    problem = security.check_password(password, clean_email, name)
    if problem:
        raise ApiError(problem)
    key = security.name_key(name)
    if db.scalar(select(User.user_id).where(User.email == clean_email)) is not None:
        raise ApiError("email_taken")
    if db.scalar(select(User.user_id).where(User.display_name_key == key)) is not None:
        raise ApiError("display_name_taken")
    user = User(email=clean_email, password_hash=security.hash_password(password, settings.insecure_fast_password_hash),
                display_name=name, display_name_key=key, created_at=clock.utcnow())
    db.add(user)
    try:
        db.commit()
    except IntegrityError:  # two sign-ups raced for the same address or name
        db.rollback()
        raise ApiError("email_taken") from None
    if settings.email_enabled:
        mailer.send_verification(settings, clean_email, issue_token(db, user, "verify_email"))
    return user


def verify_email(db: Session, token: str) -> User:
    user = use_token(db, token, "verify_email")
    user.email_verified_at = clock.utcnow()
    db.commit()
    return user


def resend_verification(db: Session, settings: Settings, user: User) -> None:
    if not settings.email_enabled:
        raise ApiError("email_not_available")
    if user.email_verified_at is None:
        mailer.send_verification(settings, user.email, issue_token(db, user, "verify_email"))


# ---------------------------------------------------------------------------------------------- sign-in
def login(db: Session, settings: Settings, email: str, password: str) -> tuple[User, str, UserSession]:
    clean = security.normalize_email(email) or ""
    user = db.scalar(select(User).where(User.email == clean)) if clean else None
    now = clock.utcnow()
    if user is None or user.password_hash is None:
        security.verify_password(security.DUMMY_HASH, password)  # same work as a real check
        raise ApiError("bad_credentials")
    if user.locked_until and user.locked_until > now:
        raise ApiError("account_locked")
    if not security.verify_password(user.password_hash, password):
        user.failed_logins += 1
        if user.failed_logins >= settings.max_failed_logins:
            user.failed_logins = 0
            user.locked_until = now + dt.timedelta(minutes=settings.lockout_minutes)
        db.commit()
        raise ApiError("bad_credentials")
    user.failed_logins, user.locked_until = 0, None
    if not settings.insecure_fast_password_hash and security.needs_rehash(user.password_hash):
        user.password_hash = security.hash_password(password)
    db.commit()
    refresh_status(db, user)
    raw, row = create_session(db, settings, user)
    return user, raw, row


def forgot_password(db: Session, settings: Settings, email: str) -> None:
    """Always looks the same from outside, whether or not the address has an account."""
    if not settings.email_enabled:
        raise ApiError("email_not_available")
    clean = security.normalize_email(email)
    user = db.scalar(select(User).where(User.email == clean)) if clean else None
    if user is not None and user.status != "deleted":
        mailer.send_reset(settings, user.email, issue_token(db, user, "reset_password"))


def reset_password(db: Session, settings: Settings, token: str, new_password: str) -> None:
    user = use_token(db, token, "reset_password")
    problem = security.check_password(new_password, user.email or "", user.display_name)
    if problem:
        raise ApiError(problem)  # nothing was committed, so the link still works for another try
    user.password_hash = security.hash_password(new_password, settings.insecure_fast_password_hash)
    user.failed_logins, user.locked_until = 0, None
    if user.email_verified_at is None:
        user.email_verified_at = clock.utcnow()  # they received the link at that address
    db.commit()
    end_all_sessions(db, user.user_id)


# ------------------------------------------------------------------------------------ account changes
def _require_password(user: User, password: str) -> None:
    if user.password_hash is None or not security.verify_password(user.password_hash, password):
        raise ApiError("wrong_password")


def change_password(db: Session, settings: Settings, current: Current, old: str, new: str) -> None:
    user = current.user
    _require_password(user, old)
    problem = security.check_password(new, user.email or "", user.display_name)
    if problem:
        raise ApiError(problem)
    user.password_hash = security.hash_password(new, settings.insecure_fast_password_hash)
    db.commit()
    end_all_sessions(db, user.user_id, except_session_id=current.session.session_id)


def change_display_name(db: Session, user: User, value: str) -> None:
    name, error = security.clean_display_name(value)
    if error:
        raise ApiError(error)
    key = security.name_key(name)
    if name == user.display_name:
        raise ApiError("no_change")
    taken = db.scalar(select(User.user_id).where(User.display_name_key == key, User.user_id != user.user_id))
    if taken is not None:
        raise ApiError("display_name_taken")
    user.display_name, user.display_name_key = name, key
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ApiError("display_name_taken") from None


def change_email(db: Session, settings: Settings, user: User, password: str, new_email: str) -> None:
    _require_password(user, password)
    clean = security.normalize_email(new_email)
    if clean is None:
        raise ApiError("email_invalid")
    if clean == user.email:
        raise ApiError("no_change")
    if db.scalar(select(User.user_id).where(User.email == clean)) is not None:
        raise ApiError("email_taken")
    user.email, user.email_verified_at = clean, None
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ApiError("email_taken") from None
    if settings.email_enabled:
        mailer.send_verification(settings, clean, issue_token(db, user, "verify_email"))


def admin_count(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(User).where(User.role == "admin", User.status != "deleted")) or 0


def delete_account(db: Session, user: User, password: str, delete_content: bool) -> None:
    """Erase the e-mail, password and name. Posts stay (as "Deleted user") unless the person chose to remove them too."""
    _require_password(user, password)
    if user.role == "admin" and admin_count(db) <= 1:
        raise ApiError("last_admin")
    uid, now = user.user_id, clock.utcnow()
    if delete_content:
        for model, fields in ((Post, {"title": "[deleted]"}), (Comment, {})):
            db.execute(update(model).where(model.user_id == uid).values(
                content="[deleted by its author]", moderation_status="deleted_by_author", screen_flags=None,
                updated_at=now, **fields))
    db.execute(delete(PostReaction).where(PostReaction.user_id == uid))
    db.execute(delete(CommentReaction).where(CommentReaction.user_id == uid))
    db.execute(delete(Appeal).where(Appeal.user_id == uid))
    db.execute(update(ContentReport).where(ContentReport.reporter_user_id == uid).values(reporter_user_id=None))
    db.execute(delete(EmailToken).where(EmailToken.user_id == uid))
    db.execute(delete(UserSession).where(UserSession.user_id == uid))
    user.email = user.password_hash = None
    user.email_verified_at = user.restricted_until = user.locked_until = None
    user.display_name = user.display_name_key = f"deleted-{uid}"
    user.role, user.status, user.deleted_at, user.failed_logins = "user", "deleted", now, 0
    audit(db, f"user:{uid}", "account.delete", "user", uid, f"content_removed={delete_content}")
    db.commit()


def export_account(db: Session, settings: Settings, user: User) -> dict:
    """Everything the site holds about this person, as plain data (their right of access)."""
    posts = db.scalars(select(Post).where(Post.user_id == user.user_id).order_by(Post.post_id)).all()
    comments = db.scalars(select(Comment).where(Comment.user_id == user.user_id).order_by(Comment.comment_id)).all()
    notices = db.scalars(select(ModerationAction).where(ModerationAction.affected_user_id == user.user_id)
                         .order_by(ModerationAction.action_id)).all()
    appeals = db.scalars(select(Appeal).where(Appeal.user_id == user.user_id).order_by(Appeal.appeal_id)).all()
    reports = db.scalars(select(ContentReport).where(ContentReport.reporter_user_id == user.user_id).order_by(ContentReport.report_id)).all()
    return {
        "account": public_view(settings, user),
        "posts": [{"id": p.post_id, "title": p.title, "content": p.content, "category": p.category,
                   "status": p.moderation_status, "created_at": p.created_at.isoformat()} for p in posts],
        "comments": [{"id": c.comment_id, "post_id": c.post_id, "content": c.content, "status": c.moderation_status,
                      "created_at": c.created_at.isoformat()} for c in comments],
        "reactions_given": sum(db.scalar(select(func.count()).select_from(m).where(m.user_id == user.user_id)) or 0
                               for m in (PostReaction, CommentReaction)),
        "moderation_decisions_about_you": [{"id": n.action_id, "action": n.action_type, "reason": n.reason,
                                            "at": n.created_at.isoformat()} for n in notices],
        "appeals_you_made": [{"id": a.appeal_id, "decision_id": a.action_id, "message": a.message, "status": a.status,
                              "decision_note": a.decision_note, "at": a.created_at.isoformat()} for a in appeals],
        "reports_you_made": [{"id": r.report_id, "about": r.content_type, "item_id": r.content_id, "reason": r.report_reason,
                              "details": r.details, "status": r.status, "at": r.created_at.isoformat()} for r in reports],
        "not_included": "Your password (only a one-way hash is kept), other people's accounts, and who reported your posts (reports are never shown to the person reported).",
    }
