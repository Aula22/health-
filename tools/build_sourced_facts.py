"""Writes frontend/data/sourced-facts.json: statements and figures that publishers state on their own pages.

These fill the profile topics for which no country statistics are loaded (neglected tropical diseases, rare diseases,
humanitarian figures). Every entry is written here in our own words (never copied), links to the page it comes from, says
what period it covers and the day it was read. A figure goes in only when it appears in the wording of the page itself
(or document); a figure known only from a tool's summary of a page is left out. See docs/DATA_SOURCES.md, section 4.1.

Run from the repository root:  python tools/build_sourced_facts.py   (add --check to compare with the committed file).
"""
import json
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "frontend" / "data" / "sourced-facts.json"
READ = "2026-12-19"

SRC = {
    # --- World Health Organization -------------------------------------------------------------------------------
    "who_ntd_day": dict(title="World Neglected Tropical Diseases Day 2026", publisher="World Health Organization", url="https://www.who.int/campaigns/world-ntd-day/2026", kind="official_page", year=2026),
    "who_gho_ntd": dict(title="The Global Health Observatory: neglected tropical diseases", publisher="World Health Organization", url="https://www.who.int/data/gho/data/themes/neglected-tropical-diseases", kind="official_page", year=2026),
    "who_ntd_qa": dict(title="Neglected tropical diseases: questions and answers", publisher="World Health Organization", url="https://www.who.int/news-room/q-a-detail/neglected-tropical-diseases", kind="official_page", year=2025),
    "who_ntd_2025_list": dict(title="NTD road map 2021-2030: brief progress update, 10 December 2025", publisher="World Health Organization", url="https://apps.who.int/gb/MSPI/pdf_files/2025/12/Item1_10-12.pdf", kind="official_report", year=2025),
    "who_kenya_hat": dict(title="Kenya achieves elimination of human African trypanosomiasis or sleeping sickness as a public health problem", publisher="World Health Organization", url="https://www.who.int/News/Item/08-08-2025-Kenya-Achieves-Elimination-of-Human-African-Trypanosomiasis-or-Sleeping-Sickness", kind="official_page", year=2025),
    "who_afro_ntd_day": dict(title="World Neglected Tropical Diseases Day 2026: message from the WHO Regional Director for Africa", publisher="World Health Organization Regional Office for Africa", url="https://afro.who.int/regional-director/speeches-messages/world-neglected-tropical-diseases-day-2026", kind="official_page", year=2026),
    "who_lf_2025": dict(title="Global programme to eliminate lymphatic filariasis: progress report, 2025", publisher="World Health Organization (Weekly Epidemiological Record)", url="https://www.who.int/publications/i/item/who-wer10139-261-268", kind="official_report", year=2025),
    "who_wha78_rare": dict(title="First-ever rare diseases resolution underscores equity and inclusion (Seventy-eighth World Health Assembly, daily update, 24 May 2025)", publisher="World Health Organization", url="https://www.who.int/news/item/24-05-2025-seventy-eighth-world-health-assembly---daily-update--24-may-2025", kind="official_page", year=2025),
    "paho_rare": dict(title="Rare diseases: a global health priority for equity and inclusion", publisher="Pan American Health Organization (WHO Regional Office for the Americas)", url="https://www.paho.org/en/documents/rare-diseases-global-health-priority-equity-and-inclusion", kind="official_page", year=2025),
    # --- peer-reviewed article -----------------------------------------------------------------------------------
    "ejhg_rare": dict(title="Estimating cumulative point prevalence of rare diseases: analysis of the Orphanet database", publisher="Nguengang Wakap and others, European Journal of Human Genetics 28:165-173 (peer-reviewed, open access)", url="https://doi.org/10.1038/s41431-019-0508-0", kind="peer_reviewed", year=2020),
    # --- UNHCR and IDMC ------------------------------------------------------------------------------------------
    "unhcr_gt": dict(title="Global Trends: forced displacement in 2025", publisher="UNHCR, the UN Refugee Agency", url="https://www.unhcr.org/sites/default/files/2026-06/global-trends-report-2025.pdf", kind="official_report", year=2026),
    "unhcr_gt_en": dict(title="Global Trends 2025 (web page, 11 June 2026)", publisher="UNHCR, the UN Refugee Agency", url="https://www.unhcr.org/hk/en/global-trends-2025", kind="official_page", year=2026),
    "unhcr_gt_page": dict(title="Global Trends 2025 (web summary of the report)", publisher="UNHCR, the UN Refugee Agency", url="https://unhcr.org/globaltrends", kind="official_page", year=2026),
    "unhcr_pr": dict(title="With 7 in 10 refugees living in long-term displacement, UNHCR chief calls for renewed push for solutions (11 June 2026)", publisher="UNHCR, the UN Refugee Agency", url="https://www.unhcr.org/sites/default/files/2026-06/gt-pr-2026-embargoed.pdf", kind="official_page", year=2026),
    "unhcr_stats": dict(title="Refugee statistics", publisher="UNHCR, the UN Refugee Agency", url="https://unhcr.org/refugee-statistics", kind="official_page", year=2026),
    "idmc_summary": dict(title="Global Report on Internal Displacement 2026: summary", publisher="Internal Displacement Monitoring Centre (IDMC)", url="https://api.internal-displacement.org/sites/default/files/publications/documents/2026-idmc-global-report-on-internal-displacement-2026-summary-en.pdf", kind="official_report", year=2026),
    "nrc_pr": dict(title="Conflict and violence become the leading driver of internal displacements (press release on IDMC's Global Report on Internal Displacement 2026, 12 May 2026)", publisher="Norwegian Refugee Council, with the Internal Displacement Monitoring Centre (IDMC)", url="https://www.nrc.no/news/2026/conflict-and-violence-become-the-leading-driver-of-internal-displacements", kind="official_page", year=2026),
}

