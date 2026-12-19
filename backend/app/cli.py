"""Usage: python -m app.cli <command>

  init-db          create tables
  seed             load countries and the source registry
  load-media       load downloaded, checksum-verified photos from data/media_manifest.json
  list-media       show every photo and whether it is approved
  approve-media    record your review of one photo and approve it for the intro
  unapprove-media  take a photo out of the intro
  load-worldbank   download country statistics from the World Bank API (see --help)
  org-import       add or update charity listings from a JSON file (never marks one verified)
  org-list         every listing, its status, and what verification still needs
  org-check        record one verification check (with the page you looked at)
  org-status       change a listing's status (verified needs all seven checks; suspended needs a reason)
  reports-list     public reports of broken links, outdated listings and suspected fraud
  report-handle    mark a report in review, resolved or dismissed
  audit-list       the log of administrative changes
  create-staff     create an administrator or moderator account (password from GA_NEW_PASSWORD or a prompt)
  set-role         change a person's role by e-mail address
  staff-list       who has the moderator or administrator role
  purge-expired    delete sessions and e-mail links that can never be used again (run daily)
  check-config     check that this deployment's settings are safe for the live site (--connect also asks the database what the account may do)
"""
import argparse
import datetime as dt
import getpass
import json
import os
import sys
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models  # noqa: F401  (registers tables)
from . import accounts, charity, deployment, media, staff, worldbank
from .errors import ApiError
from .config import Settings
from .database import Base, make_engine
from .models import AuditLog, MediaAsset, Organization, OrganizationProgram
from .seed import seed_reference_data


