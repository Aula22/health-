"""The read-only copy answers exactly like the server (Phase 7).

The copy has no server, so js/static-api.js re-does the server's filtering over saved JSON files. This test builds a database (with invented,
labelled test listings, including accents and several countries and topics), saves the API's answers the way tools/export_static.py does,
then asks the real server and the script (run in Node) the same few hundred questions and requires identical answers, errors included.
"""
import itertools
import json
import random
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app import clock
from app.config import Settings
from app.database import Base, make_engine
from app.main import create_app
from app.seed import seed_reference_data
from tests import charity_fixtures as fx

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import export_static  # noqa: E402

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")

NODE_RUNNER = """
const fs = require('fs'), path = require('path');
const api = require(process.argv[1]);
const dir = process.argv[2];
const loader = (name) => JSON.parse(fs.readFileSync(path.join(dir, name + '.json'), 'utf8'));
const s = api.create(loader);
const questions = JSON.parse(fs.readFileSync(0, 'utf8'));
Promise.all(questions.map(q => s.get(q.path, q.params).then(
  body => ({status: 200, body}), err => ({status: err.status, body: null})))).then(r => process.stdout.write(JSON.stringify(r)));
"""


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("static")
    patch = pytest.MonkeyPatch()
    patch.setattr(clock, "today", lambda: fx.TODAY)
    engine = make_engine(f"sqlite:///{tmp / 'db.sqlite'}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        seed_reference_data(session)
        fx.build_directory(session, fx.TODAY)
        fx.add(session, "fixture-cafe", name="TEST FIXTURE Café Médical Ñandú",
               mission="TEST FIXTURE: an invented mission with accents, about health posts near Abidjan.",
               programs=[fx.program(name="TEST FIXTURE Santé communautaire", issue_category="child_health", countries=["CI", "KE"],
                                    source_url="https://cafe.example.org/p", donation_url=None, donation_type="not_disclosed", donation_note=None),
                         fx.program(name="TEST FIXTURE Aide d'urgence", issue_category="water_sanitation_hygiene", countries=["CI"],
                                    source_url="https://cafe.example.org/q", donation_url=None, donation_type="not_disclosed", donation_note=None)])
    client = TestClient(create_app(Settings(_env_file=None, serve_frontend=False), engine=engine))
    out = tmp / "site"
    export_static.render_api(client, out)
    yield client, out / "api"
    patch.undo()
    engine.dispose()


def both(site, questions):
    """(what the server said, what the script said) for each question: {path, params}."""
    client, api_dir = site
    answered = []
    for q in questions:
        response = client.get("/api" + q["path"], params=q["params"])
        answered.append({"status": response.status_code, "body": response.json() if response.status_code == 200 else None})
    done = subprocess.run(["node", "-e", NODE_RUNNER, str(ROOT / "frontend" / "js" / "static-api.js"), str(api_dir)],
                          input=json.dumps(questions), capture_output=True, text=True, check=True)
    return answered, json.loads(done.stdout)


def same(site, questions):
    server, script = both(site, questions)
    for q, a, b in zip(questions, server, script):
        assert a == b, f"{q} differs: server {str(a)[:300]} / script {str(b)[:300]}"
    return server


def test_the_fixture_data_is_rich_enough_to_mean_something(site):
    client, _ = site
    assert client.get("/api/organizations").json()["total"] == 4          # Delta is suspended and never listed
    assert any("Café" in o["name"] for o in client.get("/api/organizations").json()["items"])


def test_country_lists_and_searches_match_the_server(site):
    queries = [None, "", "a", "ind", "India", " ind ", "IND", "in", "turkiye", "türkiye", "côte", "cote d'iv", "CI", "civ", "xyz-no-match", "%", "_", "a%", "united",
               "stan", "é", "ß", "congo", "KE", "ken", "Korea"]
    limits, offsets = [None, "1", "5", "300"], [None, "0", "3", "400"]
    questions = [{"path": "/countries", "params": {k: v for k, v in (("q", q), ("limit", lim), ("offset", off)) if v is not None}}
                 for q, lim, off in itertools.product(queries, limits, offsets)]
    answers = same(site, questions)
    assert sum(1 for a in answers if a["status"] == 200 and a["body"]["total"] > 0) > 100


def test_invalid_country_list_requests_fail_the_same_way(site):
    questions = [{"path": "/countries", "params": p} for p in
                 ({"limit": "0"}, {"limit": "301"}, {"limit": "abc"}, {"offset": "-1"}, {"offset": "x"}, {"q": "x" * 81}, {"q": "x" * 80}, {"limit": "1.5"})]
    answers = same(site, questions)
    assert [a["status"] for a in answers] == [422, 422, 422, 422, 422, 422, 200, 422]


def test_single_countries_and_their_profiles_match_the_server(site):
    codes = ["IN", "in", "IND", "ind", "KE", "KEN", "CI", "CIV", "XX", "ZZZ", "QQ", "AAAAA", "A1", "i"]
    questions = [{"path": f"/countries/{c}", "params": {}} for c in codes] + [{"path": f"/countries/{c}/profile", "params": {}} for c in codes]
    answers = same(site, questions)
    assert answers[0]["status"] == 200 and answers[8]["status"] == 404


def test_the_directory_filters_match_the_server(site):
    countries = [None, "KE", "ke", "IN", "CD", "CI", "BD", "XX"]
    issues = [None, "child_health", "water_sanitation_hygiene", "primary_care_clinics", "maternal_newborn_health"]
    statuses = [None, "verified", "website_identified", "under_review"]
    texts = [None, "water", "cafe", "CAFÉ", "Médical", "wells", "kenya", "india", "côte d'ivoire", "nothing-like-this", "ñandu", "santé", "TEST FIXTURE"]
    limits, offsets = [None, "1", "2"], [None, "1"]
    combos = list(itertools.product(countries, issues, statuses, texts, limits, offsets))
    random.Random(7).shuffle(combos)
    questions = [{"path": "/organizations", "params": {k: v for k, v in zip(("country", "issue", "status", "q", "limit", "offset"), combo) if v is not None}}
                 for combo in combos[:500]]
    questions += [{"path": "/organizations", "params": {}}] + [{"path": "/organizations", "params": {"country": c}} for c in countries[1:]]
    questions += [{"path": "/organizations", "params": {"issue": i}} for i in issues[1:]]
    answers = same(site, questions)
    assert any(a["status"] == 200 and a["body"]["total"] == 0 for a in answers) and any(a["status"] == 200 and a["body"]["total"] >= 3 for a in answers)


def test_matching_programs_come_first_exactly_as_on_the_server(site):
    answers = same(site, [{"path": "/organizations", "params": {"country": "CI"}}, {"path": "/organizations", "params": {"issue": "child_health"}},
                          {"path": "/organizations", "params": {"country": "KE", "issue": "water_sanitation_hygiene"}}])
    programs = [p for a in answers for o in a["body"]["items"] for p in o["programs"]]
    assert any(p["matches_filter"] for p in programs) and any(not p["matches_filter"] for p in programs)


def test_wrong_directory_filters_fail_the_same_way(site):
    questions = [{"path": "/organizations", "params": p} for p in
                 ({"status": "suspended"}, {"status": "bogus"}, {"country": "KEN"}, {"country": "1"}, {"limit": "0"}, {"limit": "51"}, {"offset": "-1"}, {"q": "x" * 81})]
    answers = same(site, questions)
    assert all(a["status"] == 422 for a in answers)


def test_the_other_lists_and_filters_are_passed_through_unchanged(site):
    questions = [{"path": p, "params": {}} for p in ("/indicators", "/sources", "/media/intro", "/organizations/filters")]
    answers = same(site, questions)
    assert answers[1]["body"] and answers[3]["body"]["total"] == 4


def test_single_listings_match_and_unknown_paths_are_not_found(site):
    questions = [{"path": f"/organizations/{s}", "params": {}} for s in ("fixture-aid-one", "fixture-bravo", "fixture-cafe", "no-such-listing")]
    assert [a["status"] for a in same(site, questions)] == [200, 200, 200, 404]
    # The one deliberate difference: the server answers a suspended listing's address with an empty shell; the copy does not contain it at all.
    server, script = both(site, [{"path": "/organizations/fixture-delta", "params": {}}])
    assert server[0]["status"] == 200 and server[0]["body"]["mission"] == "" and script[0]["status"] == 404
    server, script = both(site, [{"path": "/auth/me", "params": {}}, {"path": "/compare", "params": {"countries": "IN,KE", "indicator": "wdi.x"}},
                                 {"path": "/community/posts", "params": {}}])
    assert [a["status"] for a in script] == [404, 404, 404]


def test_the_script_answers_with_nothing_but_the_saved_files(site):
    """The data folder is the only thing it reads: every file it can ask for exists and parses."""
    _, api_dir = site
    for name in ("countries", "indicators", "sources", "media/intro", "organizations", "organizations/filters"):
        json.loads((api_dir / f"{name}.json").read_text(encoding="utf-8"))
    assert len(list((api_dir / "profiles").glob("*.json"))) == json.loads((api_dir / "countries.json").read_text(encoding="utf-8"))["total"]
