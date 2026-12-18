"""Public discussions: posts, comments, reactions and reader reports (manual Part VIII).

Anyone may read. Writing needs an active, verified account. What happens to a new post or comment:
screening (screening.py) may ask the writer to confirm, or hold it for a moderator; every report from an
account older than a day counts toward an automatic hold after three. Nothing a person wrote is shown with
their e-mail; a deleted account shows as "Deleted user".
"""
from __future__ import annotations

import re
from collections import defaultdict

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import accounts, clock, screening
from .errors import ApiError
from .models import (
    POST_CATEGORIES, REACTION_TYPES, Comment, CommentReaction, ContentReport, Country, ModerationAction, Post, PostReaction, User,
)

MAX_DEPTH = 3
AUTO_HOLD_REPORTS = 3
REPORTER_MIN_AGE_HOURS = 24
EXCERPT = 280
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u200b\u200e\u200f\u202a-\u202e\u2060\u2066-\u2069\ufeff]")


def clean_line(value: str) -> str:
    return re.sub(r"\s+", " ", _CONTROL.sub("", value)).strip()


def clean_body(value: str) -> str:
    text = _CONTROL.sub("", value.replace("\r\n", "\n").replace("\r", "\n"))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(line.rstrip() for line in text.split("\n"))).strip()


def is_staff(user: User | None) -> bool:
    return user is not None and user.role in ("moderator", "admin") and user.status == "active"


def _age_hours(user: User) -> float:
    return (clock.utcnow() - user.created_at).total_seconds() / 3600


# ------------------------------------------------------------------------------------------ rendering
def _authors(db: Session, rows) -> dict[int, User]:
    ids = {r.user_id for r in rows if r.user_id}
    return {u.user_id: u for u in db.scalars(select(User).where(User.user_id.in_(ids)))} if ids else {}


def _author(users: dict[int, User], user_id: int | None) -> dict:
    user = users.get(user_id) if user_id else None
    if user is None or user.status == "deleted":
        return {"name": None, "role": None}
    return {"name": user.display_name, "role": user.role if user.role != "user" else None}


def _reaction_table(kind: str):
    """(model, the column naming what was reacted to) for posts or comments."""
    return (PostReaction, PostReaction.post_id) if kind == "post" else (CommentReaction, CommentReaction.comment_id)


def _reaction_maps(db: Session, kind: str, ids: list[int], viewer: User | None):
    model, column = _reaction_table(kind)
    counts: dict[int, dict[str, int]] = defaultdict(lambda: {t: 0 for t in REACTION_TYPES})
    mine: dict[int, str] = {}
    if ids:
        for target, rtype, n in db.execute(select(column, model.reaction_type, func.count()).where(column.in_(ids)).group_by(column, model.reaction_type)):
            counts[target][rtype] = n
        if viewer is not None:
            for target, rtype in db.execute(select(column, model.reaction_type).where(column.in_(ids), model.user_id == viewer.user_id)):
                mine[target] = rtype
    return counts, mine


def _visible(item, viewer: User | None) -> bool:
    return item.moderation_status == "published" or is_staff(viewer) or (
        viewer is not None and item.user_id == viewer.user_id and item.moderation_status in ("held",))


