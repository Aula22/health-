from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import clock, profile
from ..database import get_db
from ..models import Country, Indicator
from ..schemas import ComparisonOut, IndicatorSummaryOut, ProfileOut

router = APIRouter(tags=["profiles"])

CODE_PATTERN = r"^[A-Za-z]{2,3}$"
MIN_COMPARE, MAX_COMPARE = 2, 5


def find_country(db: Session, code: str) -> Country | None:
    column = Country.iso2 if len(code) == 2 else Country.iso3
    return db.scalar(select(Country).where(column == code.upper()))


@router.get("/countries/{code}/profile", response_model=ProfileOut)
def get_profile(code: str = Path(pattern=CODE_PATTERN, description="ISO 3166-1 alpha-2 or alpha-3"),
                db: Session = Depends(get_db)) -> ProfileOut:
    """All profile sections with their statistics, sources and caveats. Missing data is reported as unavailable."""
    country = find_country(db, code)
    if country is None:
        raise HTTPException(status_code=404, detail="Country not found")
    return profile.build_profile(db, country, clock.today())


@router.get("/indicators", response_model=list[IndicatorSummaryOut])
def get_indicators(db: Session = Depends(get_db)) -> list[IndicatorSummaryOut]:
    """Numeric indicators that have data from an approved source (used by the comparison tool)."""
    return profile.list_indicators(db)


@router.get("/compare", response_model=ComparisonOut)
def compare(countries: str = Query(min_length=2, max_length=60, description="2 to 5 ISO codes, comma-separated"),
            indicator: str = Query(pattern=r"^[A-Za-z0-9._-]{1,80}$"),
            db: Session = Depends(get_db)) -> ComparisonOut:
    """One indicator for several countries, with a plain statement of why the numbers may not be comparable."""
    codes = [c.strip() for c in countries.split(",")]
    if any(not _valid(c) for c in codes):
        raise HTTPException(status_code=422, detail="countries must be ISO 3166-1 codes separated by commas")
    found: list[Country] = []
    for code in codes:
        country = find_country(db, code)
        if country is None:
            raise HTTPException(status_code=404, detail=f"Country not found: {code.upper()}")
        if country.country_id not in {c.country_id for c in found}:
            found.append(country)
    if not MIN_COMPARE <= len(found) <= MAX_COMPARE:
        raise HTTPException(status_code=422, detail=f"compare {MIN_COMPARE} to {MAX_COMPARE} different countries")
    row = db.scalar(select(Indicator).where(Indicator.code == indicator))
    if row is None:
        raise HTTPException(status_code=404, detail="Indicator not found")
    if row.value_kind != "numeric":
        raise HTTPException(status_code=422, detail="Only numeric indicators can be compared")
    return profile.build_comparison(db, found, row, clock.today())


def _valid(code: str) -> bool:
    return 2 <= len(code) <= 3 and code.isascii() and code.isalpha()
