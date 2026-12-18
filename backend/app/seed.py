"""Reference data: ISO countries and the source registry. No statistics are seeded."""
import datetime as dt

import pycountry
from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Country, Source
from .text import fold

# Approved by the project manual (Part V). Additional sources need review first.
APPROVED_SOURCES = [
    ("World Health Organization – Data", "World Health Organization", "https://www.who.int/data"),
    ("WHO Global Health Observatory", "World Health Organization", "https://www.who.int/data/gho"),
    ("World Bank Open Data", "World Bank Group", "https://data.worldbank.org/"),
    ("UNICEF Data", "UNICEF", "https://data.unicef.org/"),
    ("UNESCO Institute for Statistics", "UNESCO", "https://uis.unesco.org/"),
    ("ILOSTAT", "International Labour Organization", "https://ilostat.ilo.org/"),
    ("UNDP Human Development Reports", "United Nations Development Programme", "https://hdr.undp.org/"),
]

# Suggested in the research notes but NOT approved: each needs a review before use.
PENDING_SOURCES = [
    ("IHME Global Burden of Disease", "Institute for Health Metrics and Evaluation",
     "https://www.healthdata.org/", "research_institution"),
    ("WHO/UNICEF Joint Monitoring Programme", "WHO and UNICEF",
     "https://washdata.org/", "intergovernmental"),
    ("FAOSTAT", "Food and Agriculture Organization", "https://www.fao.org/faostat/", "intergovernmental"),
    ("WHO Neglected Tropical Diseases", "World Health Organization",
     "https://www.who.int/health-topics/neglected-tropical-diseases", "intergovernmental"),
    ("Orphanet", "Orphanet (INSERM)", "https://www.orpha.net/", "reference_database"),
    ("NIH Genetic and Rare Diseases Information Center", "U.S. National Institutes of Health",
     "https://rarediseases.info.nih.gov/", "reference_database"),
    ("UNHCR Refugee Statistics", "UN Refugee Agency", "https://www.unhcr.org/refugee-statistics/", "intergovernmental"),
    ("Humanitarian Data Exchange", "UN OCHA", "https://data.humdata.org/", "intergovernmental"),
]


def seed_reference_data(session: Session) -> dict[str, int]:
    """Idempotent: safe to run repeatedly."""
    counts = {"countries_added": 0, "countries_updated": 0, "sources_added": 0}

    existing = {c.iso2: c for c in session.scalars(select(Country))}
    for item in pycountry.countries:
        name = getattr(item, "common_name", None) or item.name
        official = getattr(item, "official_name", None)
        row = existing.get(item.alpha_2)
        if row is None:
            session.add(
                Country(
                    iso2=item.alpha_2,
                    iso3=item.alpha_3,
                    iso_numeric=getattr(item, "numeric", None),
                    name=name,
                    official_name=official,
                    sort_name=fold(name),
                )
            )
            counts["countries_added"] += 1
        elif (row.name, row.official_name) != (name, official):
            row.name, row.official_name, row.sort_name = name, official, fold(name)
            counts["countries_updated"] += 1

    known_sources = {s.name for s in session.scalars(select(Source))}
    now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    for name, publisher, url in APPROVED_SOURCES:
        if name not in known_sources:
            session.add(Source(name=name, publisher=publisher, homepage_url=url,
                               source_type="intergovernmental", approval_status="approved",
                               approved_at=now, review_notes="Approved in the project manual (Part V)."))
            counts["sources_added"] += 1
    for name, publisher, url, source_type in PENDING_SOURCES:
        if name not in known_sources:
            session.add(Source(name=name, publisher=publisher, homepage_url=url,
                               source_type=source_type, approval_status="pending_review",
                               review_notes="Suggested in research notes; review required before use."))
            counts["sources_added"] += 1

    session.commit()
    return counts
