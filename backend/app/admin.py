"""Administrator tools: user and role overview, privacy requests, the audit trail, data-review lists, platform health.

Everything an administrator changes is written to the audit log (`audit_log`) or the moderation trail
(`moderation_actions`). Reading a person's full e-mail address is itself logged.
"""
from __future__ import annotations

import datetime as dt

from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session

from . import charity, clock
from .config import Settings
from .errors import ApiError
from .security import name_key
from .models import (
    AuditLog, Comment, ContentReport, Appeal, CountryStatistic, Country, Indicator, ListingReport, ModerationAction,
    Organization, OrganizationProgram, Post, PrivacyRequest, Source, SourceDataset, User,
)

OUTDATED_AFTER_YEARS = 5
CONFLICT_TOLERANCE = 0.05  # two datasets for the same country, indicator and year differing by more than 5%
PROGRAM_SOURCE_OLD_DAYS = 365


def mask_email(email: str | None) -> str | None:
    if not email or "@" not in email:
        return None
    local, domain = email.rsplit("@", 1)
    return f"{local[:1]}{'*' * max(2, min(len(local) - 1, 6))}@{domain}"


def user_row(user: User, full: bool = False) -> dict:
    row = {"user_id": user.user_id, "display_name": user.display_name, "role": user.role, "status": user.status,
           "email": user.email if full else mask_email(user.email), "email_verified": user.email_verified_at is not None,
           "created_at": user.created_at.isoformat(),
           "restricted_until": user.restricted_until.isoformat() if user.restricted_until else None}
    return row


def list_users(db: Session, q: str | None, role: str | None, status: str | None, limit: int, offset: int) -> dict:
    stmt = select(User)
    if q:
        # Names are stored in a form without case, spaces or separators, so the search text gets the same treatment.
        like = "%" + name_key(q).replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        stmt = stmt.where(User.display_name_key.like(like, escape="\\"))
    if role:
        stmt = stmt.where(User.role == role)
    if status:
        stmt = stmt.where(User.status == status)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(User.user_id).limit(limit).offset(offset)).all()
    return {"total": total, "items": [user_row(u) for u in rows]}


def user_detail(db: Session, admin_user: User, user_id: int) -> dict:
    user = db.get(User, user_id)
    if user is None:
        raise ApiError("user_not_found")
    charity.audit(db, f"user:{admin_user.user_id}", "user.view", "user", user_id, "viewed full account details")
    posts = db.scalar(select(func.count()).select_from(Post).where(Post.user_id == user_id)) or 0
    comments = db.scalar(select(func.count()).select_from(Comment).where(Comment.user_id == user_id)) or 0
    actions = db.scalars(select(ModerationAction).where(ModerationAction.affected_user_id == user_id)
                         .order_by(ModerationAction.action_id.desc()).limit(50)).all()
    db.commit()
    return {**user_row(user, full=True), "posts": posts, "comments": comments,
            "actions": [{"action_id": a.action_id, "action": a.action_type, "target_type": a.target_type, "reason": a.reason,
                         "created_at": a.created_at.isoformat()} for a in actions]}


# --------------------------------------------------------------------------------------- organizations
def list_organizations(db: Session) -> list[dict]:
    today = clock.today()
    out = []
    for org in db.scalars(select(Organization).order_by(Organization.name)):
        missing = charity.missing_for_verification(db, org, today) if org.verification_status != "verified" else []
        out.append({"slug": org.slug, "name": org.name, "status": org.verification_status, "status_note": org.status_note,
                    "last_reviewed": org.last_reviewed.isoformat() if org.last_reviewed else None, "reviewed_by": org.reviewed_by,
                    "review_overdue": charity.review_is_overdue(org, today) if org.verification_status == "verified" else None,
                    "missing_for_verification": missing})
    return out


def charity_call(fn, *args, **kwargs):
    """Run a charity-directory function and turn its rule messages into an API error that carries the message."""
    try:
        return fn(*args, **kwargs)
    except charity.CharityError as error:
        raise ApiError("request_invalid", detail_text=str(error)) from None


# ----------------------------------------------------------------------------------------- privacy requests
def list_privacy_requests(db: Session, status: str | None) -> list[dict]:
    stmt = select(PrivacyRequest).order_by(PrivacyRequest.created_at, PrivacyRequest.request_id)
    if status:
        stmt = stmt.where(PrivacyRequest.status == status)
    return [{"request_id": r.request_id, "kind": r.kind, "contact": r.contact, "details": r.details, "status": r.status,
             "created_at": r.created_at.isoformat(), "handled_at": r.handled_at.isoformat() if r.handled_at else None}
            for r in db.scalars(stmt)]


def handle_privacy_request(db: Session, admin_user: User, request_id: int, status: str) -> None:
    if status not in ("in_progress", "done", "declined"):
        raise ApiError("action_invalid")
    row = db.get(PrivacyRequest, request_id)
    if row is None:
        raise ApiError("not_found")
    if row.status in ("done", "declined"):
        raise ApiError("already_decided")
    row.status, row.handled_by, row.handled_at = status, admin_user.user_id, clock.utcnow()
    if status in ("done", "declined"):
        # Once answered, the contact address and the free text are erased: we keep that a request existed, not who sent it.
        row.contact, row.details = "[erased]", "[erased after handling]"
    charity.audit(db, f"user:{admin_user.user_id}", "privacy_request.handle", "privacy_request", request_id, f"-> {status}")
    db.commit()