NTD, RARE, HUM = "neglected_tropical_disease", "rare_disease", "humanitarian"
HOSTS_NOTE = "UNHCR's press summary of the report (Danish edition) lists the same host countries with the same figures."

# (id, topic, scope ("global" or an ISO 3 country code), statement, period, source key, optional note)
FACTS = [
    # ---------------- neglected tropical diseases: worldwide ----------------
    ("ntd-people-requiring-2024", NTD, "global", "WHO reports that about 1.4 billion people needed interventions against neglected tropical diseases in 2024, 36% fewer than in 2010.", "2024", "who_ntd_day", None),
    ("ntd-people-affected", NTD, "global", "WHO describes neglected tropical diseases as still affecting about one billion people worldwide, mainly in vulnerable and underserved communities.", "2026 (WHO page)", "who_ntd_day", "WHO gives no single year for the one-billion figure."),
    ("ntd-asia-africa", NTD, "global", "WHO says the largest number of people who need NTD interventions live in Asia, while the largest share of the burden in illness and deaths is in Africa.", "2025 (WHO page)", "who_ntd_qa", None),
    ("ntd-countries-eliminated", NTD, "global", "WHO's Global Health Observatory counts 67 countries that have eliminated at least one neglected tropical disease as of 1 December 2026.", "as of 1 December 2026", "who_gho_ntd", "WHO updates this count on its page as countries are acknowledged, so it changes."),
    ("ntd-target-2030", NTD, "global", "WHO's global target is for 100 countries to have eliminated at least one neglected tropical disease by 2030.", "target for 2030", "who_ntd_day", None),
    ("ntd-guinea-worm", NTD, "global", "Worldwide, 10 human cases of Guinea-worm disease (dracunculiasis) were reported in 2025.", "2025", "who_gho_ntd", None),
    ("ntd-sleeping-sickness", NTD, "global", "Reported cases of human African trypanosomiasis (sleeping sickness) fell by 98% between 1999 and 2025.", "1999 to 2025", "who_gho_ntd", None),
    ("ntd-funding-decline", NTD, "global", "WHO reports a 41% decline in aid for neglected tropical diseases between 2018 and 2023.", "2018 to 2023", "who_ntd_day", None),
    # ---------------- neglected tropical diseases: countries ----------------
    ("ntd-ken-hat", NTD, "KEN", "In 2025 WHO validated Kenya as having eliminated human African trypanosomiasis (sleeping sickness) as a public health problem, the tenth country to do so.", "2025", "who_kenya_hat", None),
    ("ntd-ken-guinea-worm", NTD, "KEN", "WHO certified Kenya free of Guinea-worm disease in 2018.", "2018", "who_kenya_hat", None),
    ("ntd-ner-oncho", NTD, "NER", "In January 2025 WHO acknowledged Niger as having eliminated transmission of onchocerciasis (river blindness), the first country in the WHO African Region to do so.", "2025", "who_afro_ntd_day", "The January 2025 date is from WHO's December 2025 progress update (13 January)."),
    ("ntd-gin-hat", NTD, "GIN", "In January 2025 WHO acknowledged Guinea as having eliminated gambiense human African trypanosomiasis (sleeping sickness) as a public health problem.", "2025", "who_ntd_2025_list", None),
    ("ntd-mrt-trachoma", NTD, "MRT", "In May 2025 WHO acknowledged Mauritania as having eliminated trachoma as a public health problem.", "2025", "who_ntd_2025_list", None),
    ("ntd-png-trachoma", NTD, "PNG", "In May 2025 WHO acknowledged Papua New Guinea as having eliminated trachoma as a public health problem.", "2025", "who_ntd_2025_list", None),
    ("ntd-bdi-trachoma", NTD, "BDI", "In June 2025 WHO acknowledged Burundi as having eliminated trachoma as a public health problem.", "2025", "who_ntd_2025_list", None),
    ("ntd-sen-trachoma", NTD, "SEN", "In 2025 WHO acknowledged Senegal as having eliminated trachoma as a public health problem.", "2025", "who_ntd_2025_list", None),
    ("ntd-fji-trachoma", NTD, "FJI", "In 2025 WHO acknowledged Fiji as having eliminated trachoma as a public health problem.", "2025", "who_ntd_2025_list", None),
    ("ntd-egy-trachoma", NTD, "EGY", "In 2025 WHO acknowledged Egypt as having eliminated trachoma as a public health problem; it was the last acknowledgement WHO listed for 2025 (24 October).", "2025", "who_ntd_2025_list", None),
    ("ntd-bra-lf", NTD, "BRA", "WHO's 2025 progress report names Brazil, with Timor-Leste, as the two most recent countries validated for eliminating lymphatic filariasis as a public health problem.", "as reported in 2025", "who_lf_2025", None),
    ("ntd-tls-lf", NTD, "TLS", "WHO's 2025 progress report names Timor-Leste, with Brazil, as the two most recent countries validated for eliminating lymphatic filariasis as a public health problem.", "as reported in 2025", "who_lf_2025", None),
    # ---------------- rare diseases: worldwide ----------------
    ("rare-prevalence", RARE, "global", "A peer-reviewed analysis of the Orphanet database estimated that between 3.5% and 5.9% of the world's people, roughly 263 to 446 million (using the 2017 population), live with a rare disease at any one time.", "estimate using the 2017 population", "ejhg_rare", "The authors say the estimate rests on partial, non-standardized data, covers only the 67.6% of diseases with usable prevalence figures, and leaves out rare cancers, infectious diseases and poisonings."),
    ("rare-number", RARE, "global", "Orphanet's catalogue held 6,172 unique rare diseases at the time of the study: 71.9% are genetic and 69.9% begin only in childhood.", "Orphanet catalogue analysed in 2019", "ejhg_rare", None),
    ("rare-most-are-very-rare", RARE, "global", "Most rare diseases are extremely rare: 84.5% of the 5,304 diseases with a published prevalence affect fewer than 1 in 1,000,000 people, yet most people with a rare disease have one of the 149 (4.2%) most common ones.", "Orphanet catalogue analysed in 2019", "ejhg_rare", None),
    ("rare-definitions-differ", RARE, "global", "There is no single definition of a rare disease: national definitions range from 5 to 80 cases per 100,000 people, so the number of people counted as having one differs from country to country.", "2020 (article)", "ejhg_rare", None),
    ("rare-wha78", RARE, "global", "On 24 May 2025 the World Health Assembly adopted its first resolution on rare diseases, declaring them a global health priority.", "24 May 2025", "who_wha78_rare", None),
    ("rare-action-plan", RARE, "global", "The 2025 resolution asks WHO to develop a 10-year global action plan on rare diseases.", "2025", "paho_rare", None),
    # ---------------- humanitarian: worldwide ----------------
    ("hum-forcibly-displaced", HUM, "global", "UNHCR estimates that 117.8 million people worldwide were forcibly displaced at the end of 2025.", "end of 2025", "unhcr_gt", None),
    ("hum-one-in-70", HUM, "global", "That is about 1 in every 70 people, or 1.4% of the world's population, according to UNHCR.", "end of 2025", "unhcr_gt_page", None),
    ("hum-first-fall", HUM, "global", "UNHCR says the 2025 data show global forced displacement falling for the first time in a decade, while remaining unacceptably high.", "2025", "unhcr_pr", None),
    ("hum-refugees", HUM, "global", "At the end of 2025 there were 41.6 million refugees worldwide (a total that includes Palestine refugees under UNRWA's mandate), 3% fewer than a year earlier.", "end of 2025", "unhcr_gt_en", None),
    ("hum-asylum-seekers", HUM, "global", "Another 9 million people were asylum-seekers waiting for a decision on their claims at the end of 2025.", "end of 2025", "unhcr_gt", None),
    ("hum-idps", HUM, "global", "IDMC counted more than 82.2 million people living in internal displacement across 104 countries and territories at the end of 2025: more than 68.6 million because of conflict and violence and almost 13.6 million because of disasters.", "end of 2025", "idmc_summary", "IDMC counts people who are still displaced inside their own country. UNHCR's report repeats IDMC's conflict figure as 68.7 million."),
    ("hum-data-gaps", HUM, "global", "IDMC cautions that the fall in the 2025 total may partly reflect less data: nearly three-quarters of the countries hosting people displaced by conflict had no up-to-date figures at the end of the year.", "end of 2025", "idmc_summary", None),
    ("hum-returns", HUM, "global", "In 2025, 14.7 million displaced people returned to their home areas or countries (4.4 million refugees and 10.3 million internally displaced people). UNHCR says many returns happened under pressure or to precarious conditions.", "2025", "unhcr_pr", None),
    ("hum-return-destinations", HUM, "global", "Over 90% of the nearly 4.4 million refugees who returned home in 2025 went back to just three countries: Afghanistan (1.9 million), Syria (1.3 million) and Sudan (651,500), according to UNHCR.", "2025", "unhcr_gt", None),
    ("hum-crossed-borders", HUM, "global", "About 5.4 million people fled to other countries in 2025.", "2025", "unhcr_gt", None),
    ("hum-children", HUM, "global", "UNHCR reports that 39% of refugees are children.", "end of 2025", "unhcr_gt_page", None),
    ("hum-neighbours", HUM, "global", "At the end of 2025, 65% of refugees were hosted in countries neighbouring their own.", "end of 2025", "unhcr_gt_page", None),
    ("hum-protracted", HUM, "global", "UNHCR reports that 70% of refugees were in protracted situations at the end of 2025, meaning long exile.", "end of 2025", "unhcr_gt", None),
    ("hum-origin-countries", HUM, "global", "More than 70% of refugees and other people in need of international protection come from just six countries: Afghanistan, South Sudan, Sudan, Syria, Ukraine and Venezuela.", "end of 2025", "unhcr_pr", None),
    ("hum-five-countries", HUM, "global", "Nearly half of everyone displaced inside their own country by conflict (31.4 million) lived in five countries: Sudan, Colombia, Syria, Yemen and Afghanistan.", "end of 2025", "nrc_pr", None),
    # ---------------- humanitarian: countries ----------------
    ("hum-col-hosts", HUM, "COL", "Colombia hosted 2.8 million refugees and other people in need of international protection at the end of 2025, according to UNHCR.", "end of 2025", "unhcr_gt", HOSTS_NOTE),
    ("hum-col-idps", HUM, "COL", "IDMC counted 7.2 million people living in internal displacement because of conflict and violence in Colombia at the end of 2025.", "end of 2025", "nrc_pr", None),
    ("hum-deu-hosts", HUM, "DEU", "Germany hosted 2.7 million refugees and other people in need of international protection at the end of 2025, according to UNHCR.", "end of 2025", "unhcr_gt", HOSTS_NOTE),
    ("hum-tur-hosts", HUM, "TUR", "Türkiye hosted 2.4 million refugees and other people in need of international protection at the end of 2025, according to UNHCR.", "end of 2025", "unhcr_gt", HOSTS_NOTE),
    ("hum-uga-hosts", HUM, "UGA", "Uganda hosted 1.9 million refugees and other people in need of international protection at the end of 2025, according to UNHCR.", "end of 2025", "unhcr_gt", HOSTS_NOTE),
    ("hum-irn-hosts", HUM, "IRN", "The Islamic Republic of Iran hosted 1.7 million refugees and other people in need of international protection at the end of 2025, according to UNHCR.", "end of 2025", "unhcr_gt", HOSTS_NOTE),
    ("hum-tcd-hosts", HUM, "TCD", "Chad hosted 1.5 million refugees and other people in need of international protection at the end of 2025, according to UNHCR.", "end of 2025", "unhcr_gt", HOSTS_NOTE),
    ("hum-pak-hosts", HUM, "PAK", "UNHCR reports that Pakistan hosts 1.3 million Afghan refugees and other people in need of international protection; with Iran it hosts four in five of the 3.7 million people in that group.", "end of 2025", "unhcr_gt_en", None),
    ("hum-sdn-idps", HUM, "SDN", "Sudan had the largest number of people living in internal displacement of any country at the end of 2025: 9.1 million, the largest internal displacement crisis in the world, according to UNHCR.", "end of 2025", "unhcr_gt_en", None),
    ("hum-sdn-refugees", HUM, "SDN", "The number of refugees from Sudan grew to 2.8 million by the end of 2025, 35% more than a year earlier, according to UNHCR.", "end of 2025", "unhcr_gt_en", None),
    ("hum-syr-refugees", HUM, "SYR", "At the end of 2025 there were 4.9 million refugees from Syria, according to UNHCR; around 1.3 million Syrians returned from abroad during 2025.", "end of 2025", "unhcr_gt_page", None),
    ("hum-syr-idps", HUM, "SYR", "IDMC counted 6 million people living in internal displacement because of conflict and violence in Syria at the end of 2025.", "end of 2025", "nrc_pr", None),
    ("hum-ukr-refugees", HUM, "UKR", "At the end of 2025 there were 5.2 million refugees and other people in need of international protection from Ukraine, according to UNHCR.", "end of 2025", "unhcr_stats", None),
    ("hum-yem-idps", HUM, "YEM", "IDMC counted 4.8 million people living in internal displacement because of conflict and violence in Yemen at the end of 2025.", "end of 2025", "nrc_pr", None),
    ("hum-afg-refugees", HUM, "AFG", "At the end of 2025 there were some 3.7 million refugees and other people in need of international protection from Afghanistan, 36% fewer than a year earlier, according to UNHCR.", "end of 2025", "unhcr_gt_en", None),
    ("hum-afg-returns", HUM, "AFG", "About 1.9 million refugees returned to Afghanistan in 2025, UNHCR reports, many under adverse circumstances and to areas where insecurity persists.", "2025", "unhcr_gt", None),
    ("hum-afg-idps", HUM, "AFG", "IDMC counted 4.4 million people living in internal displacement because of conflict and violence in Afghanistan at the end of 2025.", "end of 2025", "nrc_pr", None),
    ("hum-bgd-rohingya", HUM, "BGD", "About 1.2 million Rohingya who fled persecution in Myanmar are hosted as refugees in Bangladesh, according to UNHCR.", "end of 2025", "unhcr_gt", None),
]


def build() -> dict:
    facts = []
    for fid, topic, scope, statement, period, key, note in FACTS:
        src = SRC[key]
        entry = {"id": fid, "topic": topic, "scope": scope, "statement": statement, "period": period,
                 "source": {"title": src["title"], "publisher": src["publisher"], "url": src["url"], "kind": src["kind"], "year": src["year"]},
                 "read_on": READ}
        if note:
            entry["note"] = note
        facts.append(entry)
    return {
        "about": "Statements and figures published by the organizations named, in our own words. Each one links to its source and says the period it covers and the day it was read. They are not loaded statistics, and no person at this project has reviewed them yet.",
        "read_on": READ,
        "facts": facts,
    }


def render() -> str:
    return json.dumps(build(), ensure_ascii=False, indent=1) + "\n"


if __name__ == "__main__":
    if "--check" in sys.argv:
        same = OUT.exists() and OUT.read_text(encoding="utf-8") == render()
        print("sourced-facts.json is up to date" if same else "sourced-facts.json differs from tools/build_sourced_facts.py")
        sys.exit(0 if same else 1)
    OUT.write_text(render(), encoding="utf-8")
    print(f"Wrote {OUT.relative_to(OUT.parent.parent.parent)}: {len(FACTS)} statements.")
