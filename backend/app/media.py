"""Loading, reviewing and listing site photos. See docs/MEDIA_POLICY.md."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Country, MediaAsset

ROOT = Path(__file__).resolve().parents[2]
MANIFEST_PATH = ROOT / "data" / "media_manifest.json"
LOCK_PATH = ROOT / "data" / "media_lock.json"
MEDIA_DIR = ROOT / "frontend" / "media"


class MediaError(ValueError):
    """A problem a person can fix; the message says how."""


def load_json(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)


def sync_manifest(session: Session, manifest: dict, lock: dict, media_dir: Path = MEDIA_DIR) -> dict[str, list[str]]:
    """Create or update rows for photos whose files have been downloaded and verified.

    A photo whose file is missing, or whose bytes no longer match the recorded checksum,
    never reaches the database. A changed file resets any earlier approval.
    """
    report: dict[str, list[str]] = {"loaded": [], "updated": [], "not_downloaded": [], "checksum_mismatch": []}
    countries = {c.iso2: c for c in session.scalars(select(Country))}
    existing = {m.slug: m for m in session.scalars(select(MediaAsset))}

    for entry in manifest["candidates"]:
        slug = entry["id"]
        recorded = lock.get(slug)
        path = media_dir / recorded["file"] if recorded else None
        if not recorded or not path.is_file():
            report["not_downloaded"].append(slug)
            continue
        digest = sha256_of(path)
        if digest != recorded["sha256"]:
            report["checksum_mismatch"].append(slug)
            continue
        country = countries.get(entry["country"])
        if country is None:
            raise MediaError(f"{slug}: unknown country code {entry['country']!r}")

        values = dict(
            country_id=country.country_id, file_path=f"media/{recorded['file']}", file_sha256=digest,
            theme=entry["theme"], caption=entry["caption"], alt_text=entry["alt_text"],
            taken_year=entry["taken_year"], credit=entry["credit"], license_name=entry["license_name"],
            license_url=entry["license_url"], source_url=recorded.get("source_url"),
        )
        row = existing.get(slug)
        if row is None:
            row = MediaAsset(slug=slug, **values)
            pre = entry.get("prefilled_review")
            if pre:
                row.people_depicted = pre["people_depicted"]
                row.subject_consent = pre["consent"]
                row.reviewed_by, row.reviewed_at = pre["reviewed_by"], _now()
                row.review_notes = pre.get("notes")
                row.approved_for_intro = True
            session.add(row)
            report["loaded"].append(slug)
        else:
            changed_file = row.file_sha256 != digest
            for key, value in values.items():
                setattr(row, key, value)
            if changed_file:
                row.approved_for_intro = False
                row.reviewed_by = row.reviewed_at = None
                row.people_depicted, row.subject_consent = "unknown", "consent_pending"
                row.consent_evidence = None
            report["updated"].append(slug)
    session.commit()
    return report


def approve(session: Session, slug: str, reviewer: str, people: str,
            consent_evidence: str | None = None, notes: str | None = None) -> MediaAsset:
    """Record that a person looked at the image and approve it for the intro.

    people: 'none', 'adults' or 'minors' as seen in the image.
    Photos showing people need written consent evidence (for example a release the publisher
    states, or permission you obtained). Without it the photo cannot be approved.
    """
    row = session.scalar(select(MediaAsset).where(MediaAsset.slug == slug))
    if row is None:
        raise MediaError(f"No photo called {slug!r}. Run 'load-media' first, or check 'list-media'.")
    if not reviewer or not reviewer.strip():
        raise MediaError("Say who reviewed the photo with --reviewer.")
    if people not in ("none", "adults", "minors"):
        raise MediaError("--people must be none, adults or minors (what you see in the image).")
    if people == "none":
        consent, evidence = "not_applicable", None
    else:
        if not consent_evidence or not consent_evidence.strip():
            raise MediaError(
                f"The photo shows {people}. Approval needs documented consent: pass --consent-evidence with "
                "where consent is recorded (for example the publisher's release statement or permission you hold). "
                "If you do not have it, leave the photo unapproved."
            )
        consent, evidence = "consent_documented", consent_evidence.strip()
    row.people_depicted, row.subject_consent, row.consent_evidence = people, consent, evidence
    row.reviewed_by, row.reviewed_at, row.review_notes = reviewer.strip(), _now(), notes
    row.approved_for_intro = True
    session.commit()
    return row


def unapprove(session: Session, slug: str, reviewer: str, notes: str | None = None) -> MediaAsset:
    row = session.scalar(select(MediaAsset).where(MediaAsset.slug == slug))
    if row is None:
        raise MediaError(f"No photo called {slug!r}.")
    row.approved_for_intro = False
    row.reviewed_by, row.reviewed_at, row.review_notes = reviewer.strip() or None, _now(), notes
    session.commit()
    return row


def intro_photos(session: Session) -> list[tuple[MediaAsset, Country | None]]:
    stmt = (
        select(MediaAsset, Country)
        .join(Country, Country.country_id == MediaAsset.country_id, isouter=True)
        .where(MediaAsset.approved_for_intro.is_(True))
        .order_by(MediaAsset.media_id)
    )
    return [(m, c) for m, c in session.execute(stmt).all()]
