from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Source
from ..schemas import SourceOut

router = APIRouter(prefix="/sources", tags=["sources"])


@router.get("", response_model=list[SourceOut])
def list_approved_sources(db: Session = Depends(get_db)) -> list[Source]:
    """The public source registry. Only approved sources are listed."""
    stmt = select(Source).where(Source.approval_status == "approved").order_by(Source.name)
    return list(db.scalars(stmt).all())
