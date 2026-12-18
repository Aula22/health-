import datetime as dt
from typing import Literal

from pydantic import BaseModel, ConfigDict


class CountryListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    iso2: str
    iso3: str
    name: str


class CountryList(BaseModel):
    total: int
    items: list[CountryListItem]


class CountryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    iso2: str
    iso3: str
    iso_numeric: str | None
    name: str
    official_name: str | None
    region: str | None
    profile_status: Literal["not_started", "in_review", "published"]
    updated_at: dt.datetime


class SourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    name: str
    publisher: str
    homepage_url: str
    source_type: str


class IntroPhoto(BaseModel):
    slug: str
    url: str
    caption: str
    alt_text: str
    credit: str
    license_name: str
    license_url: str | None
    source_url: str | None
    taken_year: int | None
    theme: str | None
    country_iso2: str | None
    country_name: str | None
