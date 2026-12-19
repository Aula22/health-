"""Deliberate-breakage ("mutation") checks for the account and community code, the hardening, the deployment checks and the public site build.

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
DEPLOY = ["tests/test_deployment.py"]
RETENTION = ["tests/test_retention.py"]
HARDENING = ["tests/test_security.py", "tests/test_low_bandwidth.py"]
REPLAY = ["tests/test_worldbank_replay.py", "tests/test_worldbank_recorded_data.py"]
DATA360 = ["tests/test_worldbank_data360.py"]
STATIC_COMPARE = ["tests/test_static_api.py"]     # the copy must answer comparisons exactly as the server does
PUBLIC = ["tests/test_static_export.py"]       # the public website built by tools/export_static.py
ALL_ACCOUNT_SIDE = ACCOUNTS + COMMUNITY + MODERATION + ADMIN

# (id, file under backend/, text to find (exactly once), replacement, tests that must notice)
MUTATIONS: list[tuple[str, str, str, str, list[str]]] = [
    # ---- statistics recorded from the World Bank, and comparisons in the public copy ---------------------------------
    ('replay-ignores-the-checksum', 'app/worldbank_replay.py', 'if hashlib.sha256(path.read_bytes()).hexdigest() != entry["sha256"]:', 'if False:', REPLAY),
    ('replay-ignores-the-countries-asked-for', 'app/worldbank_replay.py', 'and str(row.get("countryiso3code", "")).upper() in wanted', 'and True', REPLAY),
    ('replay-ignores-the-years-asked-for', 'app/worldbank_replay.py', 'and year.isdigit() and first <= int(year) <= last):', 'and year.isdigit()):', REPLAY),
    ('replay-forgets-the-retrieval-date', 'app/worldbank_replay.py', 'today=date, country_facts=False)', 'today=client.countries_date, country_facts=False)', REPLAY),
    ('public-leaves-the-statistics-out', '../tools/export_static.py', 'worldbank_replay.load_recorded(session, WORLD_BANK)', 'pass', PUBLIC),
    ('compare-accepts-six-countries', '../frontend/js/static-api.js', 'var MIN_COMPARE = 2, MAX_COMPARE = 5;', 'var MIN_COMPARE = 2, MAX_COMPARE = 6;', STATIC_COMPARE),
    ('compare-year-gap-differs', '../frontend/js/static-api.js', 'var COMPARABLE_YEAR_GAP = 2;', 'var COMPARABLE_YEAR_GAP = 3;', STATIC_COMPARE),
    ('compare-hides-missing-data', '../frontend/js/static-api.js', "if (missing.length) add('missing_data', 'warning', missing);", "if (false) add('missing_data', 'warning', missing);", STATIC_COMPARE),
    ('compare-hides-old-figures', '../frontend/js/static-api.js', "if (old.length) add('outdated', 'warning', old);", "if (false) add('outdated', 'warning', old);", STATIC_COMPARE),
    ('compare-hides-disagreeing-sources', '../frontend/js/static-api.js', "if (disputed.length) add('sources_disagree', 'warning', disputed);", "if (false) add('sources_disagree', 'warning', disputed);", STATIC_COMPARE),
    ('compare-hides-different-sources', '../frontend/js/static-api.js', "add('different_sources', 'warning', iso);", "add('different_sources', 'note', iso);", STATIC_COMPARE),
    ('compare-picks-the-earliest-common-year', '../frontend/js/static-api.js', 'common = Math.max.apply(null, shared);', 'common = Math.min.apply(null, shared);', STATIC_COMPARE),
    ('compare-takes-text-facts-as-unknown', '../frontend/js/static-api.js', "failure(TEXT_FACTS.indexOf(p.indicator) !== -1 ? 422 : 404, 'indicator')", "failure(404, 'indicator')", STATIC_COMPARE),
    ('compare-keeps-duplicate-countries', '../frontend/js/static-api.js', "if (!found.some(function (f) { return f.iso2 === c.iso2; })) found.push(c);", "found.push(c);", STATIC_COMPARE),
    ('data360-keeps-breakdown-rows', 'app/worldbank.py', 'total = (row.get("SEX") in (None, "_T") and row.get("AGE") in (None, "_T")', 'total = (row.get("AGE") in (None, "_T")', DATA360),
    ('data360-keeps-scaled-values', 'app/worldbank.py', 'and row.get("UNIT_MULT") in (None, 0, "0")', 'and True', DATA360),
    ('data360-ignores-the-year-range', 'app/worldbank.py', 'if abs(number) >= _MAX_ABS or not first <= year <= last:', 'if abs(number) >= _MAX_ABS:', DATA360),
    ('data360-accepts-another-series-description', 'app/worldbank.py', 'if isinstance(description, dict) and str(description.get("idno", "")).upper() == wanted.upper():', 'if isinstance(description, dict):', DATA360),
    ('data360-forgets-the-release-date', 'app/worldbank.py', 'last_updated.append(version.version_date)', 'pass', DATA360),
    ('data360-hides-the-route', 'app/worldbank.py', '                                     route_note) if part) or None', '                                     None) if part) or None', DATA360),
    ('data360-hides-the-fallback-description', 'app/worldbank.py', 'if meta_payload is None else ""))', 'if False else ""))', DATA360),
    ('data360-stops-when-the-v2-description-fails', 'app/worldbank.py', '        if data360 is None:\n            raise\n        meta_payload = None', '        if True:\n            raise\n        meta_payload = None', DATA360),
    ('data360-search-is-not-exact', 'app/worldbank.py', "idno eq '{wanted}'&$select", "idno eq '{wanted}x'&$select", DATA360),
    ('data360-recording-labelled-as-v2', '../tools/worldbank_pack.py', '"api": "data360" if isinstance(payloads, dict) else "v2"}', '"api": "v2"}', DATA360),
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
    # ---- deployment check (Phase 7) ----------------------------------------------------------------------
    ('check-allows-sqlite', 'app/deployment.py', 'if url.get_backend_name() == "sqlite":', 'if False:', DEPLOY),
    ('check-allows-root-database-user', 'app/deployment.py', 'elif url.username.lower() == "root":', 'elif False:', DEPLOY),
    ('check-allows-passwordless-database', 'app/deployment.py', 'if not url.password:', 'if False:', DEPLOY),
    ('check-allows-http-address', 'app/deployment.py', 'elif base.scheme != "https" or (base.hostname or "") in LOCAL_HOSTS:', 'elif False:', DEPLOY),
    ('check-allows-fast-password-hash', 'app/deployment.py', 'if settings.insecure_fast_password_hash:', 'if False:', DEPLOY),
    ('check-allows-insecure-cookie', 'app/deployment.py', 'if settings.cookie_secure is False:', 'if False:', DEPLOY),
    ('check-allows-wildcard-cors', 'app/deployment.py', 'if origin == "*" or urlparse(origin).scheme != "https":', 'if False:', DEPLOY),
    ('check-allows-unencrypted-mail-password', 'app/deployment.py', 'elif settings.smtp_security == "none" and (settings.smtp_user or settings.smtp_password) and (settings.smtp_host not in LOCAL_HOSTS):', 'elif False:', DEPLOY),
    ('check-allows-development-mode', 'app/deployment.py', 'if not settings.is_production:', 'if False:', DEPLOY),
    ('check-never-stops-the-start', 'app/cli.py', '    if errors:\n        sys.exit(', '    if False:\n        sys.exit(', DEPLOY),
    ('public-keeps-the-sign-in-link', '../tools/export_static.py', '<li class="nav-account">', '<li class="nav-accountX">', PUBLIC),
    ('public-keeps-the-community-link', '../tools/export_static.py', '<li><a href="community\\.html"', '<li><a href="communityX\\.html"', PUBLIC),
    ('public-keeps-the-guidelines-link', '../tools/export_static.py', ' · <a href="guidelines\\.html"', ' · <a href="guidelinesX\\.html"', PUBLIC),
    ('public-keeps-the-login-page', '../tools/export_static.py', 'REMOVED_PAGES = ("login", "register",', 'REMOVED_PAGES = ("register",', PUBLIC),
    ('public-keeps-the-community-pages', '../tools/export_static.py', 'for name in REMOVED_PAGES:\n        (out / f"{name}.html")', 'for name in ():\n        (out / f"{name}.html")', PUBLIC),
    ('public-keeps-the-account-scripts', '../tools/export_static.py', 'for script in SERVER_ONLY_SCRIPTS:', 'for script in ():', PUBLIC),
    ('public-keeps-the-forms-script', '../tools/export_static.py', '(out / "js" / FORMS_SCRIPT).unlink(missing_ok=True)', 'pass', PUBLIC),
    ('public-keeps-the-account-privacy-policy', '../tools/export_static.py', 'if name == "privacy.html":\n        replacement', 'if False:\n        replacement', PUBLIC),
    ('public-keeps-the-account-terms', '../tools/export_static.py', 'elif name == "terms.html":\n        replacement', 'elif False:\n        replacement', PUBLIC),
    ('public-keeps-the-report-form', '../tools/export_static.py', 'if name == "help.html":', 'if False:', PUBLIC),
    ('public-sitemap-leaves-out-the-countries', '../tools/export_static.py', 'addresses += [f"{site_url}/country.html?code={c[\'iso2\']}" for c in countries]', 'addresses += []', PUBLIC),
    ('public-search-results-are-indexed', '../tools/export_static.py', 'NOT_INDEXED_PAGES = ("search.html", "compare.html", "404.html")', 'NOT_INDEXED_PAGES = ("compare.html", "404.html")', PUBLIC),
    ('public-country-page-gets-one-address', '../tools/export_static.py', 'INDEXED_PAGES = ("index.html", "explore.html", "issues.html", "help.html", "about.html", "privacy.html", "terms.html")', 'INDEXED_PAGES = ("index.html", "explore.html", "issues.html", "help.html", "about.html", "privacy.html", "terms.html", "country.html")', PUBLIC),
    ('public-robots-hides-the-sitemap', '../tools/export_static.py', 'Allow: /\\n\\nSitemap: {site_url}/sitemap.xml\\n"', 'Allow: /\\n"', PUBLIC),
    ('public-404-uses-relative-addresses', '../tools/export_static.py', 'if name == "404.html" and site_url:     # a missing page', 'if False and site_url:     # a missing page', PUBLIC),
    ('public-date-is-wiped-by-the-translation', '../tools/export_static.py', '<p class="footer-built">{esc(', '<p class="footer-built" data-i18n="static.built">{esc(', PUBLIC),
    ('public-build-ignores-missing-files', '../tools/export_static.py', 'if problems:\n        raise ExportError("links to files', 'if False:\n        raise ExportError("links to files', PUBLIC),
    ('public-site-address-unchecked', '../tools/export_static.py', 'if not re.fullmatch(r"https?://[A-Za-z0-9.-]+(:\\d+)?(/[A-Za-z0-9._~-]+)*", site_url):', 'if False:', PUBLIC),
    ('public-repository-address-unchecked', '../tools/export_static.py', 'if not re.fullmatch(r"https://github\\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo_url):', 'if False:', PUBLIC),
]


def copy_backend(destination: Path) -> None:
    shutil.copytree(ROOT / "backend", destination / "backend",
                    ignore=shutil.ignore_patterns("__pycache__", "*.db", ".venv", ".pytest_cache", ".env"))
    for name in ("frontend", "data", "docs"):
        if (ROOT / name).exists():
            (destination / name).symlink_to(ROOT / name, target_is_directory=True)
    shutil.copytree(ROOT / "tools", destination / "tools", ignore=shutil.ignore_patterns("__pycache__", "node_modules"))   # a copy: tools/export_static.py can be broken here


def make_private(destination: Path, relative: str) -> None:
    """Replace the symlinks on the way to one file by real folders, and the file by a copy, so a mutation can never reach the real project."""
    parts = Path(relative).parts
    here, source = destination, ROOT
    for index, part in enumerate(parts[:-1]):
        link = here / part
        if link.is_symlink():
            link.unlink()
            link.mkdir()
            for entry in sorted((source / part).iterdir()):
                (link / entry.name).symlink_to(entry, target_is_directory=entry.is_dir())
        here, source = link, source / part
    last = here / parts[-1]
    if last.is_symlink():
        last.unlink()
        shutil.copyfile(source / parts[-1], last)


def run_one(mutation) -> str:
    mid, file, old, new, tests = mutation
    with tempfile.TemporaryDirectory(prefix="ga-mutation-") as tmp:
        tmp_path = Path(tmp)
        copy_backend(tmp_path)
        target = tmp_path / "backend" / file
        if file.startswith("../frontend/"):
            make_private(tmp_path, file[3:])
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
        if " failed" in out or "FAILED" in out or "ExportError" in out:       # (the build refusing to finish is the site's own check catching it)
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
