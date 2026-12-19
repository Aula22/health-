"""Photo pipeline tests. Commons responses and image bytes are FIXTURES made for these tests;
no real photograph or live Wikimedia request is involved."""
import hashlib
import json
import sys
from pathlib import Path

import pytest
from sqlalchemy import select

from app import commons, media
from app.models import MediaAsset

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import fetch_media  # noqa: E402
import media_contact_sheet  # noqa: E402
import media_credits  # noqa: E402

MANIFEST = json.loads((ROOT / "data" / "media_manifest.json").read_text(encoding="utf-8"))
ENTRY = next(c for c in MANIFEST["candidates"] if c["id"] == "oxfam-drc-water-2012")
FAKE_JPEG = b"\xff\xd8\xff\xe0 fixture image bytes, not a real photograph \xff\xd9"


def payload(title, license_name="CC BY 2.0", artist='<a href="x">Oxfam East Africa</a>', mime="image/jpeg", missing=False):
    if missing:
        return {"query": {"pages": [{"title": title, "missing": True}]}}
    return {"query": {"pages": [{"title": title, "imageinfo": [{
        "url": "https://upload.example/orig.jpg", "thumburl": "https://upload.example/thumb.jpg", "thumbmime": mime,
        "extmetadata": {"LicenseShortName": {"value": license_name}, "LicenseUrl": {"value": "https://cc/x"},
                        "Artist": {"value": artist}, "ImageDescription": {"value": "<p>desc</p>"}}}]}]}}


def info_for(entry=ENTRY, **kw):
    return commons.parse_imageinfo(payload(entry["commons_title"], **kw))


# ---- commons checks ---------------------------------------------------------
def test_matching_record_passes():
    assert commons.check_entry(ENTRY, info_for()) == []


def test_html_is_stripped_from_creator():
    assert info_for().artist == "Oxfam East Africa"


@pytest.mark.parametrize("license_name", ["CC BY-NC 2.0", "CC BY-ND 2.0", "CC BY-NC-SA 4.0", "CC BY-NC-ND 2.0"])
def test_non_commercial_or_no_derivatives_refused(license_name):
    problems = commons.check_entry(dict(ENTRY, accepted_licenses=["CC BY"]), info_for(license_name=license_name))
    assert any("forbids" in p for p in problems)


def test_changed_license_refused():
    problems = commons.check_entry(ENTRY, info_for(license_name="CC BY-SA 2.0"))
    assert any("only accepts" in p for p in problems)


def test_missing_license_or_creator_refused():
    assert any("no license" in p for p in commons.check_entry(ENTRY, info_for(license_name="")))
    assert any("no creator" in p for p in commons.check_entry(ENTRY, info_for(artist="")))


def test_wrong_creator_and_wrong_file_refused():
    assert any("does not match" in p for p in commons.check_entry(ENTRY, info_for(artist="Someone Else")))
    other = commons.parse_imageinfo(payload("File:Another picture.jpg"))
    assert any("different file" in p for p in commons.check_entry(ENTRY, other))


def test_non_image_type_refused():
    assert any("file type" in p for p in commons.check_entry(ENTRY, info_for(mime="image/tiff")))


def test_missing_file_raises():
    with pytest.raises(ValueError):
        commons.parse_imageinfo(payload("File:x.jpg", missing=True))


def test_every_manifest_entry_is_well_formed():
    required = {"id", "commons_title", "country", "theme", "creator", "credit", "license_name", "license_url",
                "accepted_licenses", "taken_year", "caption", "alt_text", "people_hint", "notes"}
    ids = [c["id"] for c in MANIFEST["candidates"]]
    assert len(ids) == len(set(ids))
    for c in MANIFEST["candidates"]:
        assert required <= set(c), c["id"]
        assert c["license_url"].startswith("https://")
        assert not any(x in c["license_name"].upper().replace("-", " ").split() for x in ("NC", "ND"))
        assert str(c["taken_year"]) in c["caption"], f"{c['id']}: caption must state the year photographed"
        assert c["people_hint"], c["id"]
    for ex in MANIFEST["excluded"]:
        assert ex["reason"]


PREREVIEWED = {c["id"] for c in MANIFEST["candidates"] if "prefilled_review" in c}