def render_posts(db: Session, posts: list[Post], viewer: User | None, full: bool = False) -> list[dict]:
    users = _authors(db, posts)
    ids = [p.post_id for p in posts]
    counts, mine = _reaction_maps(db, "post", ids, viewer)
    comment_counts = dict(db.execute(select(Comment.post_id, func.count()).where(
        Comment.post_id.in_(ids), Comment.moderation_status == "published").group_by(Comment.post_id)).all()) if ids else {}
    countries = {c.country_id: c for c in db.scalars(select(Country).where(Country.country_id.in_({p.country_id for p in posts if p.country_id})))} if any(p.country_id for p in posts) else {}
    staff = is_staff(viewer)
    out = []
    for p in posts:
        mine_ = viewer is not None and p.user_id == viewer.user_id
        placeholder = not (p.moderation_status == "published" or staff or (mine_ and p.moderation_status in ("held", "hidden")))
        item = {
            "id": p.post_id, "title": "" if placeholder else p.title,
            "category": p.category,
            "country": {"iso2": countries[p.country_id].iso2, "name": countries[p.country_id].name} if p.country_id in countries else None,
            "author": _author(users, p.user_id), "created_at": p.created_at.isoformat(),
            "edited_at": p.edited_at.isoformat() if p.edited_at else None,
            "status": p.moderation_status, "reactions": counts[p.post_id], "my_reaction": mine.get(p.post_id),
            "comment_count": comment_counts.get(p.post_id, 0),
            "is_mine": viewer is not None and p.user_id == viewer.user_id,
        }
        body = None if placeholder else p.content
        item["content" if full else "excerpt"] = body if full or body is None else (body[:EXCERPT] + ("…" if len(body) > EXCERPT else ""))
        if staff:
            item["screen_flags"] = p.screen_flags.split(",") if p.screen_flags else []
            item["author_id"] = p.user_id
        out.append(item)
    return out


def render_comments(db: Session, comments: list[Comment], viewer: User | None) -> list[dict]:
    users = _authors(db, comments)
    counts, mine = _reaction_maps(db, "comment", [c.comment_id for c in comments], viewer)
    staff = is_staff(viewer)
    by_parent: dict[int | None, list[Comment]] = defaultdict(list)
    for c in comments:
        by_parent[c.parent_comment_id].append(c)

    def has_live_descendant(c: Comment) -> bool:
        return any(_visible(k, viewer) and k.moderation_status == "published" or has_live_descendant(k) for k in by_parent[c.comment_id])

    out = []
    for c in comments:
        if _visible(c, viewer):
            hidden = c.moderation_status in ("hidden", "removed", "deleted_by_author")
        elif c.moderation_status in ("hidden", "removed", "deleted_by_author") and has_live_descendant(c):
            hidden = True  # keep a placeholder so the replies under it still make sense
        else:
            continue
        shown = (not hidden) or staff or (viewer is not None and c.user_id == viewer.user_id and c.moderation_status == "hidden")
        item = {
            "id": c.comment_id, "parent_id": c.parent_comment_id, "author": _author(users, c.user_id) if shown else {"name": None, "role": None},
            "content": c.content if shown else None, "status": c.moderation_status,
            "created_at": c.created_at.isoformat(), "edited_at": c.edited_at.isoformat() if c.edited_at else None,
            "reactions": counts[c.comment_id], "my_reaction": mine.get(c.comment_id),
            "is_mine": viewer is not None and c.user_id == viewer.user_id,
        }
        if staff:
            item["screen_flags"] = c.screen_flags.split(",") if c.screen_flags else []
            item["author_id"] = c.user_id
        out.append(item)
    return out


# ---------------------------------------------------------------------------------------------- reading
def list_posts(db: Session, viewer: User | None, category: str | None, country: str | None, q: str | None,
               limit: int, offset: int) -> tuple[int, list[dict]]:
    stmt = select(Post).where(Post.moderation_status == "published")
    if category:
        stmt = stmt.where(Post.category == category)
    if country:
        stmt = stmt.join(Country, Country.country_id == Post.country_id).where(Country.iso2 == country)
    if q:
        like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        stmt = stmt.where(or_(Post.title.ilike(like, escape="\\"), Post.content.ilike(like, escape="\\")))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(Post.created_at.desc(), Post.post_id.desc()).limit(limit).offset(offset)).all()
    return total, render_posts(db, list(rows), viewer)


def get_post(db: Session, post_id: int, viewer: User | None) -> Post:
    post = db.get(Post, post_id)
    if post is None or not (post.moderation_status == "published" or is_staff(viewer)
                            or (viewer is not None and post.user_id == viewer.user_id and post.moderation_status != "removed")):
        raise ApiError("not_found")
    return post


