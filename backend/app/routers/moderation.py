"""Moderator tools: the review queue, decisions, sanctions and appeals. Moderators and administrators only."""
from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from .. import moderation
from ..database import get_db
from ..deps import moderator

router = APIRouter(prefix="/moderation", tags=["moderation"])
Id = Annotated[int, Path(ge=1, le=2_000_000_000)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ActionIn(Strict):
    action: str = Field(max_length=20)
    reason: str = Field(max_length=1000)


class ResolveIn(Strict):
    outcome: str = Field(max_length=20)
    note: str = Field(max_length=1000)


class SanctionIn(Strict):
    action: str = Field(max_length=20)
    reason: str = Field(max_length=1000)
    days: int | None = Field(None, ge=1, le=3650)


class DecideIn(Strict):
    decision: str = Field(max_length=20)
    note: str = Field(max_length=1000)


@router.get("/queue")
def queue(db: Session = Depends(get_db), current=Depends(moderator)) -> dict:
    return moderation.queue(db, current.user)


@router.post("/content/{kind}/{item_id}/action")
def content_action(body: ActionIn, kind: Literal["post", "comment"], item_id: Id,
                   db: Session = Depends(get_db), current=Depends(moderator)) -> dict:
    return moderation.act_on_content(db, current.user, kind, item_id, body.action, body.reason)


@router.post("/reports/{report_id}/resolve")
def resolve(body: ResolveIn, report_id: Id, db: Session = Depends(get_db), current=Depends(moderator)) -> dict:
    moderation.resolve_report(db, current.user, report_id, body.outcome, body.note)
    return {"ok": True}


@router.post("/users/{user_id}/sanction")
def sanction(body: SanctionIn, user_id: Id, db: Session = Depends(get_db), current=Depends(moderator)) -> dict:
    return moderation.sanction(db, current.user, user_id, body.action, body.reason, body.days)


@router.get("/appeals")
def appeals(status: Annotated[Literal["open", "upheld", "overturned"], Query()] = "open",
            db: Session = Depends(get_db), current=Depends(moderator)) -> dict:
    return {"items": moderation.list_appeals(db, status, current.user)}


@router.post("/appeals/{appeal_id}/decide")
def decide(body: DecideIn, appeal_id: Id, db: Session = Depends(get_db), current=Depends(moderator)) -> dict:
    moderation.decide_appeal(db, current.user, appeal_id, body.decision, body.note)
    return {"ok": True}


@router.get("/actions")
def actions(db: Session = Depends(get_db), current=Depends(moderator)) -> dict:
    return {"items": moderation.recent_actions(db)}