def test_the_credits_file_is_generated_from_the_manifest_and_lists_every_published_photo():
    """docs/MEDIA_CREDITS.md is written by tools/media_credits.py, so a photo cannot go on the site without its credit being listed."""
    lock = json.loads((ROOT / "data" / "media_lock.json").read_text(encoding="utf-8"))
    text = (ROOT / "docs" / "MEDIA_CREDITS.md").read_text(encoding="utf-8")
    assert text == media_credits.render(MANIFEST, lock), "run python tools/media_credits.py"
    for slug in PREREVIEWED:
        assert f"frontend/media/{lock[slug]['file']}" in text


def test_published_photographs_cover_at_least_thirty_countries():
    """The project's standing request: photographs from as many countries as possible, at least thirty."""
    countries = {c["country"] for c in MANIFEST["candidates"] if c["id"] in PREREVIEWED}
    assert len(countries) >= 30, sorted(countries)


def test_every_published_photo_names_a_country_a_creator_and_a_description_of_what_it_shows():
    for c in MANIFEST["candidates"]:
        if c["id"] in PREREVIEWED:
            assert len(c["credit"]) >= 3 and len(c["alt_text"]) >= 20 and len(c["caption"]) >= 20, c["id"]
            assert c["alt_text"] != c["caption"], c["id"]


def test_manifest_never_prefills_a_review_for_a_photo_that_may_show_people():
    for c in MANIFEST["candidates"]:
        hint = c["people_hint"].lower()
        if "prefilled_review" in c:
            review = c["prefilled_review"]
            assert review["people_depicted"] == "none" and review["consent"] == "not_applicable"
            assert hint.startswith("none"), c["id"]
            assert not any(word in hint for word in ("unknown", "adult", "child", "minor", "possibl", "consent not")), c["id"]
            assert review["reviewed_by"] and "should still look" in review["notes"], c["id"]
        else:
            assert hint.startswith(("unknown", "adults", "many", "none identifiable")) or "consent" in hint, c["id"]


def test_old_photos_are_never_described_as_current():
    for c in MANIFEST["candidates"]:
        text = c["caption"].lower()
        assert "currently" not in text and "today" not in text and "now " not in text, c["id"]


# ---- fetch tool (fake network) ---------------------------------------------
def make_fetcher(responses):
    calls = []

    def fetch(url, user_agent, timeout=60):
        calls.append((url, user_agent))
        for needle, body in responses.items():
            if needle in url:
                if isinstance(body, Exception):
                    raise body
                return body
        raise AssertionError(f"unexpected request {url}")
    fetch.calls = calls
    return fetch


def small_manifest(tmp_path):
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps({"candidates": [ENTRY], "excluded": []}))
    return path


def test_fetch_downloads_checks_and_records_checksum(tmp_path):
    fetcher = make_fetcher({"commons.wikimedia.org/w/api.php": json.dumps(payload(ENTRY["commons_title"])).encode(),
                            "upload.example/thumb.jpg": FAKE_JPEG})
    code = fetch_media.run("me@example.org", fetch=fetcher, pause=0, manifest_path=small_manifest(tmp_path),
                           lock_path=tmp_path / "lock.json", media_dir=tmp_path / "media")
    assert code == 0
    saved = (tmp_path / "media" / f"{ENTRY['id']}.jpg").read_bytes()
    lock = json.loads((tmp_path / "lock.json").read_text())[ENTRY["id"]]
    assert saved == FAKE_JPEG and lock["sha256"] == hashlib.sha256(FAKE_JPEG).hexdigest()
    assert lock["license_checked"] == "CC BY 2.0" and lock["source_url"].startswith("https://commons.wikimedia.org/wiki/File:")
    assert all("me@example.org" in ua for _, ua in fetcher.calls)  # Wikimedia requires contact details


def test_fetch_refuses_changed_license_and_saves_nothing(tmp_path, capsys):
    fetcher = make_fetcher({"api.php": json.dumps(payload(ENTRY["commons_title"], license_name="CC BY-NC 2.0")).encode()})
    code = fetch_media.run("me@example.org", fetch=fetcher, pause=0, manifest_path=small_manifest(tmp_path),
                           lock_path=tmp_path / "lock.json", media_dir=tmp_path / "media")
    assert code == 1 and "REFUSED" in capsys.readouterr().out
    assert not list((tmp_path / "media").glob("*")) and json.loads((tmp_path / "lock.json").read_text()) == {}
    assert len(fetcher.calls) == 1  # never requested the image itself