# ------------------------------------------------------------------------------------------------- audit
def audit_trail(db: Session, limit: int = 200) -> dict:
    audit = db.scalars(select(AuditLog).order_by(AuditLog.audit_id.desc()).limit(limit)).all()
    return {"audit": [{"audit_id": a.audit_id, "actor": a.actor, "action": a.action, "target_type": a.target_type,
                       "target_id": a.target_id, "detail": a.detail, "created_at": a.created_at.isoformat()} for a in audit]}


# -------------------------------------------------------------------------------------------- data review
def data_review(db: Session) -> dict:
    """Lists that need a person's attention. Nothing here is fabricated: with no statistics loaded the lists are empty."""
    today = clock.today()
    out: dict = {}

    cutoff_year = today.year - OUTDATED_AFTER_YEARS
    latest = db.execute(select(CountryStatistic.country_id, CountryStatistic.indicator_id, func.max(CountryStatistic.reporting_year))
                        .group_by(CountryStatistic.country_id, CountryStatistic.indicator_id)).all()
    stale = [(c, i, y) for c, i, y in latest if y < cutoff_year]
    names = {c.country_id: c.name for c in db.scalars(select(Country))} if stale else {}
    indicators = {i.indicator_id: i.name for i in db.scalars(select(Indicator))} if stale else {}
    out["outdated_statistics"] = [{"country": names.get(c), "indicator": indicators.get(i), "latest_year": y}
                                  for c, i, y in sorted(stale, key=lambda t: t[2])][:200]

    groups = db.execute(select(CountryStatistic.country_id, CountryStatistic.indicator_id, CountryStatistic.reporting_year,
                               CountryStatistic.sex, CountryStatistic.age_group, CountryStatistic.geographic_scope,
                               func.min(CountryStatistic.value_numeric), func.max(CountryStatistic.value_numeric))
                        .where(CountryStatistic.value_numeric.is_not(None))
                        .group_by(CountryStatistic.country_id, CountryStatistic.indicator_id, CountryStatistic.reporting_year,
                                  CountryStatistic.sex, CountryStatistic.age_group, CountryStatistic.geographic_scope)
                        .having(func.count(func.distinct(CountryStatistic.dataset_id)) > 1)).all()
    conflicts = []
    for c, i, y, sex, age, scope, low, high in groups:
        if high and (high - low) / abs(high) > CONFLICT_TOLERANCE:
            conflicts.append({"country_id": c, "indicator_id": i, "year": y, "sex": sex, "age_group": age, "scope": scope,
                              "lowest": float(low), "highest": float(high)})
    out["conflicting_figures"] = conflicts[:200]

    out["approved_sources_without_license_summary"] = [
        {"source_id": s.source_id, "name": s.name} for s in db.scalars(
            select(Source).where(Source.approval_status == "approved", or_(Source.license_summary.is_(None), Source.license_summary == "")))]
    out["statistics_from_unapproved_sources"] = db.scalar(
        select(func.count()).select_from(CountryStatistic).join(SourceDataset, SourceDataset.dataset_id == CountryStatistic.dataset_id)
        .join(Source, Source.source_id == SourceDataset.source_id).where(Source.approval_status != "approved")) or 0

    orgs = list(db.scalars(select(Organization)))
    out["organizations_review_overdue"] = [{"slug": o.slug, "name": o.name, "status": o.verification_status,
                                            "last_reviewed": o.last_reviewed.isoformat() if o.last_reviewed else None}
                                           for o in orgs if o.verification_status == "verified" and charity.review_is_overdue(o, today)]
    out["organizations_unreviewed"] = [{"slug": o.slug, "name": o.name} for o in orgs if o.last_reviewed is None and o.verification_status != "suspended"]
    out["suspended_organizations"] = [{"slug": o.slug, "name": o.name, "reason": o.status_note} for o in orgs if o.verification_status == "suspended"]
    out["open_listing_reports"] = {t: n for t, n in db.execute(select(ListingReport.report_type, func.count()).where(
        ListingReport.status.in_(("new", "in_review"))).group_by(ListingReport.report_type))}
    out["note"] = ("Links are not checked automatically: the server may not reach the sites it links to. "
                   "Broken-link reports from visitors are listed above under open_listing_reports.")
    return out


# --------------------------------------------------------------------------------------------- overview
def overview(db: Session) -> dict:
    def count(model, *where):
        return db.scalar(select(func.count()).select_from(model).where(*where)) or 0

    return {
        "users": {"total": count(User, User.status != "deleted"), "moderators": count(User, User.role == "moderator"),
                  "admins": count(User, User.role == "admin"), "suspended_or_banned": count(User, User.status.in_(("suspended", "banned")))},
        "community": {"posts_published": count(Post, Post.moderation_status == "published"),
                      "held_for_review": count(Post, Post.moderation_status == "held") + count(Comment, Comment.moderation_status == "held"),
                      "open_reports": count(ContentReport, ContentReport.status == "open"),
                      "open_appeals": count(Appeal, Appeal.status == "open")},
        "directory": {"organizations": count(Organization), "verified": count(Organization, Organization.verification_status == "verified"),
                      "open_listing_reports": count(ListingReport, ListingReport.status.in_(("new", "in_review")))},
        "privacy_requests_open": count(PrivacyRequest, PrivacyRequest.status.in_(("new", "in_progress"))),
        "statistics_loaded": count(CountryStatistic),
    }


def platform_health(db: Session, settings: Settings) -> dict:
    try:
        db.execute(text("SELECT 1"))
        database = "ok"
    except Exception:  # noqa: BLE001 - report, don't crash the dashboard
        database = "unreachable"
    return {"database": database, "dialect": db.get_bind().dialect.name, "environment": settings.environment,
            "email_sending_configured": settings.email_enabled, "secure_cookies": settings.secure_cookies,
            "server_time_utc": clock.utcnow().isoformat(timespec="seconds")}
