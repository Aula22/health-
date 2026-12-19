# Real organization listings

`listings.json` holds organizations that are shown in the Ways to Help directory. They are **real organizations**, researched from their own official web pages, and **none is verified**: each has the status "Official website identified". How to import them and what the labels mean is in `docs/CHARITY_DIRECTORY.md`.

```bash
cd backend
python -m app.cli org-import ../data/organizations/listings.json --reviewer "Claude (AI-assisted research, not a human review)"
```

## What was read, and when
Pages were opened with the research tool in December 2026. The tool sometimes returns a stored copy of a page; the dates below are the retrieval times it reported. Text in the file is paraphrased, not copied. A person should re-read each page before changing a status.

### Partners In Health (`partners-in-health`)
| Page | Used for |
|---|---|
| https://www.pih.org/our-mission | Mission (paraphrased), statement of 501(c)(3) status |
| https://www.pih.org/countries | Countries named: Haiti, Kazakhstan, Lesotho, Liberia, Malawi, Mexico, Peru, Rwanda, Sierra Leone. The page also lists Navajo Nation, which is not a country and is not shown. |
| https://www.pih.org/donate | Donation page (same domain). It does not say whether gifts are general or restricted, so the listing says "not disclosed". An "86% of every gift" claim on the page is deliberately not repeated. |
| https://www.pih.org/annual-report | Annual reports and financial documents page (not reviewed) |

### Médecins Sans Frontières, MSF International (`medecins-sans-frontieres`)
| Page | Used for |
|---|---|
| https://www.msf.org/who-we-are | Mission (paraphrased), description as a private, international, non-profit, member-based association founded in Paris in 1971 |
| https://www.msf.org/where-we-work | Countries named: Afghanistan, Bangladesh, DR Congo, Ecuador, Haiti, Mexico, Palestine, Syria, Tajikistan, Tanzania, Uganda, Yemen, Zimbabwe. The page shows only some countries by name, so this is not a full list. Countries mentioned only in a photo caption (Brazil) are left out. |
| https://www.msf.org/donate | Donation page (same domain): asks for unrestricted funding and says gifts can sometimes be directed to a program or country |
| https://www.msf.org/reports-and-finances | Reports and finances page (not reviewed) |

### Added on 18 December 2026
The same method was used: pages opened with the research tool, text paraphrased, each listing labelled "Official website identified". Several pages could not be opened by the tool (noted per organization); where only the search tool's copy of a page was available, the listing says so. A person should re-read each page before changing a status.

| Organization (`slug`) | Pages used | Notes |
|---|---|---|
| Direct Relief (`direct-relief`) | https://www.directrelief.org/about/ (mission, 501(c)(3) statement), https://www.directrelief.org/place/ (countries) | The Places page names about 120 countries that are not marked as territories (the United States is left out), while the page text says "more than 80" and "more than 90" countries; the listing says so. The donate address redirects to a payment page that was not opened. The financial documents page could not be opened. |
| Malaria Consortium (`malaria-consortium`) | https://www.malariaconsortium.org/about-us, https://www.malariaconsortium.org/where-we-work, https://www.malariaconsortium.org/mc-us/how-to-donate-to-mc-us | The page names 11 countries and says 12. The US donation page is for a separate US charity. A fundraising report page (search copy) says some gifts are restricted to named programs. |
| Last Mile Health (`last-mile-health`) | https://lastmilehealth.org/about-us/, /where-we-work/, /donate/, /about-us/reports-financials/ | Uganda is shown on the page as 2020 to 2022 only, so it is not listed. |
| WaterAid America (`wateraid-america`) | https://www.wateraid.org/us/frequently-asked-questions, https://www.wateraid.org/us/donate/its-a-human-right-donate-now; the mission wording is from the search tool's copy of https://www.wateraid.org/us/how-were-run | Our requests for the How we're run page and the Where we work pages failed. WaterAid pages disagree on the number of countries (22 to 30), so only the five countries named on the donation page are listed. |
| Action Against Hunger USA (`action-against-hunger-usa`) | https://www.actionagainsthunger.org/ (country list, 501(c)(3) statement, financials link) | Canada, France, Italy, Spain and the United Kingdom appear in the country list without any stated work, so they are left out. The page's "90 cents of every dollar" claim is not repeated as fact. |
| UNICEF USA (`unicef-usa`) | https://www.unicefusa.org/what-unicef-does/where-unicef-works, https://www.unicefusa.org/faq, https://www.unicefusa.org/about-unicef-usa | Territories, disputed places and the United States are left out. The UNICEF headquarters list (unicef.org) was also read and differs slightly; the listing follows the UNICEF USA page, which is on the donation site. |
| St. Jude Children's Research Hospital (`st-jude-childrens-research-hospital`) | https://www.stjude.org/ (footer, mission, donate link), https://www.stjude.org/global/about.html | The page describes the partner program in the past tense, so the listing says it is not known which sites are active. The donate page itself was not opened. |
| Human Concern International (`human-concern-international`) | https://humanconcern.org/, /campaign/orphan-care-csp/, /water-wells-sadaqah-jariyah/, /campaign/education/ (search copy only) | Describes itself as Canada's oldest Muslim relief charity; registered in Canada (number as printed on its pages). It states 16 countries, other pages say more; only countries named on a program page are listed. Kashmir and Rohingya are named on the sponsorship page but are not mapped to a country. |
| Human Appeal USA (`human-appeal-usa`) | https://humanappealusa.org/, https://humanappealusa.org/donate/locations | Its UK site gives different country totals (16 and 31). Only the US donation page's list is used. No tax number was found in the body text. |
| MATW Project (`matw-project`) | https://matwproject.org/orphans/support-an-orphan and https://donate.matwproject.org/zakat-al-mal-donate-now63006763 (search tool's copy only), https://www.acnc.gov.au/charity/charities/30ead675-3aaf-e811-a963-000d3ad24077/profile (Australian register entry), https://matwproject.org/faq | Our page reader returned blank pages (status 503 placeholders) for most of matwproject.org, so this entry is the thinnest. Its pages give different country totals (24, more than 30, more than 50). No US registration statement was found. |

## Not checked
No government register, charity regulator, audit report or financial statement was consulted. No claim about effectiveness, spending or how a gift is used is made or repeated.