def run_charity_command(session: Session, args) -> None:
    if args.command == "org-import":
        try:
            records = json.loads(args.file.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise charity.CharityError(f"Could not read {args.file}: {error}") from None
        for record in records if isinstance(records, list) else [records]:
            print(charity.import_organization(session, record, args.reviewer).line())
    elif args.command == "org-list":
        today = charity.clock.today()
        for org in session.scalars(select(Organization).order_by(Organization.name)):
            programs = session.scalars(select(OrganizationProgram).where(OrganizationProgram.organization_id == org.organization_id)).all()
            print(f"{org.slug:32} {org.verification_status:18} last reviewed {org.last_reviewed or 'never':10}  programs={len(programs)}")
            if org.verification_status != "verified":
                missing = charity.missing_for_verification(session, org, today)
                if missing:
                    print("    to verify:", "; ".join(missing))
    elif args.command == "org-check":
        row = charity.record_check(session, args.slug, args.check, args.outcome, args.reviewer,
                                   args.evidence_url, args.note, args.on)
        print(f"Recorded: {args.slug} {row.check_type} = {row.outcome} ({row.reviewed_on}).")
    elif args.command == "org-status":
        org = charity.set_status(session, args.slug, args.status, args.reviewer, args.note)
        print(f"{org.slug} is now {org.verification_status}.")
    elif args.command == "reports-list":
        for r in charity.list_reports(session, args.status):
            org = session.get(Organization, r.organization_id)
            print(f"#{r.report_id} [{r.status}] {r.created_at:%Y-%m-%d} {org.slug} {r.report_type}"
                  f"{' program ' + str(r.program_id) if r.program_id else ''}\n    {r.message!r}")
    elif args.command == "report-handle":
        r = charity.handle_report(session, args.report_id, args.status, args.handler, args.note)
        print(f"Report #{r.report_id} is now {r.status}.")
    elif args.command == "audit-list":
        for a in session.scalars(select(AuditLog).order_by(AuditLog.audit_id.desc()).limit(args.limit)):
            print(f"{a.created_at:%Y-%m-%d %H:%M} {a.actor:20} {a.action:20} {a.target_type}#{a.target_id} {a.detail or ''}")


def run_staff_command(session: Session, args) -> None:
    if args.command == "create-staff":
        password = os.environ.get("GA_NEW_PASSWORD") or ""
        if not password:
            password = getpass.getpass("Password for the new account (not shown): ")
            if getpass.getpass("Type it again: ") != password:
                sys.exit("Not done: the two passwords differ.")
        user = staff.create_staff(session, args.email, args.name, password, args.role)
        print(f"Created {user.role} '{user.display_name}' (account #{user.user_id}). The address is marked as confirmed.")
    elif args.command == "set-role":
        user = staff.set_role(session, args.email, args.role, args.reason)
        print(f"'{user.display_name}' is now: {user.role}.")
    else:
        for user in staff.list_staff(session):
            print(f"#{user.user_id:<5} {user.role:10} {user.status:10} {user.display_name}")


def run_check_config(settings: Settings, connect: bool) -> None:
    problems = deployment.check(settings)
    if connect:
        try:
            problems += deployment.database_privilege_problems(make_engine(settings.database_url))
        except Exception as error:   # the message can name the host; it never holds the password
            problems.append(deployment.Problem("error", "GA_DATABASE_URL", f"could not connect to the database ({type(error).__name__})"))
    for problem in problems:
        print(f"{problem.level.upper():8} {problem.setting}: {problem.message}")
    errors = [p for p in problems if p.level == "error"]
    if errors:
        sys.exit(f"Not safe to start: {len(errors)} problem(s) above must be fixed.")
    print("Configuration checked." + (" Warnings above do not stop the start." if problems else " No problems found."))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="app.cli", description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init-db")
    sub.add_parser("seed")
    sub.add_parser("load-media")
    sub.add_parser("list-media")
    approve = sub.add_parser("approve-media")
    approve.add_argument("slug")
    approve.add_argument("--reviewer", required=True, help="your name")
    approve.add_argument("--people", required=True, choices=["none", "adults", "minors"],
                         help="who you can see in the image")
    approve.add_argument("--consent-evidence", help="required when people appear: where consent is documented")
    approve.add_argument("--notes")
    unapprove = sub.add_parser("unapprove-media")
    unapprove.add_argument("slug")
    unapprove.add_argument("--reviewer", required=True)
    unapprove.add_argument("--notes")
    load = sub.add_parser("load-worldbank", help="load statistics for the profiles from the World Bank API")
    load.add_argument("--countries", default=",".join(worldbank.DEFAULT_COUNTRIES),
                      help="comma-separated ISO 3166-1 alpha-2 codes, or 'all' (default: %(default)s)")
    load.add_argument("--from-year", type=int, default=1990)
    load.add_argument("--contact", help="your email or site; sent in the User-Agent so the World Bank can reach you")
    load.add_argument("--base-url", default=worldbank.DEFAULT_BASE_URL)
    load.add_argument("--api", choices=["v2", "data360"], default="v2",
                      help="where the figures come from: the v2 API (default) or the World Bank's Data360 service, which publishes the same "
                           "database from another server (the series descriptions still come from the v2 API)")
    load.add_argument("--data360-url", default=worldbank.DATA360_BASE_URL)
    load.add_argument("--only", help="comma-separated series codes from the catalog (default: all of them), for example SP.POP.TOTL,SH.DYN.MORT")
    load.add_argument("--pause", type=float, default=0.25, help="seconds to wait between requests (default: 0.25)")
    load.add_argument("--snapshot-dir", type=Path, help="also save every raw API response here, for the audit trail")
    load.add_argument("--timeout", type=float, default=60.0,
                      help="seconds to wait for one answer before trying again (default: 60; use a shorter time if some requests hang)")
    load.add_argument("--retries", type=int, default=4, help="how many times to retry one request before giving up (default: 4)")
    imp = sub.add_parser("org-import", help="add or update charity listings from a JSON file")
    imp.add_argument("file", type=Path, help="a JSON object, or a list of objects (see docs/CHARITY_DIRECTORY.md)")
    imp.add_argument("--reviewer", required=True, help="your name; recorded in the audit log")
    sub.add_parser("org-list")
    check = sub.add_parser("org-check")
    check.add_argument("slug")
    check.add_argument("check", choices=charity.CHECK_TYPES)
    check.add_argument("outcome", choices=charity.CHECK_OUTCOMES)
    check.add_argument("--reviewer", required=True)
    check.add_argument("--evidence-url", help="the page you looked at (required when the check passed)")
    check.add_argument("--note", help="required unless the check passed")
    check.add_argument("--on", type=dt.date.fromisoformat, help="date of the review, YYYY-MM-DD (default: today)")
    status = sub.add_parser("org-status")
    status.add_argument("slug")
    status.add_argument("status", choices=["website_identified", "under_review", "verified", "suspended"])
    status.add_argument("--reviewer", required=True)
    status.add_argument("--note")
    rl = sub.add_parser("reports-list")
    rl.add_argument("--status", choices=charity.REPORT_STATUSES)
    rh = sub.add_parser("report-handle")
    rh.add_argument("report_id", type=int)
    rh.add_argument("status", choices=["in_review", "resolved", "dismissed"])
    rh.add_argument("--handler", required=True)
    rh.add_argument("--note")
    al = sub.add_parser("audit-list")
    al.add_argument("--limit", type=int, default=30)
    cs = sub.add_parser("create-staff", help="create an administrator or moderator account")
    cs.add_argument("--email", required=True)
    cs.add_argument("--name", required=True, help="the display name shown next to their posts")
    cs.add_argument("--role", choices=["admin", "moderator"], default="admin")
    sr = sub.add_parser("set-role", help="change a role by e-mail address")
    sr.add_argument("--email", required=True)
    sr.add_argument("role", choices=["user", "moderator", "admin"])
    sr.add_argument("--reason", required=True)
    sub.add_parser("staff-list")
    sub.add_parser("purge-expired", help="delete sign-in records that can no longer be used")
    cc = sub.add_parser("check-config", help="check that the settings are safe for the live site")
    cc.add_argument("--connect", action="store_true", help="also connect to the database and report rights that are not needed")
    args = parser.parse_args(argv)

    if args.command == "check-config":
        return run_check_config(Settings(), args.connect)
    engine = make_engine(Settings().database_url)
    if args.command == "init-db":
        Base.metadata.create_all(engine)
        print("Tables created:", ", ".join(sorted(Base.metadata.tables)))
        return
    with Session(engine) as session:
        if args.command == "seed":
            print(seed_reference_data(session))
        elif args.command == "load-media":
            report = media.sync_manifest(session, media.load_json(media.MANIFEST_PATH, {"candidates": []}),
                                         media.load_json(media.LOCK_PATH, {}))
            for key, slugs in report.items():
                print(f"{key}: {', '.join(slugs) if slugs else '-'}")
            if report["not_downloaded"]:
                print("\nSome photos have not been downloaded. Run: python tools/fetch_media.py --contact you@example.org")
        elif args.command == "load-worldbank":
            try:
                client = worldbank.Client(args.base_url, args.contact, pause=args.pause, timeout=args.timeout, retries=args.retries)
                codes = None if args.countries.strip().lower() == "all" else args.countries.split(",")
                entries = worldbank.CATALOG
                if args.only:
                    wanted = [c.strip() for c in args.only.split(",") if c.strip()]
                    unknown = [c for c in wanted if c not in {e.code for e in entries}]
                    if unknown:
                        raise worldbank.LoaderError(f"Not in the indicator catalog: {', '.join(unknown)}")
                    entries = [e for e in entries if e.code in wanted]
                data360 = None
                if args.api == "data360":
                    data360 = worldbank.Data360(worldbank.Client(
                        args.data360_url, args.contact, pause=args.pause, timeout=args.timeout, retries=args.retries, default_params={}))
                report = worldbank.load_worldbank(session, client, codes, entries=entries, from_year=args.from_year,
                                                  snapshot_dir=args.snapshot_dir, api=args.api, data360=data360)
            except worldbank.LoaderError as error:
                sys.exit(f"Not done: {error}")
            print("\n".join(report.lines()))
            if report.stopped_early:
                sys.exit(1)
        elif args.command == "purge-expired":
            removed = accounts.purge_expired(session, Settings())
            print(f"Removed {removed['sessions']} finished session(s) and {removed['email_tokens']} spent or expired e-mail link(s).")
        elif args.command in ("create-staff", "set-role", "staff-list"):
            try:
                run_staff_command(session, args)
            except ApiError as error:
                sys.exit(f"Not done: {error.detail['message']} ({error.detail['code']})")
        elif args.command in ("org-import", "org-list", "org-check", "org-status", "reports-list", "report-handle", "audit-list"):
            try:
                run_charity_command(session, args)
            except charity.CharityError as error:
                sys.exit(f"Not done: {error}")
        elif args.command == "list-media":
            for m in session.scalars(select(MediaAsset).order_by(MediaAsset.media_id)):
                status = "APPROVED" if m.approved_for_intro else "needs review"
                print(f"{m.slug:28} {status:13} people={m.people_depicted:7} consent={m.subject_consent:18} {m.license_name}")
        else:
            try:
                if args.command == "approve-media":
                    row = media.approve(session, args.slug, args.reviewer, args.people, args.consent_evidence, args.notes)
                    print(f"Approved {row.slug} (people: {row.people_depicted}, reviewed by {row.reviewed_by}).")
                else:
                    row = media.unapprove(session, args.slug, args.reviewer, args.notes)
                    print(f"{row.slug} removed from the intro.")
            except media.MediaError as error:
                sys.exit(f"Not done: {error}")


if __name__ == "__main__":
    main()
