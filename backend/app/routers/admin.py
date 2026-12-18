"""The administrator dashboard API. Administrators only; changes are logged."""
from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from .. import accounts, admin as service, charity, moderation
from ..database import get_db
from ..deps import admin, settings_of
from ..errors import ApiError
from ..models import CHECK_OUTCOMES, CHECK_TYPES, USER_ROLES, USER_STATUSES

router = APIRouter(prefix="/admin", tags=["admin"])
Id = Annotated[int, Path(ge=1, le=2_000_000_000)]
Slug = Annotated[str, Path(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=80)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RoleIn(Strict):
    role: str = Field(max_length=20)
    reason: str = Field(max_length=1000)


class StatusIn(Strict):
    status: str = Field(max_length=30)
    note: str | None = Field(None, max_length=1000)


class CheckIn(Strict):
    check_type: str = Field(max_length=40)
    outcome: str = Field(max_length=20)
    evidence_url: str | None = Field(None, max_length=500)
    note: str | None = Field(None, max_length=1000)


class ReportHandleIn(Strict):
    status: Literal["in_review", "resolved", "dismissed"]
    note: str | None = Field(None, max_length=1000)


class PrivacyHandleIn(Strict):
    status: Literal["in_progress", "done", "declined"]


def _actor(current) -> str:
    return f"user:{current.user.user_id}"


@router.get("/overview")
def overview(db: Session = Depends(get_db), current=Depends(admin)) -> dict:
    return service.overview(db)


@router.get("/health")
def health(request: Request, db: Session = Depends(get_db), current=Depends(admin)) -> dict:
    return service.platform_health(db, settings_of(request))


@router.get("/users")
def users(q: Annotated[str | None, Query(max_length=40)] = None, role: Annotated[str | None, Query(max_length=20)] = None,
          status: Annotated[str | None, Query(max_length=20)] = None,
          limit: Annotated[int, Query(ge=1, le=100)] = 50, offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
          db: Session = Depends(get_db), current=Depends(admin)) -> dict:
    if (role and role not in USER_ROLES) or (status and status not in USER_STATUSES):
        raise ApiError("request_invalid")
    return service.list_users(db, q, role, status, limit, offset)


@router.get("/users/{user_id}")
def user(user_id: Id, db: Session = Depends(get_db), current=Depends(admin)) -> dict:
    return service.user_detail(db, current.user, user_id)


@router.post("/users/{user_id}/role")
def role(body: RoleIn, user_id: Id, db: Session = Depends(get_db), current=Depends(admin)) -> dict:
    moderation.set_role(db, current.user, user_id, body.role, body.reason, accounts.admin_count)
    return {"ok": True}


@router.get("/organizations")
def organizations(db: Session = Depends(get_db), current=Depends(admin)) -> dict:
    return {"items": service.list_organizations(db)}


@router.post("/organizations/{slug}/status")
def organization_status(body: StatusIn, slug: Slug, db: Session = Depends(get_db), current=Depends(admin)) -> dict:
    org = service.charity_call(charity.set_status, db, slug, body.status, _actor(current), body.note)
    return {"status": org.verification_status}


@router.post("/organizations/{slug}/checks", status_code=201)
def organization_check(body: CheckIn, slug: Slug, db: Session = Depends(get_db), current=Depends(admin)) -> dict:
    if body.check_type not in CHECK_TYPES or body.outcome not in CHECK_OUTCOMES:
        raise ApiError("request_invalid")
    service.charity_call(charity.record_check, db, slug, body.check_type, body.outcome, _actor(current), body.evidence_url, body.note)
    return {"ok": True}


@router.get("/listing-reports")
def listing_reports(status: Annotated[str | None, Query(max_length=20)] = None, db: Session = Depends(get_db),
                    current=Depends(admin)) -> dict:
    rows = service.charity_call(charity.list_reports, db, status)
    return {"items": [{"report_id": r.report_id, "organization_id": r.organization_id, "type": r.report_type, "message": r.message,
                       "status": r.status, "created_at": r.created_at.isoformat(), "resolution_note": r.resolution_note} for r in rows]}


@router.post("/listing-reports/{report_id}")
def handle_listing_report(body: ReportHandleIn, report_id: Id, db: Session = Depends(get_db), current=Depends(admin)) -> dict:
    service.charity_call(charity.handle_report, db, report_id, body.status, _actor(current), body.note)
    return {"ok": True}


@router.get("/privacy-requests")
def privacy_requests(status: Annotated[str | None, Query(max_length=20)] = None, db: Session = Depends(get_db),
                     current=Depends(admin)) -> dict:
    return {"items": service.list_privacy_requests(db, status)}


@router.post("/privacy-requests/{request_id}")
def handle_privacy_request(body: PrivacyHandleIn, request_id: Id, db: Session = Depends(get_db), current=Depends(admin)) -> dict:
    service.handle_privacy_request(db, current.user, request_id, body.status)
    return {"ok": True}


@router.get("/audit")
def audit(db: Session = Depends(get_db), current=Depends(admin)) -> dict:
    return service.audit_trail(db)


@router.get("/data-review")
def data_review(db: Session = Depends(get_db), current=Depends(admin)) -> dict:
    return service.data_review(db)
