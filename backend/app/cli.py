"""Usage: python -m app.cli <command>

  init-db          create tables
  seed             load countries and the source registry
  load-media       load downloaded, checksum-verified photos from data/media_manifest.json
  list-media       show every photo and whether it is approved
  approve-media    record your review of one photo and approve it for the intro
  unapprove-media  take a photo out of the intro
"""
import argparse
import sys

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models  # noqa: F401  (registers tables)
from . import media
from .config import Settings
from .database import Base, make_engine
from .models import MediaAsset
from .seed import seed_reference_data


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
    args = parser.parse_args(argv)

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
