"""Public discussions. Reading needs no account; writing needs a signed-in, verified, active one."""
from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from .. import accounts, community
from ..database import get_db
from ..deps import current_user, limit, signed_in, writer
from ..errors import ApiError
from ..models import CONTENT_REPORT_REASONS, POST_CATEGORIES, REACTION_TYPES

router = APIRouter(prefix="/community", tags=["community"])

ItemId = Annotated[int, Path(ge=1, le=2_000_000_000)]
Kind = Literal["posts", "comments"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PostIn(Strict):
    title: str = Field(max_length=400)
    content: str = Field(max_length=30000)
    category: str = Field(max_length=40)
    country: str | None = Field(None, max_length=2)
    confirm: bool = False


class PostEdit(Strict):
    title: str = Field(max_length=400)
    content: str = Field(max_length=30000)
    confirm: bool = False


class CommentIn(Strict):
    content: str = Field(max_length=10000)
    parent_id: int | None = Field(None, ge=1)
    confirm: bool = False


class CommentEdit(Strict):
    content: str = Field(max_length=10000)
    confirm: bool = False


class ReactionIn(Strict):
    reaction: str = Field(max_length=20)


class ReportIn(Strict):
    reason: str = Field(max_length=40)
    details: str | None = Field(None, max_length=1500)


def _viewer(current: accounts.Current | None):
    return current.user if current else None


@router.get("/categories")
def categories() -> dict:
    return {"categories": list(POST_CATEGORIES), "reactions": list(REACTION_TYPES), "report_reasons": list(CONTENT_REPORT_REASONS)}


@router.get("/posts")
def list_posts(category: Annotated[str | None, Query(max_length=40)] = None,
               country: Annotated[str | None, Query(pattern=r"^[A-Za-z]{2}$")] = None,
               q: Annotated[str | None, Query(max_length=80)] = None,
               limit_: Annotated[int, Query(alias="limit", ge=1, le=20)] = 20,
               offset: Annotated[int, Query(ge=0, le=100000)] = 0,
               db: Session = Depends(get_db), current=Depends(current_user)) -> dict:
    if category is not None and category not in POST_CATEGORIES:
        raise ApiError("category_invalid")
    total, items = community.list_posts(db, _viewer(current), category, country.upper() if country else None, q, limit_, offset)
    return {"total": total, "items": items}


@router.get("/posts/{post_id}")
def get_post(post_id: ItemId, db: Session = Depends(get_db), current=Depends(current_user)) -> dict:
    viewer = _viewer(current)
    post = community.get_post(db, post_id, viewer)
    return {"post": community.render_posts(db, [post], viewer, full=True)[0],
            "comments": community.post_comments(db, post, viewer)}


@router.post("/posts", status_code=201)
def create_post(body: PostIn, request: Request, db: Session = Depends(get_db), current=Depends(writer)) -> dict:
    limit(request, "post", f"u{current.user.user_id}")
    post = community.create_post(db, current.user, body.title, body.content, body.category, body.country, body.confirm)
    return {"post": community.render_posts(db, [post], current.user, full=True)[0]}


@router.put("/posts/{post_id}")
def edit_post(body: PostEdit, request: Request, post_id: ItemId, db: Session = Depends(get_db), current=Depends(writer)) -> dict:
    limit(request, "post", f"u{current.user.user_id}")
    post = community.edit_post(db, current.user, post_id, body.title, body.content, body.confirm)
    return {"post": community.render_posts(db, [post], current.user, full=True)[0]}


@router.delete("/posts/{post_id}")
def delete_post(post_id: ItemId, db: Session = Depends(get_db), current=Depends(signed_in)) -> dict:
    community.delete_own(db, current.user, "post", post_id)
    return {"ok": True}


@router.post("/posts/{post_id}/comments", status_code=201)
def create_comment(body: CommentIn, request: Request, post_id: ItemId, db: Session = Depends(get_db), current=Depends(writer)) -> dict:
    limit(request, "comment", f"u{current.user.user_id}")
    comment = community.create_comment(db, current.user, post_id, body.parent_id, body.content, body.confirm)
    return {"comment": next(c for c in community.render_comments(db, [comment], current.user))}


@router.put("/comments/{comment_id}")
def edit_comment(body: CommentEdit, request: Request, comment_id: ItemId, db: Session = Depends(get_db), current=Depends(writer)) -> dict:
    limit(request, "comment", f"u{current.user.user_id}")
    comment = community.edit_comment(db, current.user, comment_id, body.content, body.confirm)
    return {"comment": next(c for c in community.render_comments(db, [comment], current.user))}


@router.delete("/comments/{comment_id}")
def delete_comment(comment_id: ItemId, db: Session = Depends(get_db), current=Depends(signed_in)) -> dict:
    community.delete_own(db, current.user, "comment", comment_id)
    return {"ok": True}


@router.put("/{kind}/{item_id}/reaction")
def react(body: ReactionIn, request: Request, kind: Kind, item_id: ItemId, db: Session = Depends(get_db), current=Depends(writer)) -> dict:
    limit(request, "reaction", f"u{current.user.user_id}")
    community.react(db, current.user, kind[:-1], item_id, body.reaction)
    return {"ok": True}


@router.delete("/{kind}/{item_id}/reaction")
def unreact(kind: Kind, item_id: ItemId, db: Session = Depends(get_db), current=Depends(signed_in)) -> dict:
    community.unreact(db, current.user, kind[:-1], item_id)
    return {"ok": True}


@router.post("/{kind}/{item_id}/reports", status_code=201)
def report(body: ReportIn, request: Request, kind: Kind, item_id: ItemId, db: Session = Depends(get_db), current=Depends(writer)) -> dict:
    limit(request, "content_report", f"u{current.user.user_id}")
    if body.reason not in CONTENT_REPORT_REASONS:
        raise ApiError("request_invalid")
    community.report(db, current.user, kind[:-1], item_id, body.reason, body.details)
    return {"received": True}
