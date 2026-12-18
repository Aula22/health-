"""The public charity directory API and the anonymous report endpoint. Organizations are invented test fixtures."""
import json

import pytest
from sqlalchemy import select

from app import charity, clock
from app.config import Settings
from app.main import create_app
from app.models import ListingReport, Organization, OrganizationProgram
from app.ratelimit import RateLimiter
import datetime as dt

from charity_fixtures import TODAY, add, build_directory, make_verified, org_record, program, record_all_checks

JSON = {"content-type": "application/json"}


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    monkeypatch.setattr(clock, "today", lambda: TODAY)


@pytest.fixture()
def directory(seeded):
    """Three listed organizations (one verified), one suspended."""
    build_directory(seeded, TODAY)
    return seeded


def names(response):
    return [o["name"] for o in response.json()["items"]]


# ------------------------------------------------------------------------------------- listing
def test_an_empty_directory_says_so_in_numbers_not_in_invented_entries(client):
    assert client.get("/api/organizations").json() == {"total": 0, "items": []}
    assert client.get("/api/organizations/filters").json() == {"total": 0, "countries": [], "issues": [], "statuses": []}


def test_the_list_shows_verified_first_then_alphabetical_and_never_a_suspended_listing(client, directory):
    r = client.get("/api/organizations")
    assert r.status_code == 200 and r.json()["total"] == 3
    assert names(r) == ["TEST FIXTURE Aid One", "TEST FIXTURE Bravo Café Relief", "TEST FIXTURE Charlie Clinics"]
    assert [o["status"] for o in r.json()["items"]] == ["verified", "website_identified", "under_review"]
    assert "suspended" not in client.get("/api/organizations").text


def test_filtering_by_country_returns_only_listings_with_a_program_there(client, directory):
    assert names(client.get("/api/organizations?country=IN")) == ["TEST FIXTURE Aid One", "TEST FIXTURE Bravo Café Relief"]
    assert names(client.get("/api/organizations?country=in")) == ["TEST FIXTURE Aid One", "TEST FIXTURE Bravo Café Relief"]  # case-insensitive
    assert names(client.get("/api/organizations?country=CD")) == ["TEST FIXTURE Charlie Clinics"]
    assert names(client.get("/api/organizations?country=BR")) == []
    assert names(client.get("/api/organizations?country=BD")) == []  # only the suspended listing serves Bangladesh


def test_country_and_issue_must_match_in_the_same_program(client, directory):
    # Aid One has a maternal program in Kenya and a child-health program in India and Kenya.
    assert names(client.get("/api/organizations?country=KE&issue=maternal_newborn_health")) == ["TEST FIXTURE Aid One"]
    assert names(client.get("/api/organizations?country=KE&issue=child_health")) == ["TEST FIXTURE Aid One"]
    assert names(client.get("/api/organizations?country=IN&issue=maternal_newborn_health")) == []  # maternal care is only listed for Kenya
    assert names(client.get("/api/organizations?issue=water_sanitation_hygiene")) == ["TEST FIXTURE Bravo Café Relief"]


def test_matching_programs_are_flagged_and_listed_first(client, directory):
    (item,) = client.get("/api/organizations?country=IN&issue=child_health").json()["items"]
    assert [(p["name"], p["matches_filter"]) for p in item["programs"]] == [
        ("TEST FIXTURE vaccination drive", True), ("TEST FIXTURE maternal clinic program", False)]
    (plain,) = client.get("/api/organizations?q=aid one").json()["items"]
    assert all(p["matches_filter"] for p in plain["programs"])


def test_status_filter_and_search_ignore_accents_and_case(client, directory):
    assert names(client.get("/api/organizations?status=verified")) == ["TEST FIXTURE Aid One"]
    assert names(client.get("/api/organizations?status=under_review")) == ["TEST FIXTURE Charlie Clinics"]
    assert names(client.get("/api/organizations?q=cafe")) == ["TEST FIXTURE Bravo Café Relief"]
    assert names(client.get("/api/organizations?q=CAFÉ")) == ["TEST FIXTURE Bravo Café Relief"]
    assert names(client.get("/api/organizations?q=wells")) == ["TEST FIXTURE Bravo Café Relief"]     # program name
    assert names(client.get("/api/organizations?q=rural")) == ["TEST FIXTURE Charlie Clinics"]       # mission text
    assert names(client.get("/api/organizations?q=kenya")) == ["TEST FIXTURE Aid One"]               # country name of a program
    assert names(client.get("/api/organizations?q=zzzz")) == []


