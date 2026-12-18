"""Sign-up, sign-in and the signed-in person's own account (manual Part VIII and IX)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import accounts, clock
from ..database import get_db
from ..deps import client_of, current_user, limit, same_origin, settings_of, signed_in
from ..errors import ApiError
from ..models import ModerationAction, Appeal
from ..charity import clean_text

router = APIRouter(tags=["accounts"])


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)


class RegisterIn(Strict):
    email: str = Field(max_length=254)
    password: str = Field(max_length=256)
    display_name: str = Field(max_length=60)
    accept_terms: bool


class LoginIn(Strict):
    email: str = Field(max_length=254)
    password: str = Field(max_length=256)


class TokenIn(Strict):
    token: str = Field(min_length=10, max_length=100)


class EmailIn(Strict):
    email: str = Field(max_length=254)


class ResetIn(Strict):
    token: str = Field(min_length=10, max_length=100)
    password: str = Field(max_length=256)


class NameIn(Strict):
    display_name: str = Field(max_length=60)


class PasswordIn(Strict):
    current_password: str = Field(max_length=256)
    new_password: str = Field(max_length=256)


class ChangeEmailIn(Strict):
    password: str = Field(max_length=256)
    new_email: str = Field(max_length=254)


class DeleteIn(Strict):
    password: str = Field(max_length=256)
    delete_content: bool = False


class AppealIn(Strict):
    action_id: int = Field(ge=1)
    message: str = Field(max_length=1000)


def _start_session(response: Response, request: Request, raw: str, session) -> None:
    settings = settings_of(request)
    response.set_cookie(settings.session_cookie_name, raw, max_age=settings.session_lifetime_days * 86400,
                        httponly=True, secure=settings.secure_cookies, samesite="lax", path="/")


def _state(request: Request, current) -> dict:
    settings = settings_of(request)
    return {
        "user": accounts.public_view(settings, current.user) if current else None,
        "csrf_token": current.session.csrf_token if current else None,
        "email_enabled": settings.email_enabled,
    }


@router.get("/auth/me")
def me(request: Request, current=Depends(current_user)) -> dict:
    """Who is signed in (or null), the CSRF token to send with changes, and whether this site can send e-mail."""
    return _state(request, current)


@router.post("/auth/register", status_code=201)
def register(body: RegisterIn, request: Request, response: Response, db: Session = Depends(get_db)) -> dict:
    same_origin(request)
    limit(request, "register", client_of(request))
    settings = settings_of(request)
    user = accounts.register(db, settings, body.email, body.password, body.display_name, body.accept_terms)
    raw, row = accounts.create_session(db, settings, user)
    _start_session(response, request, raw, row)
    return _state(request, accounts.Current(user, row))


@router.post("/auth/login")
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)) -> dict:
    same_origin(request)
    limit(request, "login", client_of(request))
    user, raw, row = accounts.login(db, settings_of(request), body.email, body.password)
    _start_session(response, request, raw, row)
    return _state(request, accounts.Current(user, row))


@router.post("/auth/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db), current=Depends(signed_in)) -> dict:
    accounts.end_session(db, current)
    response.delete_cookie(settings_of(request).session_cookie_name, path="/")
    return {"ok": True}


@router.post("/auth/verify-email")
def verify_email(body: TokenIn, request: Request, db: Session = Depends(get_db)) -> dict:
    same_origin(request)
    limit(request, "token", client_of(request))
    accounts.verify_email(db, body.token)
    return {"ok": True}


@router.post("/auth/resend-verification", status_code=202)
def resend_verification(request: Request, db: Session = Depends(get_db), current=Depends(signed_in)) -> dict:
    limit(request, "forgot", f"u{current.user.user_id}")
    accounts.resend_verification(db, settings_of(request), current.user)
    return {"ok": True}


@router.post("/auth/forgot-password", status_code=202)
def forgot_password(body: EmailIn, request: Request, db: Session = Depends(get_db)) -> dict:
    same_origin(request)
    limit(request, "forgot", client_of(request))
    accounts.forgot_password(db, settings_of(request), body.email)
    return {"ok": True}  # the same answer whether or not the address has an account


@router.post("/auth/reset-password")
def reset_password(body: ResetIn, request: Request, db: Session = Depends(get_db)) -> dict:
    same_origin(request)
    limit(request, "token", client_of(request))
    accounts.reset_password(db, settings_of(request), body.token, body.password)
    return {"ok": True}


# ------------------------------------------------------------------------------------------ own account
@router.post("/account/display-name")
def change_name(body: NameIn, request: Request, db: Session = Depends(get_db), current=Depends(signed_in)) -> dict:
    accounts.change_display_name(db, current.user, body.display_name)
    return _state(request, current)


@router.post("/account/password")
def change_password(body: PasswordIn, request: Request, db: Session = Depends(get_db), current=Depends(signed_in)) -> dict:
    limit(request, "login", f"u{current.user.user_id}")
    accounts.change_password(db, settings_of(request), current, body.current_password, body.new_password)
    return {"ok": True}


@router.post("/account/email")
def change_email(body: ChangeEmailIn, request: Request, db: Session = Depends(get_db), current=Depends(signed_in)) -> dict:
    limit(request, "login", f"u{current.user.user_id}")
    accounts.change_email(db, settings_of(request), current.user, body.password, body.new_email)
    return _state(request, current)


@router.post("/account/sign-out-everywhere")
def sign_out_everywhere(request: Request, response: Response, db: Session = Depends(get_db), current=Depends(signed_in)) -> dict:
    accounts.end_all_sessions(db, current.user.user_id)
    response.delete_cookie(settings_of(request).session_cookie_name, path="/")
    return {"ok": True}


@router.post("/account/delete")
def delete_account(body: DeleteIn, request: Request, response: Response, db: Session = Depends(get_db), current=Depends(signed_in)) -> dict:
    limit(request, "login", f"u{current.user.user_id}")
    accounts.delete_account(db, current.user, body.password, body.delete_content)
    response.delete_cookie(settings_of(request).session_cookie_name, path="/")
    return {"ok": True}


@router.get("/account/export")
def export(request: Request, db: Session = Depends(get_db), current=Depends(signed_in)) -> Response:
    import json

    data = accounts.export_account(db, settings_of(request), current.user)
    return Response(json.dumps(data, ensure_ascii=False, indent=2), media_type="application/json",
                    headers={"Content-Disposition": 'attachment; filename="global-awareness-my-data.json"'})


@router.get("/account/notices")
def notices(db: Session = Depends(get_db), current=Depends(signed_in)) -> dict:
    """Decisions moderators made about this person or their posts, with what can be appealed."""
    uid = current.user.user_id
    appealed = set(db.scalars(select(Appeal.action_id).where(Appeal.user_id == uid)))
    rows = db.scalars(select(ModerationAction).where(ModerationAction.affected_user_id == uid)
                      .order_by(ModerationAction.action_id.desc()).limit(100)).all()
    appealable = {"hide", "remove", "warn", "suspend", "ban"}
    return {"items": [{"action_id": r.action_id, "action": r.action_type, "target_type": r.target_type,
                       "target_id": r.target_id, "reason": r.reason, "created_at": r.created_at.isoformat(),
                       "can_appeal": r.action_type in appealable and r.action_id not in appealed,
                       "appealed": r.action_id in appealed} for r in rows]}


@router.post("/account/appeals", status_code=201)
def appeal(body: AppealIn, request: Request, db: Session = Depends(get_db), current=Depends(signed_in)) -> dict:
    # Allowed even for restricted accounts: an appeal is how a restricted person asks for a second look.
    limit(request, "appeal", f"u{current.user.user_id}")
    action = db.get(ModerationAction, body.action_id)
    if action is None or action.affected_user_id != current.user.user_id:
        raise ApiError("not_found")
    if action.action_type not in {"hide", "remove", "warn", "suspend", "ban"}:
        raise ApiError("appeal_not_allowed")
    if db.scalar(select(Appeal.appeal_id).where(Appeal.user_id == current.user.user_id, Appeal.action_id == action.action_id)):
        raise ApiError("already_appealed")
    message = clean_text(body.message)
    if not 10 <= len(message) <= 1000:
        raise ApiError("request_invalid")
    row = Appeal(user_id=current.user.user_id, action_id=action.action_id, message=message, created_at=clock.utcnow())
    db.add(row)
    db.commit()
    return {"appeal_id": row.appeal_id}
