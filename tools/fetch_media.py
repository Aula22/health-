#!/usr/bin/env python3
"""Download the photos listed in data/media_manifest.json from Wikimedia Commons, safely.

For every photo this script asks the Commons API for the file's current creator and license and
REFUSES to download if they differ from the manifest (or the license forbids commercial use or
adaptation). Downloaded files are saved to frontend/media/ and their SHA-256 checksums are
recorded in data/media_lock.json. Nothing is shown on the site until a person approves each photo.

    python tools/fetch_media.py --contact you@example.org            # download
    python tools/fetch_media.py --contact you@example.org --verify-only   # check licenses, download nothing

Wikimedia requires a way to contact you in the User-Agent, which is why --contact is mandatory.
Needs network access to commons.wikimedia.org and upload.wikimedia.org.
"""
import argparse
import datetime as dt
import hashlib
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
from app import commons  # noqa: E402

MANIFEST = ROOT / "data" / "media_manifest.json"
LOCK = ROOT / "data" / "media_lock.json"
MEDIA_DIR = ROOT / "frontend" / "media"
EXT = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}


def http_get(url: str, user_agent: str, timeout: int = 60) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": user_agent})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def run(contact: str, verify_only: bool = False, only: str | None = None, fetch=http_get, pause: float = 1.0,
        manifest_path: Path = MANIFEST, lock_path: Path = LOCK, media_dir: Path = MEDIA_DIR) -> int:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    lock = json.loads(lock_path.read_text(encoding="utf-8")) if lock_path.exists() else {}
    user_agent = f"GlobalAwarenessMediaFetcher/0.2 (educational project; contact: {contact})"
    failures = 0
    media_dir.mkdir(parents=True, exist_ok=True)

    for entry in manifest["candidates"]:
        if only and entry["id"] != only:
            continue
        print(f"- {entry['id']}: ", end="", flush=True)
        try:
            payload = json.loads(fetch(commons.api_url(entry["commons_title"]), user_agent))
            info = commons.parse_imageinfo(payload)
            problems = commons.check_entry(entry, info)
            if problems:
                failures += 1
                print("REFUSED\n    " + "\n    ".join(problems))
                continue
            if verify_only:
                print(f"license and creator verified ({info.license_short_name}; {info.artist})")
                continue
            time.sleep(pause)
            data = fetch(info.thumb_url, user_agent)
            extension = EXT[info.mime]
            filename = f"{entry['id']}.{extension}"
            (media_dir / filename).write_bytes(data)
            page = "https://commons.wikimedia.org/wiki/" + urllib.parse.quote(info.title.replace(" ", "_"), safe=":_(),'")
            lock[entry["id"]] = {
                "file": filename, "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data),
                "source_url": page, "license_checked": info.license_short_name, "artist_checked": info.artist,
                "retrieved": dt.date.today().isoformat(),
            }
            print(f"downloaded {len(data) // 1024} KB, license {info.license_short_name}")
        except Exception as error:  # report every problem, keep going
            failures += 1
            print(f"FAILED ({type(error).__name__}: {error})")
        time.sleep(pause)

    if not verify_only:
        lock_path.write_text(json.dumps(lock, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"\n{failures} problem(s)." if failures else "\nAll photos passed.")
    if not verify_only and not failures:
        print("Next: python tools/media_contact_sheet.py, look at every photo, then use approve-media.")
    return 1 if failures else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--contact", required=True, help="email or URL where Wikimedia can reach you")
    parser.add_argument("--verify-only", action="store_true")
    parser.add_argument("--only", help="one photo id")
    args = parser.parse_args()
    sys.exit(run(args.contact, args.verify_only, args.only))
