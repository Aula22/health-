"""Human moderation (manual Part VIII): the queue, decisions, warnings and suspensions, appeals, roles.

Layers: screening (screening.py) and reader reports put things in front of a person; a moderator decides;
every decision is written to `moderation_actions` with a reason; the affected person sees the decision and can appeal.
Moderators cannot act on staff accounts or content, cannot act on themselves, and cannot ban or change roles
(only administrators can).
"""
from __future__ import annotations

import datetime as dt

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import clock
from .charity import audit, clean_text
from .errors import ApiError
from .models import Appeal, Comment, ContentReport, ModerationAction, Post, User
from .community import clean_line, render_comments, render_posts

CONTENT_ACTIONS = {"approve": "published", "restore": "published", "hide": "hidden", "remove": "removed"}
MAX_MOD_SUSPEND_DAYS = 30
MAX_SUSPEND_DAYS = 365


def _reason(reason: str) -> str:
    text = clean_line(reason or "")
    if not 5 <= len(text) <= 500:
        raise ApiError("reason_required")
    return text


def _item(db: Session, kind: str, item_id: int):
    item = db.get(Post if kind == "post" else Comment, item_id)
    if item is None:
        raise ApiError("not_found")
    return item


def _author_of(db: Session, item) -> User | None:
    return db.get(User, item.user_id) if item.user_id else None


def _check_target_allowed(actor: User, target: User | None) -> None:
    if target is None:
        return
    if target.user_id == actor.user_id:
        raise ApiError("cannot_act_on_self")
    if target.role != "user" and actor.role != "admin":
        raise ApiError("cannot_act_on_staff")


def _record(db: Session, actor: User | None, target_type: str, target_id: int, affected: int | None, action: str, reason: str) -> ModerationAction:
    row = ModerationAction(moderator_id=actor.user_id if actor else None, target_type=target_type, target_id=target_id,
                           affected_user_id=affected, action_type=action, reason=reason, created_at=clock.utcnow())
    db.add(row)
    return row


# ------------------------------------------------------------------------------------------------ queue
def queue(db: Session, staff: User) -> dict:
    held_posts = db.scalars(select(Post).where(Post.moderation_status == "held").order_by(Post.created_at)).all()
    held_comments = db.scalars(select(Comment).where(Comment.moderation_status == "held").order_by(Comment.created_at)).all()
    reports = db.scalars(select(ContentReport).where(ContentReport.status == "open").order_by(ContentReport.created_at)).all()
    grouped: dict[tuple[str, int], list[ContentReport]] = {}
    for r in reports:
        grouped.setdefault((r.content_type, r.content_id), []).append(r)
    reported = []
    for (kind, item_id), rows in grouped.items():
        item = db.get(Post if kind == "post" else Comment, item_id)
        if item is None:
            continue
        view = render_posts(db, [item], staff, full=True)[0] if kind == "post" else _comment_view(db, item, staff)
        reported.append({"content_type": kind, "content_id": item_id, "content": view,
                         "post_id": item.post_id if kind == "comment" else item_id,
                         "reports": [{"report_id": r.report_id, "reason": r.report_reason, "details": r.details,
                                      "created_at": r.created_at.isoformat()} for r in rows]})
    return {
        "held": [{"content_type": "post", "content_id": p.post_id, "post_id": p.post_id, "content": render_posts(db, [p], staff, full=True)[0]} for p in held_posts]
                + [{"content_type": "comment", "content_id": c.comment_id, "post_id": c.post_id, "content": _comment_view(db, c, staff)} for c in held_comments],
        "reported": reported,
        "open_appeals": db.scalar(select(func.count()).select_from(Appeal).where(Appeal.status == "open")) or 0,
    }


def _comment_view(db: Session, comment: Comment, staff: User) -> dict:
    return next(c for c in render_comments(db, [comment], staff) if c["id"] == comment.comment_id)


# ------------------------------------------------------------------------------------------- decisions
def act_on_content(db: Session, staff: User, kind: str, item_id: int, action: str, reason: str) -> dict:
    if action not in CONTENT_ACTIONS:
        raise ApiError("action_invalid")
    reason = _reason(reason)
    item = _item(db, kind, item_id)
    _check_target_allowed(staff, _author_of(db, item))
    new_status = CONTENT_ACTIONS[action]
    if item.moderation_status == "deleted_by_author" or item.moderation_status == new_status:
        raise ApiError("action_invalid")
    if action == "approve" and item.moderation_status != "held":
        raise ApiError("action_invalid")
    if action == "restore" and item.moderation_status not in ("hidden", "removed"):
        raise ApiError("action_invalid")
    item.moderation_status = new_status
    _record(db, staff, kind, item_id, item.user_id, action, reason)
    outcome = "upheld" if action in ("hide", "remove") else "dismissed"
    for report in db.scalars(select(ContentReport).where(ContentReport.content_type == kind, ContentReport.content_id == item_id,
                                                         ContentReport.status == "open")):
        report.status, report.handled_by, report.handled_at, report.resolution_note = outcome, staff.user_id, clock.utcnow(), f"Moderator action: {action}"
    db.commit()
    return {"status": item.moderation_status}


def resolve_report(db: Session, staff: User, report_id: int, outcome: str, note: str) -> None:
    if outcome not in ("upheld", "dismissed"):
        raise ApiError("action_invalid")
    report = db.get(ContentReport, report_id)
    if report is None:
        raise ApiError("not_found")
    if report.status != "open":
        raise ApiError("already_decided")
    report.status, report.handled_by, report.handled_at = outcome, staff.user_id, clock.utcnow()
    report.resolution_note = _reason(note)
    db.commit()


