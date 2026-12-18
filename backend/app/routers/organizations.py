from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import charity, clock, directory
from ..database import get_db
from ..models import ISSUE_CATEGORIES, ListingReport, Organization, OrganizationProgram
from ..schemas import OrganizationFilters, OrganizationList, OrganizationOut, ReportIn, ReportReceived

router = APIRouter(prefix="/organizations", tags=["organizations"])

SLUG = Path(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=80)
MAX_BODY_BYTES = 8 * 1024


@router.get("", response_model=OrganizationList)
def list_organizations(
    country: Annotated[str | None, Query(pattern=r"^[A-Za-z]{2}$", description="ISO 3166-1 alpha-2")] = None,
    issue: Annotated[str | None, Query(max_length=40)] = None,
    status: Annotated[str | None, Query(max_length=30)] = None,
    q: Annotated[str | None, Query(max_length=80)] = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    db: Session = Depends(get_db),
) -> OrganizationList:
    """Listings with a documented program matching the filters. Suspended listings never appear.

    Verified listings come first, then alphabetical. A listing is only returned for `country` when one
    of its documented programs serves that country (and for `issue` when that program is on that topic).
    """
    if issue is not None and issue not in ISSUE_CATEGORIES:
        raise HTTPException(status_code=422, detail="Unknown issue")
    if status is not None and status not in directory.PUBLIC_STATUSES:
        raise HTTPException(status_code=422, detail="status must be verified, website_identified or under_review")
    items = directory.list_public(db, clock.today(), country.upper() if country else None, issue, status, q)
    return OrganizationList(total=len(items), items=items[offset:offset + limit])


@router.get("/filters", response_model=OrganizationFilters)
def get_filters(db: Session = Depends(get_db)) -> OrganizationFilters:
    """The countries, topics and statuses that have at least one listing, with counts."""
    return directory.filters(db)


@router.get("/{slug}", response_model=OrganizationOut)
def get_organization(slug: str = SLUG, db: Session = Depends(get_db)) -> OrganizationOut:
    found = directory.get_public(db, slug, clock.today())
    if found is None:
        raise HTTPException(status_code=404, detail="Organization not found")
    return found


@router.post("/{slug}/reports", response_model=ReportReceived, status_code=201)
async def report_listing(request: Request, response: Response, slug: str = SLUG, db: Session = Depends(get_db)) -> ReportReceived:
    """Anonymous report of a broken link, outdated information or suspected fraud.

    Nothing identifying is stored: no address, no account, no e-mail. A reviewer reads every report.
    """
    if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
        raise HTTPException(status_code=415, detail="Send JSON (Content-Type: application/json)")
    try:
        if int(request.headers.get("content-length") or "0") > MAX_BODY_BYTES:
            raise HTTPException(status_code=413, detail="Report is too large")
    except ValueError:
        raise HTTPException(status_code=400, detail="Bad Content-Length") from None
    raw = await request.body()
    if len(raw) > MAX_BODY_BYTES:
        raise HTTPException(status_code=413, detail="Report is too large")
    try:
        body = ReportIn.model_validate_json(raw)
    except ValueError as error:
        raise HTTPException(status_code=422, detail="The report is not valid: check the type and write 10 to 1000 characters") from error

    client = request.client.host if request.client else "unknown"
    per_client, overall = request.app.state.report_limiter, request.app.state.report_limiter_overall
    if not per_client.allow(client) or not overall.allow("all"):
        retry = per_client.retry_after(client)
        raise HTTPException(status_code=429, detail="Too many reports. Please try again later.",
                            headers={"Retry-After": str(retry)})
    if body.website:  # a bot filled the hidden field: answer as if it worked, store nothing
        return ReportReceived()

    org = db.scalar(select(Organization).where(Organization.slug == slug))
    if org is None:
        raise HTTPException(status_code=404, detail="Organization not found")
    if body.program_id is not None:
        owner = db.scalar(select(OrganizationProgram.organization_id).where(OrganizationProgram.program_id == body.program_id))
        if owner != org.organization_id:
            raise HTTPException(status_code=422, detail="That program does not belong to this organization")
    message = charity.clean_text(body.message)
    if len(message) < 10:
        raise HTTPException(status_code=422, detail="Write at least 10 characters")
    db.add(ListingReport(organization_id=org.organization_id, program_id=body.program_id,
                         report_type=body.report_type, message=message))
    db.commit()
    return ReportReceived()
