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

## Not checked
No government register, charity regulator, audit report or financial statement was consulted. No claim about effectiveness, spending or how a gift is used is made or repeated.
