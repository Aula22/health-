"""Deliberate-breakage ("mutation") checks for the account and community code.

Each entry breaks ONE rule in a throw-away copy of `backend/` (the real files are never touched) and runs the tests that
are supposed to protect that rule. A mutation is CAUGHT when at least one of those tests fails, and SURVIVED when they
all still pass, which would mean the rule is not really tested. Run from the repository root:

    python tools/mutation_check.py            # all of them (about 10 minutes)
    python tools/mutation_check.py csrf       # only mutations whose id contains "csrf"

Exit status is 1 if any mutation survived or an edit no longer matches the source (so the list cannot go stale unnoticed).
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

ACCOUNTS = ["tests/test_accounts_api.py", "tests/test_account_email.py"]
COMMUNITY = ["tests/test_community_api.py", "tests/test_community_database.py"]
MODERATION = ["tests/test_moderation_api.py", "tests/test_community_api.py"]
ADMIN = ["tests/test_admin_api.py"]
SCREEN = ["tests/test_screening.py", "tests/test_community_api.py"]
RETENTION = ["tests/test_retention.py"]
HARDENING = ["tests/test_security.py", "tests/test_low_bandwidth.py"]
ALL_ACCOUNT_SIDE = ACCOUNTS + COMMUNITY + MODERATION + ADMIN

# (id, file under backend/, text to find (exactly once), replacement, tests that must notice)
MUTATIONS: list[tuple[str, str, str, str, list[str]]] = [
    # ---- sessions and sign-in -----------------------------------------------------------------------------
    ("session-never-expires", "app/accounts.py", "    if row.expires_at <= now or row.last_seen_at + dt.timedelta(days=settings.session_idle_days) <= now:", "    if False:", ACCOUNTS),
    ("session-no-absolute-limit", "app/accounts.py", "if row.expires_at <= now or row.last_seen_at", "if row.last_seen_at", ACCOUNTS),
    ("session-no-idle-limit", "app/accounts.py", " or row.last_seen_at + dt.timedelta(days=settings.session_idle_days) <= now:", ":", ACCOUNTS),
    ("session-count-unlimited", "app/accounts.py", ".offset(MAX_SESSIONS_PER_USER - 1)", ".offset(MAX_SESSIONS_PER_USER + 100)", ACCOUNTS),
    ("login-no-lockout-check", "app/accounts.py", '    if user.locked_until and user.locked_until > now:\n        raise ApiError("account_locked")\n', "", ACCOUNTS),
    ("login-failures-not-counted", "app/accounts.py", "        user.failed_logins += 1", "        user.failed_logins += 0", ACCOUNTS),
    ("login-success-keeps-failures", "app/accounts.py", "    user.failed_logins, user.locked_until = 0, None\n    if not settings.insecure_fast_password_hash", "    if not settings.insecure_fast_password_hash", ACCOUNTS),
    ("login-unknown-email-differs", "app/accounts.py", '# same work as a real check\n        raise ApiError("bad_credentials")', '# same work as a real check\n        raise ApiError("email_invalid")', ACCOUNTS),
    ("login-wrong-password-accepted", "app/security.py", "    except (VerificationError, InvalidHashError):\n        return False\n\n\ndef needs_rehash", "    except (VerificationError, InvalidHashError):\n        return True\n\n\ndef needs_rehash", ACCOUNTS),
    ("password-min-length-dropped", "app/security.py", "PASSWORD_MIN, PASSWORD_MAX = 10, 128", "PASSWORD_MIN, PASSWORD_MAX = 1, 128", ACCOUNTS),
    ("register-terms-not-needed", "app/accounts.py", '    if not accepted:\n        raise ApiError("terms_not_accepted")\n', "", ACCOUNTS),
    ("register-password-not-checked", "app/accounts.py", "    problem = security.check_password(password, clean_email, name)\n    if problem:\n        raise ApiError(problem)\n    key = security.name_key(name)", "    key = security.name_key(name)", ACCOUNTS),
    # ---- password and account changes ---------------------------------------------------------------------
    ("change-password-old-not-needed", "app/accounts.py", "    _require_password(user, old)\n    problem = security.check_password(new", "    problem = security.check_password(new", ACCOUNTS),
    ("change-password-keeps-other-sessions", "app/accounts.py", "    end_all_sessions(db, user.user_id, except_session_id=current.session.session_id)", "    pass", ACCOUNTS),
    ("reset-password-keeps-sessions", "app/accounts.py", "    end_all_sessions(db, user.user_id)\n", "    pass\n", ACCOUNTS),
    ("email-token-reusable", "app/accounts.py", "row is None or row.used_at is not None or row.expires_at <= now", "row is None or row.expires_at <= now", ACCOUNTS),
    ("email-token-never-expires", "app/accounts.py", "row is None or row.used_at is not None or row.expires_at <= now", "row is None or row.used_at is not None", ACCOUNTS),
    ("change-email-keeps-verified", "app/accounts.py", "    user.email, user.email_verified_at = clean, None", "    user.email = clean", ACCOUNTS),
    ("delete-account-no-password", "app/accounts.py", '    _require_password(user, password)\n    if user.role == "admin" and admin_count(db) <= 1:', '    if user.role == "admin" and admin_count(db) <= 1:', ACCOUNTS),
    ("delete-account-keeps-sessions", "app/accounts.py", "    db.execute(delete(UserSession).where(UserSession.user_id == uid))\n    user.email = user.password_hash = None", "    user.email = user.password_hash = None", ACCOUNTS),
    ("delete-account-keeps-email", "app/accounts.py", "    user.email = user.password_hash = None", "    user.password_hash = None", ACCOUNTS),
    # ---- who may do what ----------------------------------------------------------------------------------
    ("csrf-not-checked", "app/deps.py", '        if not sent or not same_secret(sent, current.session.csrf_token):\n            raise ApiError("csrf_failed")', "        pass", ALL_ACCOUNT_SIDE),
    ("csrf-any-value-accepted", "app/deps.py", "        if not sent or not same_secret(sent, current.session.csrf_token):", "        if not sent:", ALL_ACCOUNT_SIDE),
    ("origin-header-ignored", "app/deps.py", '    if origin is None:\n        return True\n', "    return True\n", ACCOUNTS),
    ("origin-any-site-allowed", "app/deps.py", '    return urlparse(origin).netloc == request.headers.get("host", "")', "    return True", ACCOUNTS),
    ("moderator-check-removed", "app/deps.py", 'if current.user.role not in ("moderator", "admin") or current.user.status != "active":', "if False:", MODERATION),
    ("admin-check-removed", "app/deps.py", 'if current.user.role != "admin" or current.user.status != "active":', "if False:", ADMIN),
    ("admin-suspended-still-admin", "app/deps.py", 'if current.user.role != "admin" or current.user.status != "active":', 'if current.user.role != "admin":', ADMIN + MODERATION),
    ("suspended-can-write", "app/deps.py", '    if accounts.is_restricted(current.user):\n        raise ApiError("account_restricted")', "    pass", COMMUNITY + MODERATION),
    ("unverified-can-write", "app/deps.py", "    if accounts.needs_verification(settings, current.user):", "    if False:", ACCOUNTS + COMMUNITY),
    # ---- community ----------------------------------------------------------------------------------------
    ("list-shows-unpublished", "app/community.py", 'stmt = select(Post).where(Post.moderation_status == "published")', "stmt = select(Post)", COMMUNITY + MODERATION),
    ("held-post-readable-by-anyone", "app/community.py", 'if post is None or not (post.moderation_status == "published" or is_staff(viewer)', "if post is None or not (True or is_staff(viewer)", COMMUNITY + MODERATION),
    ("react-to-own-post", "app/community.py", '    if item.user_id == user.user_id:\n        raise ApiError("own_content")\n    model, column', "    model, column", COMMUNITY),
    ("report-own-post", "app/community.py", '    if item.user_id == user.user_id:\n        raise ApiError("own_content")\n    detail', "    detail", COMMUNITY),
    ("reports-never-hold", "app/community.py", "AUTO_HOLD_REPORTS = 3", "AUTO_HOLD_REPORTS = 100", COMMUNITY),
    ("new-accounts-reports-count", "app/community.py", "REPORTER_MIN_AGE_HOURS = 24", "REPORTER_MIN_AGE_HOURS = 0", COMMUNITY),
    ("edit-someone-elses-post", "app/community.py", 'if post is None or post.user_id != user.user_id or post.moderation_status in ("removed", "deleted_by_author"):\n        raise ApiError("not_found")\n    if post.moderation_status == "hidden":', 'if post is None or post.moderation_status in ("removed", "deleted_by_author"):\n        raise ApiError("not_found")\n    if post.moderation_status == "hidden":', COMMUNITY),
    ("delete-someone-elses-item", "app/community.py", 'if item is None or item.user_id != user.user_id or item.moderation_status in ("removed", "deleted_by_author"):\n        raise ApiError("not_found")\n    item.content', 'if item is None or item.moderation_status in ("removed", "deleted_by_author"):\n        raise ApiError("not_found")\n    item.content', COMMUNITY),
    ("author-email-leaks", "app/community.py", 'return {"name": user.display_name, "role": user.role if user.role != "user" else None}', 'return {"name": user.display_name, "email": user.email, "role": user.role if user.role != "user" else None}', COMMUNITY),
    ("author-id-shown-to-everyone", "app/community.py", '            item["author_id"] = p.user_id', '        item["author_id"] = p.user_id', COMMUNITY),
    ("comment-depth-unlimited", "app/community.py", "if _depth(db, parent) >= MAX_DEPTH:", "if _depth(db, parent) >= 100:", COMMUNITY),
    ("comment-on-hidden-post", "app/community.py", '    if post is None or post.moderation_status != "published":\n        raise ApiError("not_found")\n    content = clean_body(content)', '    if post is None:\n        raise ApiError("not_found")\n    content = clean_body(content)', COMMUNITY),
    ("warning-needs-no-confirmation", "app/community.py", 'if result.level == "warn" and not confirm:', "if False:", SCREEN),
    ("hold-result-published-anyway", "app/community.py", 'item.moderation_status = "held" if result.level == "hold" else "published"', 'item.moderation_status = "published"', SCREEN),
    # ---- moderation ---------------------------------------------------------------------------------------
    ("moderator-can-act-on-self", "app/moderation.py", '    if target.user_id == actor.user_id:\n        raise ApiError("cannot_act_on_self")\n', "", MODERATION),
    ("moderator-can-act-on-staff", "app/moderation.py", 'if target.role != "user" and actor.role != "admin":', "if False:", MODERATION),
    ("moderator-can-ban", "app/moderation.py", 'if action in ("ban", "unban") and staff.role != "admin":', "if False:", MODERATION),
    ("moderator-suspends-for-a-year", "app/moderation.py", "limit_days = MAX_SUSPEND_DAYS if staff.role == \"admin\" else MAX_MOD_SUSPEND_DAYS", "limit_days = MAX_SUSPEND_DAYS", MODERATION),
    ("decision-needs-no-reason", "app/moderation.py", "if not 5 <= len(text) <= 500:", "if False:", MODERATION),
    ("own-decision-appealed-to-self", "app/moderation.py", 'if action is not None and action.moderator_id == staff.user_id and staff.role != "admin":', "if False:", MODERATION),
    ("overturned-appeal-restores-nothing", "app/moderation.py", '                item.moderation_status = "published"\n                _record(db, staff, action.target_type', "                _record(db, staff, action.target_type", MODERATION),
    ("last-admin-can-be-demoted", "app/moderation.py", 'if target.role == "admin" and role != "admin" and admin_count(db) <= 1:', "if False:", MODERATION + ADMIN),
    ("admin-can-demote-self", "app/moderation.py", '    if target.user_id == admin_user.user_id:\n        raise ApiError("cannot_act_on_self")\n    if target.role == "admin"', '    if target.role == "admin"', MODERATION + ADMIN),
    ("content-decision-not-recorded", "app/moderation.py", "    _record(db, staff, kind, item_id, item.user_id, action, reason)\n    outcome", "    outcome", MODERATION),
    # ---- automatic screening ------------------------------------------------------------------------------
    ("threat-only-warns", "app/screening.py", '("threat", "hold",', '("threat", "warn",', SCREEN),
    ("contact-details-only-warn", "app/screening.py", '("personal_details", "hold",', '("personal_details", "warn",', SCREEN),
    ("new-account-links-allowed", "app/screening.py", "if links and account_age_hours < 24:", "if False:", SCREEN),
    ("many-links-allowed", "app/screening.py", "if len(links) >= 4:", "if len(links) >= 400:", SCREEN),
    ("shouting-never-flagged", "app/screening.py", "/ len(letters) > 0.7:", "/ len(letters) > 2:", SCREEN),
    ("link-shorteners-allowed", "app/screening.py", "(bit\\.ly|tinyurl\\.com|", "(tinyurl\\.com|", SCREEN),
    # ---- administrators and privacy -----------------------------------------------------------------------
    ("emails-unmasked-in-lists", "app/admin.py", "return f\"{local[:1]}{'*' * max(2, min(len(local) - 1, 6))}@{domain}\"", "return email", ADMIN),
    ("viewing-an-address-not-logged", "app/admin.py", '    charity.audit(db, f"user:{admin_user.user_id}", "user.view", "user", user_id, "viewed full account details")\n', "", ADMIN),
    ("privacy-request-contact-kept", "app/admin.py", '        row.contact, row.details = "[erased]", "[erased after handling]"', "        pass", ADMIN),
    ("privacy-honeypot-ignored", "app/routers/privacy.py", "    if body.website:\n        return {\"received\": True}", "    if False:\n        return {\"received\": True}", ADMIN),
    ("private-answers-cacheable", "app/main.py", '            response.headers["Cache-Control"] = "no-store"', "            pass", ACCOUNTS),
    # ---- hardening (Phase 6) -----------------------------------------------------------------------------
    ("body-limit-removed", "app/main.py", "    app.add_middleware(BodyLimit, max_bytes=settings.max_request_bytes)\n", "", HARDENING),
    ("body-limit-ignores-chunked-bodies", "app/middleware.py", "                if seen > self.max_bytes:", "                if False:", HARDENING),
    ("body-limit-ignores-declared-length", "app/middleware.py", "if declared.isdigit() and int(declared) > self.max_bytes:", "if False:", HARDENING),
    ("gzip-private-answers", "app/middleware.py", 'if scope["type"] == "http" and scope["path"].startswith(self.private_prefixes):', "if False:", HARDENING),
    ("gzip-removed", "app/main.py", "    app.add_middleware(SelectiveGZip, private_prefixes=PRIVATE_PREFIXES)\n", "", HARDENING),
    ("origin-check-removed", "app/main.py", 'if request.method in UNSAFE and path.startswith("/api/") and not origin_allowed(request):', "if False:", HARDENING),
    ("server-errors-uncaught", "app/main.py", "            except Exception:\n", "            except ZeroDivisionError:\n", HARDENING),
    ("nosniff-removed", "app/main.py", '        response.headers.setdefault("X-Content-Type-Options", "nosniff")', "        pass", HARDENING),
    ("frame-protection-removed", "app/main.py", '        response.headers.setdefault("X-Frame-Options", "DENY")', "        pass", HARDENING),
    ("csp-removed", "app/main.py", '            response.headers.setdefault("Content-Security-Policy", csp)', "            pass", HARDENING),
    ("hsts-removed", "app/main.py", '            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")', "            pass", HARDENING),
    ("page-cache-rules-removed", "app/main.py", '            response.headers.setdefault("Cache-Control", "public, max-age=86400" if path.startswith(KEEP_A_DAY) else "no-cache")', "            pass", HARDENING),
    ("api-schema-open-in-production", "app/main.py", 'openapi_url=None if settings.is_production else "/api/openapi.json",', 'openapi_url="/api/openapi.json",', HARDENING),
    # ---- retention ---------------------------------------------------------------------------------------
    ("purge-removes-live-sessions", "app/accounts.py", "(UserSession.expires_at <= now) | (UserSession.last_seen_at <= idle_before)", "(UserSession.expires_at <= now + dt.timedelta(days=365))", RETENTION),
    ("purge-keeps-idle-sessions", "app/accounts.py", "(UserSession.expires_at <= now) | (UserSession.last_seen_at <= idle_before)", "(UserSession.expires_at <= now)", RETENTION),
    ("purge-keeps-spent-links", "app/accounts.py", "(EmailToken.expires_at <= now) | (EmailToken.used_at.is_not(None))", "(EmailToken.expires_at <= now)", RETENTION),
    ("purge-removes-live-links", "app/accounts.py", "(EmailToken.expires_at <= now) | (EmailToken.used_at.is_not(None))", "(EmailToken.expires_at <= now + dt.timedelta(days=30))", RETENTION),
    ("export-leaves-out-appeals", "app/accounts.py", '"appeals_you_made": [{"id": a.appeal_id,', '"appeals_you_made": [] and [{"id": a.appeal_id,', ["tests/test_accounts_api.py"]),
]


def copy_backend(destination: Path) -> None:
    shutil.copytree(ROOT / "backend", destination / "backend",
                    ignore=shutil.ignore_patterns("__pycache__", "*.db", ".venv", ".pytest_cache", ".env"))
    for name in ("frontend", "data", "docs"):
        if (ROOT / name).exists():
            (destination / name).symlink_to(ROOT / name, target_is_directory=True)


def run_one(mutation) -> str:
    mid, file, old, new, tests = mutation
    with tempfile.TemporaryDirectory(prefix="ga-mutation-") as tmp:
        tmp_path = Path(tmp)
        copy_backend(tmp_path)
        target = tmp_path / "backend" / file
        text = target.read_text(encoding="utf-8")
        if text.count(old) != 1:
            return f"STALE (the text to break occurs {text.count(old)} times in {file})"
        target.write_text(text.replace(old, new), encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if not k.startswith("GA_")}
        done = subprocess.run([sys.executable, "-m", "pytest", *tests, "-x", "-q", "-p", "no:cacheprovider"],
                              cwd=tmp_path / "backend", env=env, capture_output=True, text=True, timeout=900)
        out = done.stdout + done.stderr
        if done.returncode == 0:
            return "SURVIVED"
        if " failed" in out or "FAILED" in out:
            return "caught"
        return "BROKEN (the copy did not run properly): " + (out.strip().splitlines() or ["no output"])[-1]


def main() -> int:
    wanted = sys.argv[1] if len(sys.argv) > 1 else ""
    chosen = [m for m in MUTATIONS if wanted in m[0]]
    bad = 0
    for mutation in chosen:
        result = run_one(mutation)
        print(f"{mutation[0]:42s} {result}", flush=True)
        if result != "caught":
            bad += 1
    print(f"\n{len(chosen) - bad} of {len(chosen)} caught", flush=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