# ------------------------------------------------------------------------------------ people: sanctions
def sanction(db: Session, staff: User, user_id: int, action: str, reason: str, days: int | None = None) -> dict:
    if action not in ("warn", "suspend", "unsuspend", "ban", "unban"):
        raise ApiError("action_invalid")
    reason = _reason(reason)
    target = db.get(User, user_id)
    if target is None or target.status == "deleted":
        raise ApiError("user_not_found")
    _check_target_allowed(staff, target)
    if action in ("ban", "unban") and staff.role != "admin":
        raise ApiError("forbidden")
    if action == "suspend":
        limit_days = MAX_SUSPEND_DAYS if staff.role == "admin" else MAX_MOD_SUSPEND_DAYS
        if days is None or not 1 <= days <= limit_days:
            raise ApiError("action_invalid")
        target.status, target.restricted_until = "suspended", clock.utcnow() + dt.timedelta(days=days)
    elif action == "unsuspend":
        if target.status != "suspended":
            raise ApiError("action_invalid")
        target.status, target.restricted_until = "active", None
    elif action == "ban":
        if target.status == "banned":
            raise ApiError("action_invalid")
        target.status, target.restricted_until = "banned", None
    elif action == "unban":
        if target.status != "banned":
            raise ApiError("action_invalid")
        target.status = "active"
    _record(db, staff, "user", user_id, user_id, action, reason)
    db.commit()
    return {"status": target.status}


def set_role(db: Session, admin_user: User, user_id: int, role: str, reason: str, admin_count) -> None:
    if role not in ("user", "moderator", "admin"):
        raise ApiError("action_invalid")
    reason = _reason(reason)
    target = db.get(User, user_id)
    if target is None or target.status == "deleted":
        raise ApiError("user_not_found")
    if target.user_id == admin_user.user_id:
        raise ApiError("cannot_act_on_self")
    if target.role == "admin" and role != "admin" and admin_count(db) <= 1:
        raise ApiError("last_admin")
    if target.role == role:
        raise ApiError("no_change")
    previous, target.role = target.role, role
    _record(db, admin_user, "user", user_id, user_id, "role_change", f"{previous} -> {role}: {reason}"[:500])
    audit(db, f"user:{admin_user.user_id}", "user.role", "user", user_id, f"{previous} -> {role}")
    db.commit()


# ---------------------------------------------------------------------------------------------- appeals
def list_appeals(db: Session, status: str = "open", viewer: User | None = None) -> list[dict]:
    rows = db.scalars(select(Appeal).where(Appeal.status == status).order_by(Appeal.created_at)).all()
    out = []
    for a in rows:
        action = db.get(ModerationAction, a.action_id)
        user = db.get(User, a.user_id)
        out.append({"appeal_id": a.appeal_id, "message": a.message, "created_at": a.created_at.isoformat(),
                    "user": {"user_id": user.user_id, "display_name": user.display_name} if user else None,
                    "action": {"action_id": action.action_id, "action": action.action_type, "target_type": action.target_type,
                               "target_id": action.target_id, "reason": action.reason},
                    # Someone else must decide an appeal against your own decision (administrators excepted).
                    "decided_by_you": viewer is not None and action.moderator_id == viewer.user_id})
    return out


def decide_appeal(db: Session, staff: User, appeal_id: int, decision: str, note: str) -> None:
    if decision not in ("upheld", "overturned"):
        raise ApiError("action_invalid")
    note = _reason(note)
    appeal = db.get(Appeal, appeal_id)
    if appeal is None:
        raise ApiError("not_found")
    if appeal.status != "open":
        raise ApiError("already_decided")
    action = db.get(ModerationAction, appeal.action_id)
    if action is not None and action.moderator_id == staff.user_id and staff.role != "admin":
        raise ApiError("forbidden")  # someone else must look at your own decision
    appeal.status, appeal.decided_by, appeal.decided_at, appeal.decision_note = decision, staff.user_id, clock.utcnow(), note
    if decision == "overturned" and action is not None:
        reason = f"Appeal overturned the earlier decision: {note}"[:500]
        if action.target_type in ("post", "comment") and action.action_type in ("hide", "remove"):
            item = db.get(Post if action.target_type == "post" else Comment, action.target_id)
            if item is not None and item.moderation_status in ("hidden", "removed", "held"):
                item.moderation_status = "published"
                _record(db, staff, action.target_type, action.target_id, item.user_id, "restore", reason)
        elif action.target_type == "user" and action.action_type in ("suspend", "ban"):
            user = db.get(User, action.target_id)
            if user is not None and user.status in ("suspended", "banned"):
                user.status, user.restricted_until = "active", None
                _record(db, staff, "user", user.user_id, user.user_id, "unban" if action.action_type == "ban" else "unsuspend", reason)
    db.commit()


def recent_actions(db: Session, limit: int = 100) -> list[dict]:
    rows = db.scalars(select(ModerationAction).order_by(ModerationAction.action_id.desc()).limit(limit)).all()
    names = {u.user_id: u.display_name for u in db.scalars(select(User).where(User.user_id.in_({r.moderator_id for r in rows if r.moderator_id})))} if rows else {}
    return [{"action_id": r.action_id, "moderator": names.get(r.moderator_id, "automatic" if r.moderator_id is None else "deleted account"),
             "action": r.action_type, "target_type": r.target_type, "target_id": r.target_id, "reason": r.reason,
             "created_at": r.created_at.isoformat()} for r in rows]