def test_fetch_verify_only_downloads_nothing(tmp_path):
    fetcher = make_fetcher({"api.php": json.dumps(payload(ENTRY["commons_title"])).encode()})
    assert fetch_media.run("me@example.org", verify_only=True, fetch=fetcher, pause=0,
                           manifest_path=small_manifest(tmp_path), lock_path=tmp_path / "lock.json",
                           media_dir=tmp_path / "media") == 0
    assert not (tmp_path / "lock.json").exists() and len(fetcher.calls) == 1


def test_fetch_survives_network_failure(tmp_path, capsys):
    fetcher = make_fetcher({"api.php": OSError("network down")})
    assert fetch_media.run("me@example.org", fetch=fetcher, pause=0, manifest_path=small_manifest(tmp_path),
                           lock_path=tmp_path / "lock.json", media_dir=tmp_path / "media") == 1
    assert "FAILED" in capsys.readouterr().out


# ---- loading and reviewing --------------------------------------------------
@pytest.fixture()
def downloaded(tmp_path):
    """Pretend every candidate was downloaded and verified."""
    lock = {}
    for c in MANIFEST["candidates"]:
        data = FAKE_JPEG + c["id"].encode()
        (tmp_path / f"{c['id']}.jpg").write_bytes(data)
        lock[c["id"]] = {"file": f"{c['id']}.jpg", "sha256": hashlib.sha256(data).hexdigest(),
                         "source_url": "https://commons.wikimedia.org/wiki/File:x.jpg"}
    return tmp_path, lock


def test_nothing_loads_until_downloaded(seeded, tmp_path):
    report = media.sync_manifest(seeded, MANIFEST, {}, media_dir=tmp_path)
    assert len(report["not_downloaded"]) == len(MANIFEST["candidates"]) and not report["loaded"]
    assert seeded.scalars(select(MediaAsset)).all() == []


def test_loaded_photos_need_review_except_those_with_a_recorded_visual_review(seeded, downloaded):
    folder, lock = downloaded
    media.sync_manifest(seeded, MANIFEST, lock, media_dir=folder)
    rows = {m.slug: m for m in seeded.scalars(select(MediaAsset))}
    assert len(rows) == len(MANIFEST["candidates"])
    approved = {slug for slug, m in rows.items() if m.approved_for_intro}
    assert approved == PREREVIEWED
    assert rows["nasa-delhi-haze-2016"].people_depicted == "none"
    assert rows["oxfam-drc-water-2012"].people_depicted == "unknown"
    assert rows["oxfam-drc-water-2012"].country_id is not None


def test_tampered_file_is_not_loaded(seeded, downloaded):
    folder, lock = downloaded
    (folder / "kibagare-nairobi-2022.jpg").write_bytes(b"tampered")
    report = media.sync_manifest(seeded, MANIFEST, lock, media_dir=folder)
    assert report["checksum_mismatch"] == ["kibagare-nairobi-2022"]
    assert "kibagare-nairobi-2022" not in {m.slug for m in seeded.scalars(select(MediaAsset))}


def test_reloading_keeps_approval_but_a_changed_file_resets_it(seeded, downloaded):
    folder, lock = downloaded
    media.sync_manifest(seeded, MANIFEST, lock, media_dir=folder)
    media.approve(seeded, "dharavi-mahim-2016", "R. Viewer", "none")
    media.sync_manifest(seeded, MANIFEST, lock, media_dir=folder)
    assert seeded.scalar(select(MediaAsset).where(MediaAsset.slug == "dharavi-mahim-2016")).approved_for_intro
    new = FAKE_JPEG + b"replaced"
    (folder / "dharavi-mahim-2016.jpg").write_bytes(new)
    lock["dharavi-mahim-2016"]["sha256"] = hashlib.sha256(new).hexdigest()
    media.sync_manifest(seeded, MANIFEST, lock, media_dir=folder)
    row = seeded.scalar(select(MediaAsset).where(MediaAsset.slug == "dharavi-mahim-2016"))
    assert not row.approved_for_intro and row.people_depicted == "unknown" and row.reviewed_by is None