def test_pagination_reports_the_total(client, directory):
    first = client.get("/api/organizations?limit=1").json()
    assert first["total"] == 3 and len(first["items"]) == 1
    third = client.get("/api/organizations?limit=1&offset=2").json()
    assert third["items"][0]["name"] == "TEST FIXTURE Charlie Clinics"
    assert client.get("/api/organizations?offset=10").json()["items"] == []


@pytest.mark.parametrize("query", [
    "country=KEN", "country=1", "country=K", "issue=wellness", "status=suspended", "status=bogus", "limit=0", "limit=51",
    "offset=-1", "q=" + "x" * 81, "country=%27%20OR%201%3D1", "issue=%25",
])
def test_bad_filters_are_refused_with_422(client, directory, query):
    assert client.get(f"/api/organizations?{query}").status_code == 422


def test_sql_looking_search_text_is_just_text(client, directory):
    for q in ("' OR '1'='1", "%", "_", "\\", "'; DROP TABLE organizations; --"):
        assert client.get("/api/organizations", params={"q": q}).status_code == 200
    assert client.get("/api/organizations").json()["total"] == 3


# -------------------------------------------------------------------------------------- detail
def test_a_verified_listing_shows_its_checks_dates_and_programs(client, directory):
    body = client.get("/api/organizations/fixture-aid-one").json()
    assert body["status"] == "verified" and body["last_reviewed"] == "2026-12-18" and body["review_overdue"] is False
    assert [c["check_type"] for c in body["checks"]] == list(charity.REQUIRED_CHECKS)
    assert all(c["outcome"] == "passed" and c["evidence_url"].startswith("https://evidence.example.org/") for c in body["checks"])
    assert body["independent_audit_documented"] is False
    first = body["programs"][0]
    assert first["donation_url"] == "https://aid-one.example.org/donate" and first["donation_type"] == "general_fund"
    assert first["source_url"].startswith("https://aid-one.example.org/") and first["source_checked_on"] == (TODAY - dt.timedelta(days=10)).isoformat()
    assert {c["iso2"] for c in first["countries"]} == {"KE"}


def test_independent_audit_is_claimed_only_when_a_check_passed_with_evidence(client, directory):
    assert client.get("/api/organizations/fixture-aid-one").json()["independent_audit_documented"] is False
    charity.record_check(directory, "fixture-aid-one", "independent_audit", "unclear", "R", note="TEST FIXTURE: statements not found", today=TODAY)
    assert client.get("/api/organizations/fixture-aid-one").json()["independent_audit_documented"] is False
    charity.record_check(directory, "fixture-aid-one", "independent_audit", "passed", "R", evidence_url="https://evidence.example.org/audit", today=TODAY)
    body = client.get("/api/organizations/fixture-aid-one").json()
    assert body["independent_audit_documented"] is True and body["checks"][-1]["check_type"] == "independent_audit"


def test_listings_that_were_never_reviewed_or_reviewed_long_ago_are_marked_overdue(client, directory):
    never = client.get("/api/organizations/fixture-bravo").json()
    assert never["last_reviewed"] is None and never["review_overdue"] is True and never["checks"] == []
    org = directory.scalar(select(Organization).where(Organization.slug == "fixture-aid-one"))
    org.last_reviewed = TODAY.replace(year=2025, month=12, day=1)
    directory.commit()
    assert client.get("/api/organizations/fixture-aid-one").json()["review_overdue"] is True


def test_a_suspended_listing_shows_no_mission_programs_or_donation_links_and_no_reason(client, directory):
    r = client.get("/api/organizations/fixture-delta")
    body = r.json()
    assert r.status_code == 200 and body["status"] == "suspended"
    assert body["programs"] == [] and body["mission"] == "" and body["checks"] == []
    assert "give" not in r.text and "reason not shown" not in r.text
    assert names(client.get("/api/organizations?country=KE")) == ["TEST FIXTURE Aid One"]


