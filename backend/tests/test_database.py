import datetime as dt

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, OperationalError, StatementError

from app.models import Country, CountryStatistic, Indicator, MediaAsset, Source, SourceDataset
from app.seed import seed_reference_data
from app.text import fold


def expect_constraint(session, constraint):
    """Commit and require the database to refuse it because of the named CHECK constraint.

    SQLite raises IntegrityError; MariaDB raises OperationalError (4025); MySQL 8 raises
    IntegrityError (3819). All name the constraint in the message.
    """
    with pytest.raises((IntegrityError, OperationalError)) as caught:
        session.commit()
    session.rollback()
    assert constraint in str(caught.value), f"expected {constraint!r}, got: {caught.value}"


def _scaffold(session):
    source = session.scalar(select(Source).where(Source.approval_status == "approved"))
    dataset = SourceDataset(source_id=source.source_id, title="Test dataset",
                            dataset_url="https://example.org/d", retrieval_date=dt.date(2026, 12, 1))
    indicator = Indicator(code="TEST_IND", name="Test indicator", category="education", definition="Demo.")
    session.add_all([dataset, indicator])
    session.commit()
    country = session.scalar(select(Country).where(Country.iso2 == "KE"))
    return country, indicator, dataset


def _stat(country, indicator, dataset, **overrides):
    values = dict(country_id=country.country_id, indicator_id=indicator.indicator_id,
                  dataset_id=dataset.dataset_id, value_numeric=1, reporting_year=2020, data_type="estimated")
    values.update(overrides)
    return CountryStatistic(**values)


def test_seed_loads_every_iso_country_and_is_idempotent(seeded):
    first = seeded.scalar(select(func.count()).select_from(Country))
    assert first >= 249
    seed_reference_data(seeded)
    assert seeded.scalar(select(func.count()).select_from(Country)) == first


def test_seed_inserts_no_statistics(seeded):
    assert seeded.scalar(select(func.count()).select_from(CountryStatistic)) == 0


def test_only_manual_sources_are_approved(seeded):
    approved = {s.name for s in seeded.scalars(select(Source).where(Source.approval_status == "approved"))}
    assert "World Bank Open Data" in approved and "ILOSTAT" in approved
    assert "IHME Global Burden of Disease" not in approved
    pending = {s.name for s in seeded.scalars(select(Source).where(Source.approval_status == "pending_review"))}
    assert "IHME Global Burden of Disease" in pending


def test_fold_removes_accents_and_case():
    assert fold("Côte d'Ivoire") == "cote d'ivoire"
    assert fold("Türkiye") == "turkiye"


def test_duplicate_country_code_rejected(seeded):
    seeded.add(Country(iso2="KE", iso3="XXX", name="Dup", sort_name="dup"))
    with pytest.raises(IntegrityError):
        seeded.commit()
    seeded.rollback()


def test_statistic_needs_exactly_one_value(seeded):
    country, indicator, dataset = _scaffold(seeded)
    for bad in (dict(value_numeric=None, value_text=None), dict(value_numeric=1, value_text="x")):
        seeded.add(_stat(country, indicator, dataset, **bad))
        expect_constraint(seeded, "exactly_one_value")


def test_statistic_rejects_unknown_data_type(seeded):
    country, indicator, dataset = _scaffold(seeded)
    seeded.add(_stat(country, indicator, dataset, data_type="guess"))
    with pytest.raises(StatementError, match="not among the defined enum values"):
        seeded.commit()  # refused by SQLAlchemy before the database is reached
    seeded.rollback()


def test_statistic_rejects_year_outside_range(seeded):
    country, indicator, dataset = _scaffold(seeded)
    for year in (1899, 3000):
        seeded.add(_stat(country, indicator, dataset, reporting_year=year))
        expect_constraint(seeded, "year_range")


def test_database_itself_rejects_unknown_data_type(seeded):
    """Bypass the ORM: the CHECK constraint must still refuse a bad value."""
    from sqlalchemy import text
    country, indicator, dataset = _scaffold(seeded)
    insert = text("INSERT INTO country_statistics (country_id, indicator_id, dataset_id, value_numeric, "
                  "reporting_year, data_type) VALUES (:c, :i, :d, 1, 2020, 'guess')")
    with pytest.raises((IntegrityError, OperationalError)) as caught:
        seeded.execute(insert, {"c": country.country_id, "i": indicator.indicator_id, "d": dataset.dataset_id})
    seeded.rollback()
    assert "data_type" in str(caught.value)


