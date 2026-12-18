from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Country
from ..schemas import CountryList, CountryOut
from ..text import fold

router = APIRouter(prefix="/countries", tags=["countries"])


def _escape_like(value: str) -> str:
    return value.replace("!", "!!").replace("%", "!%").replace("_", "!_")


@router.get("", response_model=CountryList)
def list_countries(
    q: str | None = Query(None, max_length=80, description="Name or ISO code"),
    limit: int = Query(300, ge=1, le=300),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
) -> CountryList:
    """Alphabetical list. Search ignores case and accents ("turkiye" finds Türkiye)."""
    stmt = select(Country)
    query = fold(q) if q else ""
    if query:
        pattern = f"%{_escape_like(query)}%"
        code = query.upper()
        stmt = stmt.where(
            or_(
                Country.sort_name.like(pattern, escape="!"),
                Country.iso2 == code,
                Country.iso3 == code,
            )
        )
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(Country.sort_name, Country.iso2).limit(limit).offset(offset)).all()
    return CountryList(total=total, items=rows)


@router.get("/{code}", response_model=CountryOut)
def get_country(
    code: str = Path(pattern=r"^[A-Za-z]{2,3}$", description="ISO 3166-1 alpha-2 or alpha-3"),
    db: Session = Depends(get_db),
) -> Country:
    column = Country.iso2 if len(code) == 2 else Country.iso3
    country = db.scalar(select(Country).where(column == code.upper()))
    if country is None:
        raise HTTPException(status_code=404, detail="Country not found")
    return country