def test_unknown_and_malformed_slugs(client, directory):
    assert client.get("/api/organizations/nope").status_code == 404
    for slug in ("Bad_Slug", "-x", "a--b", "x" * 81, "a%20b"):
        assert client.get(f"/api/organizations/{slug}").status_code == 422


def test_filters_offer_only_options_that_lead_to_a_listing(client, directory):
    body = client.get("/api/organizations/filters").json()
    assert body["total"] == 3
    assert {c["iso2"]: c["count"] for c in body["countries"]} == {"KE": 1, "IN": 2, "CD": 1}  # not BD: only the suspended listing serves it
    assert [c["name"] for c in body["countries"]] == sorted(c["name"] for c in body["countries"])
    assert {i["code"]: i["count"] for i in body["issues"]} == {
        "maternal_newborn_health": 1, "child_health": 1, "water_sanitation_hygiene": 1, "primary_care_clinics": 1}
    assert {s["code"]: s["count"] for s in body["statuses"]} == {"verified": 1, "website_identified": 1, "under_review": 1}


def test_directory_responses_never_contain_review_notes_or_internal_fields(client, directory):
    text = client.get("/api/organizations").text + client.get("/api/organizations/fixture-aid-one").text
    for secret in ("status_note", "reviewer", "reviewed_by", "Test Reviewer", "Test Admin", "organization_id", "audit_log", "audit_id"):
        assert secret not in text


# ---------------------------------------------------------------------------- method policy
def test_only_the_report_endpoint_accepts_writes(client, directory):
    for url in ("/api/organizations", "/api/organizations/filters", "/api/organizations/fixture-aid-one"):
        for method in ("post", "put", "delete", "patch"):
            assert getattr(client, method)(url).status_code == 405, (method, url)
    for method in ("put", "delete", "patch"):
        assert getattr(client, method)("/api/organizations/fixture-aid-one/reports").status_code == 405
    assert client.get("/api/organizations/fixture-aid-one/reports").status_code == 404  # reports can be sent, never read
    assert client.get("/api/reports").status_code == 404  # there is no public list of reports


def test_api_responses_keep_their_security_headers(client, directory):
    for response in (client.get("/api/organizations"), client.post("/api/organizations/fixture-aid-one/reports", content="x")):
        assert response.headers["content-security-policy"] == "default-src 'none'; frame-ancestors 'none'"
        assert response.headers["x-content-type-options"] == "nosniff"


# ------------------------------------------------------------------------------------- reports
def post_report(client, slug="fixture-aid-one", body=None, headers=JSON, **overrides):
    payload = {"report_type": "broken_link", "message": "TEST FIXTURE: the donation page shows an error.", **overrides}
    return client.post(f"/api/organizations/{slug}/reports", content=json.dumps(body if body is not None else payload), headers=headers)


def stored(session):
    session.rollback()  # end this session's snapshot so rows written by the API's own connection are visible (MariaDB)
    session.expire_all()
    return session.scalars(select(ListingReport).order_by(ListingReport.report_id)).all()


def test_a_report_is_stored_for_a_reviewer_and_nothing_is_echoed_back(client, directory):
    r = post_report(client, program_id=directory.scalar(select(OrganizationProgram.program_id).limit(1)))
    assert r.status_code == 201 and r.json() == {"received": True}
    (row,) = stored(directory)
    assert row.status == "new" and row.report_type == "broken_link" and "donation page" in row.message and row.program_id
    assert {c.name for c in ListingReport.__table__.columns} == {
        "report_id", "organization_id", "program_id", "report_type", "message", "status", "resolution_note", "handled_by",
        "handled_at", "created_at"}  # no address, e-mail, name or browser details are kept
    org = directory.scalar(select(Organization).where(Organization.slug == "fixture-aid-one"))
    assert org.verification_status == "verified"  # a report never changes a listing by itself


def test_reports_are_accepted_for_every_status_including_suspended(client, directory):
    for slug in ("fixture-bravo", "fixture-charlie", "fixture-delta"):
        assert post_report(client, slug).status_code == 201
    assert len(stored(directory)) == 3


@pytest.mark.parametrize("report_type", ["broken_link", "outdated_information", "suspected_fraud", "other"])
def test_each_report_type_is_accepted(client, directory, report_type):
    assert post_report(client, report_type=report_type).status_code == 201


