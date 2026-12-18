"""Which World Bank series appear on country profiles, and where.

This file holds NO statistics and NO definitions. A statistic's name, definition and numbers come
from the World Bank API when `python -m app.cli load-worldbank` runs, and the loader refuses any
series for which the World Bank publishes no definition. What lives here is editorial structure only:
the profile section a series belongs to, whether a rising value is generally good news, how many
decimals to display, and a unit label to fall back on when the API's name has no unit in brackets.

The codes were chosen from the World Development Indicators. If the World Bank retires or renames
one, the loader reports it as skipped; nothing breaks and nothing is made up in its place.
"""
from __future__ import annotations

from dataclasses import dataclass

# Profile sections, as in the project manual (Part VI). A is the overview card and is built from
# country identity plus the demographic indicators; H ("progress") is built from trends.
SECTIONS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("overview", "A", ("demographics",)),
    ("healthcare", "B", ("healthcare_access",)),
    ("diseases", "C", ("disease_burden", "neglected_tropical_disease", "rare_disease")),
    ("living", "D", ("living_conditions",)),
    ("education", "E", ("education",)),
    ("child_labor", "F", ("child_labor",)),
    ("humanitarian", "G", ("humanitarian",)),
    ("progress", "H", ("development",)),
)

UP, DOWN, NEUTRAL = "up_is_better", "down_is_better", "neutral"


@dataclass(frozen=True)
class CatalogEntry:
    code: str  # World Bank series code, e.g. SH.DYN.MORT
    category: str  # one of models.INDICATOR_CATEGORIES
    direction: str  # UP / DOWN / NEUTRAL: only used to word trends; NEUTRAL means no judgement
    decimals: int  # how many decimals to display
    fallback_unit: str | None = None  # used only when the API name has no "(unit)" part
    trend: bool = False  # also listed under "Progress over time" when it has a long enough history
    comparability_note: str | None = None  # a plain caution that follows from how the series is built


def _e(code, category, direction, decimals, fallback_unit=None, trend=False, note=None) -> CatalogEntry:
    return CatalogEntry(code, category, direction, decimals, fallback_unit, trend, note)


CATALOG: tuple[CatalogEntry, ...] = (
    # A. Overview
    _e("SP.POP.TOTL", "demographics", NEUTRAL, 0, "people"),
    _e("EN.POP.DNST", "demographics", NEUTRAL, 1, "people per sq. km of land area"),
    # B. Healthcare access, capacity and outcomes
    _e("SH.XPD.CHEX.GD.ZS", "healthcare_access", NEUTRAL, 1, "% of GDP"),
    _e("SH.XPD.CHEX.PC.CD", "healthcare_access", NEUTRAL, 0, "current US$"),
    _e("SH.MED.PHYS.ZS", "healthcare_access", UP, 2, "per 1,000 people"),
    _e("SH.MED.NUMW.P3", "healthcare_access", UP, 2, "per 1,000 people"),
    _e("SH.MED.BEDS.ZS", "healthcare_access", UP, 2, "per 1,000 people"),
    _e("SH.IMM.MEAS", "healthcare_access", UP, 0, "% of children ages 12-23 months", trend=True),
    _e("SH.DYN.MORT", "healthcare_access", DOWN, 1, "per 1,000 live births", trend=True),
    _e("SH.STA.MMRT", "healthcare_access", DOWN, 0, "per 100,000 live births", trend=True),
    # C. Diseases with a large burden (neglected and rare diseases need sources that are still in review)
    _e("SH.TBS.INCD", "disease_burden", DOWN, 0, "per 100,000 people", trend=True),
    _e("SH.HIV.INCD.TL.P3", "disease_burden", DOWN, 2, "per 1,000 uninfected population", trend=True),
    _e("SH.MLR.INCD.P3", "disease_burden", DOWN, 1, "per 1,000 population at risk", trend=True),
    # D. Living conditions
    _e("SH.H2O.BASW.ZS", "living_conditions", UP, 1, "% of population", trend=True),
    _e("SH.STA.BASS.ZS", "living_conditions", UP, 1, "% of population", trend=True),
    _e("EG.ELC.ACCS.ZS", "living_conditions", UP, 1, "% of population", trend=True),
    _e("SN.ITK.DEFC.ZS", "living_conditions", DOWN, 1, "% of population", trend=True),
    _e("SH.STA.STNT.ZS", "living_conditions", DOWN, 1, "% of children under 5", trend=True),
    _e("SI.POV.DDAY", "living_conditions", DOWN, 1, "% of population", trend=True,
       note="Poverty figures come from household surveys carried out in different years in different "
            "countries. Compare two countries only when their reporting years are the same or very close."),
    # E. Education
    _e("SE.ADT.LITR.ZS", "education", UP, 1, "% of people ages 15 and above", trend=True),
    _e("SE.PRM.NENR", "education", UP, 1, "% of primary-school-age children", trend=True),
    _e("SE.PRM.UNER", "education", DOWN, 0, "children", trend=True),
    _e("SE.PRM.CMPT.ZS", "education", UP, 1, "% of relevant age group", trend=True),
    # F. Child labour
    _e("SL.TLF.0714.ZS", "child_labor", DOWN, 1, "% of children ages 7-14",
       note="This series rests on household surveys that are repeated only every few years, so many "
            "countries have few values and the latest may be old."),
    # G. Humanitarian: counts of people, not rates
    _e("SM.POP.REFG", "humanitarian", NEUTRAL, 0, "people"),
    _e("SM.POP.REFG.OR", "humanitarian", NEUTRAL, 0, "people"),
    _e("VC.IDP.TOCV", "humanitarian", NEUTRAL, 0, "people"),
    # H. Progress and development
    _e("SP.DYN.LE00.IN", "development", UP, 1, "years", trend=True),
    _e("NY.GNP.PCAP.CD", "development", NEUTRAL, 0, "current US$"),
)

BY_CODE = {entry.code: entry for entry in CATALOG}
assert len(BY_CODE) == len(CATALOG), "duplicate code in CATALOG"

# Text-valued facts the loader stores for the overview card (not numeric indicators).
INCOME_CODE = "wb.income_group"
REGION_CODE = "wb.region"
FACT_CODES = (INCOME_CODE, REGION_CODE)

# Indicator.code stored in the database is namespaced by publisher so a second source can never collide.
WDI_PREFIX = "wdi."


def db_code(world_bank_code: str) -> str:
    return WDI_PREFIX + world_bank_code


def entry_for_db_code(code: str) -> CatalogEntry | None:
    return BY_CODE.get(code[len(WDI_PREFIX):]) if code.startswith(WDI_PREFIX) else None


def section_key_for_category(category: str) -> str:
    for key, _letter, categories in SECTIONS:
        if category in categories:
            return key
    raise KeyError(category)
