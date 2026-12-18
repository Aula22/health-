"""The administrator's command line for the charity directory. Records are invented test fixtures."""
import json

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import cli
from app.config import Settings
from app.database import make_engine
from app.models import AuditLog, ListingReport, Organization
from charity_fixtures import org_record


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("GA_DATABASE_URL", f"sqlite:///{tmp_path / 'cli.db'}")
    cli.main(["init-db"])
    cli.main(["seed"])
    return tmp_path


def run(*argv):
    cli.main(list(argv))


def write(tmp_path, data, name="orgs.json"):
    path = tmp_path / name
    path.write_text(json.dumps(data), encoding="utf-8")
    return str(path)


def db():
    return Session(make_engine(Settings().database_url))


def test_import_one_record_or_a_list_and_see_it_in_the_list(env, capsys):
    run("org-import", write(env, [org_record("fixture-a"), org_record("fixture-b")]), "--reviewer", "Pat")
    out = capsys.readouterr().out
    assert "Created fixture-a with 1 program(s)." in out and "Created fixture-b" in out
    run("org-import", write(env, org_record("fixture-a")), "--reviewer", "Pat")
    assert "Updated fixture-a" in capsys.readouterr().out
    run("org-list")
    out = capsys.readouterr().out
    assert "fixture-a" in out and "website_identified" in out and "never" in out
    assert "to verify:" in out and "legal_identity: not reviewed yet" in out


def test_bad_files_stop_with_a_plain_message_and_change_nothing(env, capsys):
    for path, expect in ((str(env / "missing.json"), "Could not read"), (write(env, {"slug": "x"}, "bad.json"), "name")):
        with pytest.raises(SystemExit) as stop:
            run("org-import", path, "--reviewer", "Pat")
        assert str(stop.value).startswith("Not done:") and expect in str(stop.value)
    (env / "notjson.json").write_text("{oops", encoding="utf-8")
    with pytest.raises(SystemExit, match="Could not read"):
        run("org-import", str(env / "notjson.json"), "--reviewer", "Pat")
    with db() as s:
        assert s.scalars(select(Organization)).all() == []


def test_the_whole_verification_flow_from_the_command_line(env, capsys):
    run("org-import", write(env, org_record("fixture-a")), "--reviewer", "Pat")
    with pytest.raises(SystemExit, match="Still needed"):
        run("org-status", "fixture-a", "verified", "--reviewer", "Sam")
    for name in ("legal_identity", "official_website", "published_mission", "documented_activities",
                 "country_relationship", "financial_transparency", "donation_destination"):
        run("org-check", "fixture-a", name, "passed", "--reviewer", "Sam", "--evidence-url", f"https://evidence.example.org/{name}")
    capsys.readouterr()
    run("org-status", "fixture-a", "verified", "--reviewer", "Sam")
    assert "fixture-a is now verified." in capsys.readouterr().out
    run("org-status", "fixture-a", "suspended", "--reviewer", "Sam", "--note", "TEST FIXTURE: reason")
    with pytest.raises(SystemExit, match="needs a note"):
        run("org-status", "fixture-a", "under_review", "--reviewer", "Sam")
    run("audit-list")
    out = capsys.readouterr().out
    assert "organization.status" in out and "verified -> suspended" in out and "Sam" in out and "check.record" in out


def test_check_errors_are_explained(env):
    run("org-import", write(env, org_record("fixture-a")), "--reviewer", "Pat")
    with pytest.raises(SystemExit, match="evidence link"):
        run("org-check", "fixture-a", "official_website", "passed", "--reviewer", "Sam")
    with pytest.raises(SystemExit, match="needs a note"):
        run("org-check", "fixture-a", "official_website", "failed", "--reviewer", "Sam")
    with pytest.raises(SystemExit, match="No organization"):
        run("org-check", "nope", "official_website", "failed", "--reviewer", "Sam", "--note", "x")
    with pytest.raises(SystemExit):  # argparse refuses an unknown check name
        run("org-check", "fixture-a", "vibes", "passed", "--reviewer", "Sam")
    with pytest.raises(SystemExit):
        run("org-check", "fixture-a", "official_website", "passed")  # no reviewer


def test_reports_can_be_listed_and_handled(env, capsys):
    run("org-import", write(env, org_record("fixture-a")), "--reviewer", "Pat")
    with db() as s:
        oid = s.scalar(select(Organization.organization_id))
        s.add(ListingReport(organization_id=oid, report_type="suspected_fraud", message="TEST FIXTURE: looks wrong \x1b[31m"))
        s.commit()
    capsys.readouterr()
    run("reports-list")
    out = capsys.readouterr().out
    assert "#1 [new]" in out and "suspected_fraud" in out and "\x1b" not in out  # printed as a repr, so it cannot recolour the terminal
    with pytest.raises(SystemExit, match="needs a note"):
        run("report-handle", "1", "resolved", "--handler", "Sam")
    run("report-handle", "1", "resolved", "--handler", "Sam", "--note", "TEST FIXTURE: checked, link updated")
    run("reports-list", "--status", "new")
    assert "#1" not in capsys.readouterr().out.split("is now resolved.")[-1]
    with db() as s:
        assert s.scalar(select(AuditLog).where(AuditLog.action == "report.handle")).actor == "Sam"