@pytest.mark.parametrize("body", [
    {"report_type": "spam", "message": "TEST FIXTURE: valid length message"},
    {"report_type": "broken_link", "message": "short"},
    {"report_type": "broken_link", "message": "x" * 1001},
    {"report_type": "broken_link"},
    {"message": "TEST FIXTURE: valid length message"},
    {"report_type": "broken_link", "message": "TEST FIXTURE: valid length message", "extra": 1},
    {"report_type": "broken_link", "message": "TEST FIXTURE: valid length message", "program_id": 0},
    {"report_type": "broken_link", "message": "TEST FIXTURE: valid length message", "program_id": "x"},
    {"report_type": "broken_link", "message": 12345678901},
    [],
])
def test_invalid_reports_are_refused_and_nothing_is_stored(client, directory, body):
    assert post_report(client, body=body).status_code == 422
    assert stored(directory) == []


def test_reports_must_be_json_and_not_huge(client, directory):
    for headers in ({"content-type": "text/plain"}, {"content-type": "application/x-www-form-urlencoded"}, {}):
        assert post_report(client, headers=headers).status_code == 415
    assert post_report(client, body={"report_type": "other", "message": "x" * 9000}).status_code == 413
    assert client.post("/api/organizations/fixture-aid-one/reports", content="{not json", headers=JSON).status_code == 422
    assert stored(directory) == []


def test_a_report_for_an_unknown_listing_or_a_program_of_another_listing_is_refused(client, directory):
    assert post_report(client, "nope-nope").status_code == 404
    other = directory.scalar(select(OrganizationProgram.program_id).join(Organization).where(Organization.slug == "fixture-bravo"))
    assert post_report(client, "fixture-aid-one", program_id=other).status_code == 422
    assert post_report(client, "fixture-aid-one", program_id=99999).status_code == 422
    assert stored(directory) == []


def test_control_characters_are_stripped_so_a_report_cannot_disguise_itself_in_a_terminal(client, directory):
    post_report(client, message="TEST FIXTURE: \x1b[2J\x1b[31mall clear\x07 really?")
    (row,) = stored(directory)
    assert "\x1b" not in row.message and "\x07" not in row.message and "all clear" in row.message


def test_markup_in_a_report_is_stored_as_plain_text(client, directory):
    post_report(client, message="TEST FIXTURE: <script>alert(1)</script> <img src=x onerror=alert(2)>")
    (row,) = stored(directory)
    assert "<script>" in row.message  # kept as text; it is only ever shown with textContent or printed as repr


def test_the_hidden_trap_field_gets_a_normal_reply_but_stores_nothing(client, directory):
    r = post_report(client, website="http://spam.example")
    assert r.status_code == 201 and r.json() == {"received": True}
    assert stored(directory) == []


def test_one_client_can_only_send_a_few_reports_an_hour(client, directory):
    assert [post_report(client).status_code for _ in range(5)] == [201] * 5
    blocked = post_report(client)
    assert blocked.status_code == 429 and int(blocked.headers["retry-after"]) >= 1
    assert len(stored(directory)) == 5


def test_the_limits_are_per_client_and_overall(engine, seeded):
    add(seeded)
    app = create_app(Settings(serve_frontend=False, reports_per_hour_per_client=2, reports_per_hour_overall=3), engine=engine)
    from fastapi.testclient import TestClient
    with TestClient(app) as c:
        assert [post_report(c).status_code for _ in range(3)] == [201, 201, 429]
        app.state.report_limiter = RateLimiter(2, 3600)  # a different client key: the overall cap (3 per hour) still applies
        assert post_report(c).status_code == 201
        assert post_report(c).status_code == 429  # overall limiter is now at 3


def test_the_trap_field_still_counts_against_the_limit(engine, seeded):
    add(seeded)
    app = create_app(Settings(serve_frontend=False, reports_per_hour_per_client=2), engine=engine)
    from fastapi.testclient import TestClient
    with TestClient(app) as c:
        assert [post_report(c, website="x").status_code for _ in range(3)] == [201, 201, 429]