def post_comments(db: Session, post: Post, viewer: User | None) -> list[dict]:
    rows = db.scalars(select(Comment).where(Comment.post_id == post.post_id).order_by(Comment.created_at, Comment.comment_id)).all()
    return render_comments(db, list(rows), viewer)


# ---------------------------------------------------------------------------------------------- writing
def _apply_screen(item, result: screening.Screen, confirm: bool) -> None:
    if result.level == "warn" and not confirm:
        raise ApiError("needs_confirmation", flags=result.flags)
    item.moderation_status = "held" if result.level == "hold" else "published"
    item.screen_flags = ",".join(result.flags) or None


def create_post(db: Session, user: User, title: str, content: str, category: str, country: str | None, confirm: bool) -> Post:
    title, content = clean_line(title), clean_body(content)
    if category not in POST_CATEGORIES:
        raise ApiError("category_invalid")
    if not 5 <= len(title) <= 150:
        raise ApiError("title_invalid")
    if not 10 <= len(content) <= 10000:
        raise ApiError("content_invalid")
    country_id = None
    if country:
        country_id = db.scalar(select(Country.country_id).where(Country.iso2 == country.upper()))
        if country_id is None:
            raise ApiError("country_invalid")
    post = Post(user_id=user.user_id, title=title, content=content, category=category, country_id=country_id,
                created_at=clock.utcnow(), updated_at=clock.utcnow())
    _apply_screen(post, screening.screen(f"{title}\n{content}", _age_hours(user)), confirm)
    db.add(post)
    db.commit()
    return post


def edit_post(db: Session, user: User, post_id: int, title: str, content: str, confirm: bool) -> Post:
    post = db.get(Post, post_id)
    if post is None or post.user_id != user.user_id or post.moderation_status in ("removed", "deleted_by_author"):
        raise ApiError("not_found")
    if post.moderation_status == "hidden":
        raise ApiError("forbidden")  # a moderator hid it; the author can appeal instead of rewriting around the decision
    title, content = clean_line(title), clean_body(content)
    if not 5 <= len(title) <= 150:
        raise ApiError("title_invalid")
    if not 10 <= len(content) <= 10000:
        raise ApiError("content_invalid")
    _apply_screen(post, screening.screen(f"{title}\n{content}", _age_hours(user)), confirm)
    post.title, post.content, post.edited_at, post.updated_at = title, content, clock.utcnow(), clock.utcnow()
    db.commit()
    return post


def delete_own(db: Session, user: User, kind: str, item_id: int) -> None:
    item = db.get(Post if kind == "post" else Comment, item_id)
    if item is None or item.user_id != user.user_id or item.moderation_status in ("removed", "deleted_by_author"):
        raise ApiError("not_found")
    item.content, item.moderation_status, item.screen_flags, item.updated_at = "[deleted by its author]", "deleted_by_author", None, clock.utcnow()
    if kind == "post":
        item.title = "[deleted]"
    db.commit()


def _depth(db: Session, comment: Comment) -> int:
    depth, node = 1, comment
    while node.parent_comment_id is not None and depth <= MAX_DEPTH + 1:
        node = db.get(Comment, node.parent_comment_id)
        depth += 1
    return depth


def create_comment(db: Session, user: User, post_id: int, parent_id: int | None, content: str, confirm: bool) -> Comment:
    post = db.get(Post, post_id)
    if post is None or post.moderation_status != "published":
        raise ApiError("not_found")
    content = clean_body(content)
    if not 2 <= len(content) <= 3000:
        raise ApiError("comment_invalid")
    if parent_id is not None:
        parent = db.get(Comment, parent_id)
        if parent is None or parent.post_id != post_id or parent.moderation_status != "published":
            raise ApiError("not_found")
        if _depth(db, parent) >= MAX_DEPTH:
            raise ApiError("nested_too_deep")
    comment = Comment(post_id=post_id, user_id=user.user_id, parent_comment_id=parent_id, content=content,
                      created_at=clock.utcnow(), updated_at=clock.utcnow())
    _apply_screen(comment, screening.screen(content, _age_hours(user)), confirm)
    db.add(comment)
    db.commit()
    return comment


