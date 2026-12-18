"""Pure helpers for checking a photo against Wikimedia Commons' own records.

No network access here: tools/fetch_media.py does the I/O and passes the JSON in, so this logic
is unit-tested with fixtures. The check exists so that a license change, a wrong file title or a
non-commercial license is caught before an image reaches the site.
"""
from __future__ import annotations

import html
import re
from dataclasses import dataclass
from urllib.parse import urlencode

API = "https://commons.wikimedia.org/w/api.php"
THUMB_WIDTH = 1280
_TAG = re.compile(r"<[^>]+>")


def strip_html(value: str | None) -> str:
    return html.unescape(_TAG.sub("", value or "")).strip()


def api_url(commons_title: str, width: int = THUMB_WIDTH) -> str:
    query = {
        "action": "query", "format": "json", "formatversion": "2", "titles": commons_title,
        "prop": "imageinfo", "iiprop": "url|mime|sha1|size|extmetadata", "iiurlwidth": str(width),
    }
    return f"{API}?{urlencode(query)}"


@dataclass(frozen=True)
class ImageInfo:
    title: str
    thumb_url: str
    original_url: str
    mime: str
    license_short_name: str
    license_url: str
    artist: str
    description: str


def parse_imageinfo(payload: dict) -> ImageInfo:
    pages = payload.get("query", {}).get("pages", [])
    if not pages or pages[0].get("missing") or not pages[0].get("imageinfo"):
        raise ValueError("Commons has no such file")
    page = pages[0]
    info = page["imageinfo"][0]
    meta = info.get("extmetadata", {})

    def field(name: str) -> str:
        return strip_html((meta.get(name) or {}).get("value"))

    return ImageInfo(
        title=page["title"],
        thumb_url=info.get("thumburl") or info["url"],
        original_url=info["url"],
        mime=info.get("thumbmime") or info.get("mime", ""),
        license_short_name=field("LicenseShortName"),
        license_url=field("LicenseUrl"),
        artist=field("Artist"),
        description=field("ImageDescription"),
    )


def check_entry(entry: dict, info: ImageInfo) -> list[str]:
    """Return the reasons this download must be refused (empty list means it passes)."""
    problems: list[str] = []
    if info.title.replace("_", " ") != entry["commons_title"].replace("_", " "):
        problems.append(f"Commons returned a different file: {info.title!r}")
    license_name = info.license_short_name
    if not license_name:
        problems.append("Commons gives no license for this file")
    elif re.search(r"\b(NC|ND)\b", license_name.upper().replace("-", " ")):
        problems.append(f"license {license_name!r} forbids commercial use or adaptation")
    elif not any(license_name.lower().startswith(a.lower()) for a in entry["accepted_licenses"]):
        problems.append(
            f"license is {license_name!r}, but the manifest only accepts {entry['accepted_licenses']}"
        )
    tokens = [t for t in re.split(r"[^A-Za-z]+", entry["creator"]) if len(t) >= 4]
    if not info.artist:
        problems.append("Commons names no creator")
    elif tokens and not any(t.lower() in info.artist.lower() for t in tokens):
        problems.append(f"creator is {info.artist!r}, which does not match {entry['creator']!r}")
    if info.mime not in ("image/jpeg", "image/png", "image/webp"):
        problems.append(f"unexpected file type {info.mime!r}")
    return problems