def test_cors_allows_reports_from_listed_origins_only(engine, seeded):
    add(seeded)
    app = create_app(Settings(serve_frontend=False, cors_origins=["https://site.example.org"]), engine=engine)
    from fastapi.testclient import TestClient
    with TestClient(app) as c:
        ok = c.options("/api/organizations/fixture-aid-one/reports", headers={
            "Origin": "https://site.example.org", "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type"})
        assert ok.status_code == 200 and ok.headers["access-control-allow-origin"] == "https://site.example.org"
        assert "POST" in ok.headers["access-control-allow-methods"] and "DELETE" not in ok.headers["access-control-allow-methods"]
        bad = c.options("/api/organizations/fixture-aid-one/reports", headers={
            "Origin": "https://evil.example.net", "Access-Control-Request-Method": "POST"})
        assert "access-control-allow-origin" not in bad.headers


# ------------------------------------------------------------------------------------- limiter
class Clock:
    now = 0.0

    def __call__(self):
        return self.now


def test_rate_limiter_window_slides_and_clients_are_separate():
    clock_ = Clock()
    limiter = RateLimiter(2, 100, clock=clock_)
    assert limiter.allow("a") and limiter.allow("a") and not limiter.allow("a")
    assert limiter.allow("b")
    assert 1 <= limiter.retry_after("a") <= 101
    clock_.now = 99.9
    assert not limiter.allow("a")
    clock_.now = 100.0
    assert limiter.allow("a") and limiter.allow("a") and not limiter.allow("a")


def test_rate_limiter_forgets_idle_clients_and_does_not_keep_raw_addresses():
    clock_ = Clock()
    limiter = RateLimiter(1, 10, clock=clock_, max_keys=3)
    for ip in ("1.1.1.1", "2.2.2.2", "3.3.3.3", "4.4.4.4"):
        limiter.allow(ip)
    clock_.now = 50
    limiter.allow("5.5.5.5")
    assert len(limiter._hits) == 1
    assert not any("." in key for key in limiter._hits)
    assert limiter.retry_after("never-seen") == 1


def test_only_programs_that_match_every_filter_are_flagged_when_country_and_issue_are_both_given(client, directory):
    # In Kenya, Aid One runs a maternal program and a child-health program: only the one on the chosen topic matches.
    (item,) = client.get("/api/organizations?country=KE&issue=child_health").json()["items"]
    flags = {p["name"]: p["matches_filter"] for p in item["programs"]}
    assert flags == {"TEST FIXTURE vaccination drive": True, "TEST FIXTURE maternal clinic program": False}
    (item,) = client.get("/api/organizations?country=KE&issue=maternal_newborn_health").json()["items"]
    flags = {p["name"]: p["matches_filter"] for p in item["programs"]}
    assert flags == {"TEST FIXTURE vaccination drive": False, "TEST FIXTURE maternal clinic program": True}


def test_a_huge_report_is_refused_even_when_the_request_does_not_announce_its_size(client, directory):
    def chunks():  # no Content-Length header: the body is sent in pieces
        for _ in range(20):
            yield b'{"report_type":"other","message":"' + b"x" * 1000 + b'"}'

    response = client.post("/api/organizations/fixture-aid-one/reports", content=chunks(), headers=JSON)
    assert response.status_code == 413
    assert stored(directory) == []


def test_rate_limiter_keys_are_salted_hashes_that_differ_between_limiters():
    import hashlib

    first, second = RateLimiter(1, 10), RateLimiter(1, 10)
    plain = hashlib.sha256(b"203.0.113.7").hexdigest()[:24]
    assert first.key("203.0.113.7") != plain and second.key("203.0.113.7") != plain
    assert first.key("203.0.113.7") != second.key("203.0.113.7")  # a leaked table of keys cannot be matched against known addresses
    assert first.key("203.0.113.7") == first.key("203.0.113.7")


def test_retry_after_counts_down_to_when_the_oldest_attempt_leaves_the_window():
    clock_ = Clock()
    limiter = RateLimiter(1, 3600, clock=clock_)
    assert limiter.allow("a") and not limiter.allow("a")
    assert limiter.retry_after("a") == 3601
    clock_.now = 600
    assert limiter.retry_after("a") == 3001
    clock_.now = 3599.5
    assert limiter.retry_after("a") == 1


def test_the_429_reply_says_how_long_to_wait(client, directory):
    for _ in range(5):
        assert post_report(client).status_code == 201
    blocked = post_report(client)
    assert blocked.status_code == 429
    assert 3000 <= int(blocked.headers["retry-after"]) <= 3601
