from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from ..database import get_db
from ..media import intro_photos
from ..schemas import IntroPhoto

router = APIRouter(prefix="/media", tags=["media"])


@router.get("/intro", response_model=list[IntroPhoto])
def intro(response: Response, db: Session = Depends(get_db)) -> list[IntroPhoto]:
    """Photos a person has reviewed and approved for the opening intro. Possibly empty."""
    response.headers["Cache-Control"] = "public, max-age=300"
    return [
        IntroPhoto(
            slug=m.slug, url=m.file_path, caption=m.caption or "", alt_text=m.alt_text or "",
            credit=m.credit or "", license_name=m.license_name or "", license_url=m.license_url,
            source_url=m.source_url, taken_year=m.taken_year, theme=m.theme,
            country_iso2=c.iso2 if c else None, country_name=c.name if c else None,
        )
        for m, c in intro_photos(db)
    ]
