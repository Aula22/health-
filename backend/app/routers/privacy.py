"""A way to ask for data to be deleted, shown or corrected without signing in (manual Part IX)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from .. import clock
from ..charity import clean_text
from ..database import get_db
from ..deps import client_of, limit, same_origin
from ..errors import ApiError
from ..models import PRIVACY_REQUEST_KINDS, PrivacyRequest
from ..security import normalize_email

router = APIRouter(tags=["privacy"])


class PrivacyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: str = Field(max_length=20)
    contact: str = Field(max_length=254)
    details: str = Field(max_length=2000)
    website: str | None = Field(None, max_length=200)  # honeypot: people never see or fill this field


@router.post("/privacy-requests", status_code=202)
def create(body: PrivacyIn, request: Request, db: Session = Depends(get_db)) -> dict:
    same_origin(request)
    limit(request, "privacy", client_of(request))
    if body.website:
        return {"received": True}  # a bot filled the hidden field: answer as if it worked, store nothing
    contact = normalize_email(body.contact)
    details = clean_text(body.details)
    if body.kind not in PRIVACY_REQUEST_KINDS or contact is None or not 10 <= len(details) <= 1000:
        raise ApiError("request_invalid")
    db.add(PrivacyRequest(kind=body.kind, contact=contact, details=details, created_at=clock.utcnow()))
    db.commit()
    return {"received": True}