def test_approve_photo_without_people(seeded, downloaded):
    folder, lock = downloaded
    media.sync_manifest(seeded, MANIFEST, lock, media_dir=folder)
    row = media.approve(seeded, "delhi-badarpur-2012", "R. Viewer", "none", notes="Checked")
    assert row.approved_for_intro and row.subject_consent == "not_applicable" and row.reviewed_by == "R. Viewer"


def test_approve_photo_of_people_requires_evidence(seeded, downloaded):
    folder, lock = downloaded
    media.sync_manifest(seeded, MANIFEST, lock, media_dir=folder)
    for people in ("adults", "minors"):
        for evidence in (None, "", "   "):
            with pytest.raises(media.MediaError, match="documented consent"):
                media.approve(seeded, "oxfam-drc-water-2012", "R. Viewer", people, evidence)
    assert not seeded.scalar(select(MediaAsset).where(MediaAsset.slug == "oxfam-drc-water-2012")).approved_for_intro
    row = media.approve(seeded, "oxfam-drc-water-2012", "R. Viewer", "adults", "Oxfam release statement, 2012")
    assert row.approved_for_intro and row.subject_consent == "consent_documented"


@pytest.mark.parametrize("args,message", [
    (("nope", "R", "none"), "No photo called"),
    (("india-canal-2008", " ", "none"), "who reviewed"),
    (("india-canal-2008", "R", "crowd"), "--people must be"),
])
def test_approve_rejects_bad_input(seeded, downloaded, args, message):
    folder, lock = downloaded
    media.sync_manifest(seeded, MANIFEST, lock, media_dir=folder)
    with pytest.raises(media.MediaError, match=message):
        media.approve(seeded, *args)


def test_unapprove_removes_photo_from_intro(seeded, downloaded):
    folder, lock = downloaded
    media.sync_manifest(seeded, MANIFEST, lock, media_dir=folder)
    assert {m.slug for m, _ in media.intro_photos(seeded)} == PREREVIEWED
    media.unapprove(seeded, "nasa-delhi-haze-2016", "R. Viewer", "Not suitable")
    assert {m.slug for m, _ in media.intro_photos(seeded)} == PREREVIEWED - {"nasa-delhi-haze-2016"}


# ---- API ---------------------------------------------------------------------
def test_intro_api_is_empty_before_any_approval(client):
    response = client.get("/api/media/intro")
    assert response.status_code == 200 and response.json() == []


def test_intro_api_lists_only_approved_with_full_credit(client, downloaded):
    folder, lock = downloaded
    from sqlalchemy.orm import Session
    with Session(client.app.state.engine) as s:
        media.sync_manifest(s, MANIFEST, lock, media_dir=folder)
        media.approve(s, "delhi-badarpur-2012", "R. Viewer", "none")
    response = client.get("/api/media/intro")
    photos = {p["slug"]: p for p in response.json()}
    assert set(photos) == PREREVIEWED
    p = photos["delhi-badarpur-2012"]
    assert p["credit"] == "Jay Jarosz" and p["license_name"] == "CC BY-SA 4.0" and p["license_url"].startswith("https://")
    assert p["source_url"].startswith("https://commons.wikimedia.org/") and p["taken_year"] == 2012
    assert p["country_iso2"] == "IN" and p["country_name"] == "India" and p["url"] == "media/delhi-badarpur-2012.jpg"
    assert "public" in response.headers["cache-control"]
    assert "oxfam-drc-water-2012" not in photos  # unreviewed photos of people are never served


# ---- contact sheet -----------------------------------------------------------
def test_contact_sheet_escapes_text_and_shows_commands(downloaded):
    folder, lock = downloaded
    manifest = json.loads(json.dumps(MANIFEST))
    manifest["candidates"][0]["caption"] = "<script>alert(1)</script>"
    page = media_contact_sheet.build(manifest, lock, media_dir=folder)
    assert "<script>alert" not in page and "&lt;script&gt;" in page
    assert "approve-media oxfam-drc-water-2012" in page and "--consent-evidence" in page