def test_duplicate_observation_rejected(seeded):
    country, indicator, dataset = _scaffold(seeded)
    seeded.add(_stat(country, indicator, dataset))
    seeded.commit()
    seeded.add(_stat(country, indicator, dataset))
    with pytest.raises(IntegrityError):
        seeded.commit()
    seeded.rollback()


def test_two_datasets_may_report_different_figures(seeded):
    country, indicator, dataset = _scaffold(seeded)
    other = SourceDataset(source_id=dataset.source_id, title="Other", dataset_url="https://example.org/o",
                          retrieval_date=dt.date(2026, 12, 1))
    seeded.add(other)
    seeded.commit()
    seeded.add_all([_stat(country, indicator, dataset, value_numeric=10),
                    _stat(country, indicator, other, value_numeric=12)])
    seeded.commit()
    assert seeded.scalar(select(func.count()).select_from(CountryStatistic)) == 2


def test_cannot_delete_country_or_dataset_that_has_statistics(seeded):
    country, indicator, dataset = _scaffold(seeded)
    seeded.add(_stat(country, indicator, dataset))
    seeded.commit()
    for obj in (country, dataset):
        seeded.delete(obj)
        with pytest.raises(IntegrityError):
            seeded.commit()
        seeded.rollback()


def test_approved_source_requires_approval_date(session):
    session.add(Source(name="X", publisher="X", homepage_url="https://x.org", source_type="intergovernmental",
                       approval_status="approved"))
    expect_constraint(session, "approved_has_date")


def _media(**overrides):
    values = dict(slug="p1", file_path="media/p1.jpg")
    values.update(overrides)
    return MediaAsset(**values)


REVIEWED = dict(credit="Photographer", license_name="CC BY 4.0", alt_text="A clinic", reviewed_by="A. Reviewer",
                reviewed_at=dt.datetime(2026, 12, 1), approved_for_intro=True)


def test_photo_defaults_to_unreviewed_unknown_people_and_pending_consent(session):
    session.add(_media())
    session.commit()
    row = session.scalar(select(MediaAsset))
    assert row.approved_for_intro is False
    assert (row.people_depicted, row.subject_consent) == ("unknown", "consent_pending")


def test_photo_slug_is_unique(session):
    session.add_all([_media(), _media()])
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


@pytest.mark.parametrize("missing", ["credit", "license_name", "alt_text", "reviewed_by", "reviewed_at"])
def test_photo_cannot_be_approved_without_each_required_field(session, missing):
    values = {**REVIEWED, "people_depicted": "none", "subject_consent": "not_applicable", missing: None}
    session.add(_media(**values))
    expect_constraint(session, "intro_requires_review")


def test_photo_with_unknown_people_can_never_be_approved(session):
    session.add(_media(**REVIEWED, people_depicted="unknown", subject_consent="not_applicable"))
    expect_constraint(session, "intro_requires_review")


def test_photo_with_pending_or_refused_consent_cannot_be_approved(session):
    for consent in ("consent_pending", "consent_not_obtained"):
        session.add(_media(**REVIEWED, people_depicted="none", subject_consent=consent))
        expect_constraint(session, "intro_requires_review")


@pytest.mark.parametrize("people", ["adults", "minors"])
def test_people_cannot_be_marked_consent_not_applicable(session, people):
    session.add(_media(people_depicted=people, subject_consent="not_applicable"))
    expect_constraint(session, "people_need_consent_decision")


def test_documented_consent_needs_written_evidence(session):
    session.add(_media(**REVIEWED, people_depicted="minors", subject_consent="consent_documented"))
    expect_constraint(session, "consent_has_evidence")


def test_photo_without_people_can_be_approved(session):
    session.add(_media(**REVIEWED, people_depicted="none", subject_consent="not_applicable"))
    session.commit()


@pytest.mark.parametrize("people", ["adults", "minors"])
def test_photo_of_people_approved_only_with_documented_consent(session, people):
    session.add(_media(**REVIEWED, people_depicted=people, subject_consent="consent_documented",
                       consent_evidence="Release statement published with the image"))
    session.commit()
