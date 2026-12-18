"""Creating the first administrator and changing roles from the command line (the only way to get the first one).

The password is never a command-line argument (those show up in shell history and process lists): it comes from
the GA_NEW_PASSWORD environment variable or an interactive prompt.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import clock, security
from .accounts import admin_count
from .charity import audit
from .errors import ApiError
from .models import USER_ROLES, ModerationAction, User


def create_staff(db: Session, email: str, display_name: str, password: str, role: str = "admin") -> User:
    if role not in ("admin", "moderator"):
        raise ApiError("action_invalid")
    clean_email = security.normalize_email(email)
    if clean_email is None:
        raise ApiError("email_invalid")
    name, error = security.clean_display_name(display_name, allow_reserved=True)
    if error:
        raise ApiError(error)
    problem = security.check_password(password, clean_email, name)
    if problem:
        raise ApiError(problem)
    if db.scalar(select(User.user_id).where(User.email == clean_email)):
        raise ApiError("email_taken")
    key = security.name_key(name)
    if db.scalar(select(User.user_id).where(User.display_name_key == key)):
        raise ApiError("display_name_taken")
    now = clock.utcnow()
    user = User(email=clean_email, email_verified_at=now, password_hash=security.hash_password(password), display_name=name,
                display_name_key=key, role=role, created_at=now)
    db.add(user)
    db.flush()
    audit(db, "cli", "user.create_staff", "user", user.user_id, f"role={role}")
    db.commit()
    return user


def set_role(db: Session, email: str, role: str, reason: str) -> User:
    if role not in USER_ROLES:
        raise ApiError("action_invalid")
    clean_email = security.normalize_email(email)
    user = db.scalar(select(User).where(User.email == clean_email)) if clean_email else None
    if user is None:
        raise ApiError("user_not_found")
    if user.role == role:
        raise ApiError("no_change")
    if user.role == "admin" and role != "admin" and admin_count(db) <= 1:
        raise ApiError("last_admin")
    reason = " ".join(reason.split())
    if not 5 <= len(reason) <= 400:
        raise ApiError("reason_required")
    previous, user.role = user.role, role
    db.add(ModerationAction(moderator_id=None, target_type="user", target_id=user.user_id, affected_user_id=user.user_id,
                            action_type="role_change", reason=f"{previous} -> {role} (command line): {reason}"[:500], created_at=clock.utcnow()))
    audit(db, "cli", "user.role", "user", user.user_id, f"{previous} -> {role}")
    db.commit()
    return user


def list_staff(db: Session) -> list[User]:
    return list(db.scalars(select(User).where(User.role != "user", User.status != "deleted").order_by(User.user_id)))