def edit_comment(db: Session, user: User, comment_id: int, content: str, confirm: bool) -> Comment:
    comment = db.get(Comment, comment_id)
    if comment is None or comment.user_id != user.user_id or comment.moderation_status in ("removed", "deleted_by_author"):
        raise ApiError("not_found")
    if comment.moderation_status == "hidden":
        raise ApiError("forbidden")
    content = clean_body(content)
    if not 2 <= len(content) <= 3000:
        raise ApiError("comment_invalid")
    _apply_screen(comment, screening.screen(content, _age_hours(user)), confirm)
    comment.content, comment.edited_at, comment.updated_at = content, clock.utcnow(), clock.utcnow()
    db.commit()
    return comment


# ---------------------------------------------------------------------------------- reactions, reports
def _target(db: Session, kind: str, item_id: int, viewer: User | None):
    item = db.get(Post if kind == "post" else Comment, item_id)
    if item is None or item.moderation_status != "published":
        raise ApiError("not_found")
    return item


def react(db: Session, user: User, kind: str, item_id: int, reaction: str) -> None:
    if reaction not in REACTION_TYPES:
        raise ApiError("reaction_invalid")
    item = _target(db, kind, item_id, user)
    if item.user_id == user.user_id:
        raise ApiError("own_content")
    model, column = _reaction_table(kind)
    existing = db.scalar(select(model).where(model.user_id == user.user_id, column == item_id))
    if existing is not None:
        existing.reaction_type = reaction
    else:
        target = {"post_id": item_id} if kind == "post" else {"comment_id": item_id}
        db.add(model(user_id=user.user_id, reaction_type=reaction, created_at=clock.utcnow(), **target))
    try:
        db.commit()
    except IntegrityError:  # two quick clicks: the other one won
        db.rollback()


def unreact(db: Session, user: User, kind: str, item_id: int) -> None:
    model, column = _reaction_table(kind)
    existing = db.scalar(select(model).where(model.user_id == user.user_id, column == item_id))
    if existing is not None:
        db.delete(existing)
        db.commit()


def report(db: Session, user: User, kind: str, item_id: int, reason: str, details: str | None) -> ContentReport:
    item = _target(db, kind, item_id, user)
    if item.user_id == user.user_id:
        raise ApiError("own_content")
    detail = clean_line(details)[:500] if details else None
    row = ContentReport(reporter_user_id=user.user_id, content_type=kind, content_id=item_id, report_reason=reason,
                        details=detail or None, created_at=clock.utcnow())
    db.add(row)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ApiError("already_reported") from None
    # Three different accounts (each at least a day old) are enough to take it out of view until a person looks.
    cutoff = clock.utcnow() - __import__("datetime").timedelta(hours=REPORTER_MIN_AGE_HOURS)
    distinct = db.scalar(select(func.count(func.distinct(ContentReport.reporter_user_id))).join(
        User, User.user_id == ContentReport.reporter_user_id).where(
        ContentReport.content_type == kind, ContentReport.content_id == item_id, ContentReport.status == "open",
        User.created_at <= cutoff)) or 0
    if distinct >= AUTO_HOLD_REPORTS and item.moderation_status == "published":
        item.moderation_status = "held"
        db.add(ModerationAction(moderator_id=None, target_type=kind, target_id=item_id, affected_user_id=item.user_id,
                                action_type="hide", reason=f"Held automatically after {AUTO_HOLD_REPORTS} reports; waiting for a moderator.",
                                created_at=clock.utcnow()))
        db.commit()
    return row
