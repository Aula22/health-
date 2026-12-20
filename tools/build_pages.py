import html, json, re
from pathlib import Path

FRONT = Path(__file__).resolve().parent.parent / "frontend"
EN = json.loads((FRONT / "locales/en.json").read_text(encoding="utf-8"))

def sub(template: str) -> str:
    def repl(m):
        key = m.group(2)
        return html.escape(EN[key], quote=bool(m.group(1)))
    return re.sub(r"\{\{(a:)?([a-z0-9_.]+)\}\}", repl, template)

NAV = [("index.html", "nav.home"), ("explore.html", "nav.explore"), ("issues.html", "nav.issues"),
       ("help.html", "nav.help"), ("community.html", "nav.community"), ("about.html", "nav.about")]

ACCOUNT_PAGES = ("login.html", "register.html", "account.html", "forgot.html", "reset.html", "verify.html")

def header(current):
    items = []
    for href, key in NAV:
        cur = ' aria-current="page"' if href == current else ""
        items.append(f'        <li><a href="{href}"{cur} data-i18n="{key}">{{{{{key}}}}}</a></li>')
    cur = ' aria-current="page"' if current in ACCOUNT_PAGES else ""
    items.append(f'        <li class="nav-account"><a id="account-link" href="login.html"{cur} data-i18n="nav.signin">{{{{nav.signin}}}}</a></li>')
    return f'''<a class="skip-link" href="#main" data-i18n="a11y.skip">{{{{a11y.skip}}}}</a>
<header class="site-header">
  <div class="wrap header-inner">
    <a class="brand" href="index.html">
      <svg viewBox="0 0 32 32" aria-hidden="true" focusable="false" fill="none" stroke="currentColor" stroke-width="2"><circle cx="16" cy="16" r="14"/><ellipse cx="16" cy="16" rx="6" ry="14"/><path d="M2 16h28"/></svg>
      <span data-i18n="site.name">{{{{site.name}}}}</span>
    </a>
    <button class="nav-toggle" type="button" aria-expanded="false" aria-controls="primary-nav" data-i18n="nav.menu">{{{{nav.menu}}}}</button>
    <nav id="primary-nav" class="primary-nav" aria-label="{{{{a:nav.label}}}}" data-i18n-aria-label="nav.label">
      <ul>
''' + "\n".join(items) + '''
      </ul>
    </nav>
  </div>
</header>'''

FOOTER = '''<footer class="site-footer">
  <div class="wrap">
    <p class="footer-tagline" data-i18n="site.tagline">{{site.tagline}}</p>
    <p data-i18n="footer.disclaimer">{{footer.disclaimer}}</p>
    <p><a href="search.html" data-i18n="footer.search">{{footer.search}}</a></p>
    <p><a href="about.html#sources" data-i18n="footer.sources">{{footer.sources}}</a></p>
    <p><a href="about.html#credit" data-i18n="footer.credit">{{footer.credit}}</a></p>
    <p class="footer-legal"><a href="privacy.html" data-i18n="footer.privacy">{{footer.privacy}}</a> · <a href="terms.html" data-i18n="footer.terms">{{footer.terms}}</a> · <a href="guidelines.html" data-i18n="footer.guidelines">{{footer.guidelines}}</a></p>
  </div>
</footer>'''

def li(prefix, n):
    return "\n".join(f'      <li data-i18n="{prefix}.{i}">{{{{{prefix}.{i}}}}}</li>' for i in range(1, n + 1))

FORM_SCRIPTS = {"auth.js", "account.js", "community.js", "post-new.js", "discussion.js", "moderation.js", "admin.js", "privacy.js"}


def page(filename, title, description, current, body, scripts, extra=''):
    shared = ["js/ga.js"] + (["js/forms.js"] if any(s.rsplit("/", 1)[-1] in FORM_SCRIPTS for s in scripts) else [])
    script_tags = "\n".join(f'<script src="{s}" defer></script>' for s in shared + scripts)
    doc = f'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<meta name="description" content="{html.escape(description, quote=True)}">
<link rel="icon" href="favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="css/tokens.css">
<link rel="stylesheet" href="css/app.css">
<script src="js/boot.js"></script>
</head>
<body>
{header(current)}
<main id="main">
{body}
</main>
{FOOTER}
{extra}
{script_tags}
</body>
</html>
'''
    (FRONT / filename).write_text(sub(doc), encoding="utf-8")


intro = '''<div id="intro" class="intro" role="dialog" aria-modal="true" aria-labelledby="intro-title" aria-describedby="intro-desc">
  <div class="intro-top">
    <div class="intro-head">
      <p class="intro-brand" data-i18n="site.name">{{site.name}}</p>
      <h2 id="intro-title" data-i18n="site.tagline">{{site.tagline}}</h2>
      <p id="intro-desc" class="intro-desc" data-i18n="intro.desc">{{intro.desc}}</p>
    </div>
    <div class="intro-tools">
      <button type="button" class="btn btn-small" id="intro-toggle" data-i18n="intro.pause" hidden>{{intro.pause}}</button>
      <button type="button" class="btn btn-small" id="intro-skip" data-i18n="intro.skip">{{intro.skip}}</button>
    </div>
  </div>
  <div class="intro-globe" id="intro-globe" aria-hidden="true"></div>
  <p class="intro-loading" id="intro-loading" aria-hidden="true" data-i18n="intro.loading">{{intro.loading}}</p>
  <div class="intro-reel" id="intro-reel" role="group" aria-label="{{a:intro.reel.label}}" data-i18n-aria-label="intro.reel.label"></div>
  <div class="intro-cards" id="intro-cards" role="group" aria-label="{{a:intro.photos.label}}" data-i18n-aria-label="intro.photos.label"></div>
  <button type="button" class="btn btn-primary intro-continue" id="intro-continue" data-i18n="intro.continue" hidden>{{intro.continue}}</button>
  <p class="visually-hidden" id="intro-live" role="status" aria-live="polite"></p>
  <div class="intro-progress" aria-hidden="true"><span id="intro-progress"></span></div>
</div>'''

home = '''  <section class="hero">
    <div class="wrap hero-grid">
      <div class="hero-copy">
        <h1 data-i18n="site.tagline">{{site.tagline}}</h1>
        <p class="lede" data-i18n="home.lede">{{home.lede}}</p>
        <div class="hero-actions">
          <a class="btn btn-primary" href="explore.html" data-i18n="home.cta.explore">{{home.cta.explore}}</a>
          <a class="btn" href="about.html#sources" data-i18n="home.cta.standards">{{home.cta.standards}}</a>
          <button type="button" class="btn js-only" id="replay-intro" data-i18n="intro.replay" hidden>{{intro.replay}}</button>
        </div>
        <form class="hero-search" action="explore.html" method="get" role="search">
          <h2 data-i18n="home.search.title">{{home.search.title}}</h2>
          <div class="search-row">
            <div class="field">
              <label for="home-search" data-i18n="home.search.label">{{home.search.label}}</label>
              <input id="home-search" name="q" type="search" autocomplete="off" maxlength="80" required>
            </div>
            <button class="btn btn-primary" type="submit" data-i18n="home.search.button">{{home.search.button}}</button>
          </div>
        </form>
        <p class="hint"><a href="search.html" data-i18n="home.search.all">{{home.search.all}}</a></p>
      </div>
      <section class="globe-card" aria-labelledby="globe-title">
        <h2 id="globe-title" data-i18n="home.globe.title">{{home.globe.title}}</h2>
        <a class="skip-inline" href="#after-globe" data-i18n="home.globe.skip">{{home.globe.skip}}</a>
        <div class="globe-stage">
          <div id="globe" class="globe" role="group" aria-label="{{a:home.globe.label}}" data-i18n-aria-label="home.globe.label"></div>
          <p id="globe-note" class="globe-note" role="status"></p>
        </div>
        <p class="hint globe-hint" data-i18n="home.globe.hint">{{home.globe.hint}}</p>
        <div class="globe-controls js-only" role="group" aria-label="{{a:globe.controls}}" data-i18n-aria-label="globe.controls" hidden>
          <button type="button" class="btn btn-small" data-globe="left" data-i18n="globe.left">{{globe.left}}</button>
          <button type="button" class="btn btn-small" data-globe="right" data-i18n="globe.right">{{globe.right}}</button>
          <button type="button" class="btn btn-small" data-globe="up" data-i18n="globe.up">{{globe.up}}</button>
          <button type="button" class="btn btn-small" data-globe="down" data-i18n="globe.down">{{globe.down}}</button>
          <button type="button" class="btn btn-small" data-globe="zoomin" data-i18n="globe.zoomin">{{globe.zoomin}}</button>
          <button type="button" class="btn btn-small" data-globe="zoomout" data-i18n="globe.zoomout">{{globe.zoomout}}</button>
          <button type="button" class="btn btn-small" data-globe="pause" data-i18n="globe.pause">{{globe.pause}}</button>
        </div>
        <form id="globe-finder" class="globe-finder js-only" hidden>
          <div class="field">
            <label for="globe-country" data-i18n="globe.finder.label">{{globe.finder.label}}</label>
            <div class="search-row">
              <select id="globe-country"><option value="" data-i18n="globe.finder.placeholder">{{globe.finder.placeholder}}</option></select>
              <button type="submit" class="btn btn-primary" data-i18n="globe.finder.open">{{globe.finder.open}}</button>
            </div>
          </div>
          <p id="finder-status" class="status-line" role="status"></p>
        </form>
        <p class="hint" id="after-globe"><a href="explore.html" data-i18n="home.browse">{{home.browse}}</a></p>
        <p class="hint globe-credit"><span data-i18n="home.globe.credit">{{home.globe.credit}}</span> <a href="third-party-notices.txt" data-i18n="home.globe.licenses">{{home.globe.licenses}}</a></p>
      </section>
    </div>
  </section>
  <section class="section">
    <div class="wrap">
      <h2 data-i18n="home.pillars.title">{{home.pillars.title}}</h2>
      <div class="pillars">
        <div class="pillar"><h3 data-i18n="home.pillar.awareness.title">{{home.pillar.awareness.title}}</h3><p data-i18n="home.pillar.awareness.text">{{home.pillar.awareness.text}}</p></div>
        <div class="pillar"><h3 data-i18n="home.pillar.education.title">{{home.pillar.education.title}}</h3><p data-i18n="home.pillar.education.text">{{home.pillar.education.text}}</p></div>
        <div class="pillar"><h3 data-i18n="home.pillar.action.title">{{home.pillar.action.title}}</h3><p data-i18n="home.pillar.action.text">{{home.pillar.action.text}}</p></div>
      </div>
    </div>
  </section>
  <section class="section">
    <div class="wrap">
      <div class="standards">
        <h2 data-i18n="home.standards.title">{{home.standards.title}}</h2>
        <ul class="checklist">
''' + li("home.standards", 4) + '''
        </ul>
      </div>
    </div>
  </section>'''

explore = '''  <div class="page-head"><div class="wrap">
    <h1 data-i18n="explore.title">{{explore.title}}</h1>
    <p data-i18n="explore.lede">{{explore.lede}}</p>
    <p><a href="compare.html" data-i18n="explore.compare">{{explore.compare}}</a></p>
  </div></div>
  <div class="wrap section">
    <div class="field">
      <label for="country-search" data-i18n="explore.search.label">{{explore.search.label}}</label>
      <input id="country-search" type="search" autocomplete="off" maxlength="80" aria-describedby="country-hint">
      <p class="hint" id="country-hint" data-i18n="explore.search.hint">{{explore.search.hint}}</p>
    </div>
    <p class="status-line" id="country-status" role="status"></p>
    <div id="country-groups" class="country-groups"></div>
    <noscript><p class="alert" data-i18n="explore.noscript">{{explore.noscript}}</p></noscript>
  </div>'''

country = '''  <div class="wrap section">
    <a class="back-link" href="explore.html" data-i18n="country.back">{{country.back}}</a>
    <p id="country-flag" class="flag" aria-hidden="true" hidden></p>
    <h1 id="country-name" data-i18n="country.title.loading">{{country.title.loading}}</h1>
    <div id="country-error"></div>
    <div id="country-content" hidden>
      <div id="profile-banner"></div>
      <nav class="card toc" aria-labelledby="toc-title">
        <h2 id="toc-title" class="toc-title" data-i18n="profile.toc">{{profile.toc}}</h2>
        <ol id="profile-toc" class="toc-list"></ol>
      </nav>
      <fieldset class="filters" id="profile-filters">
        <legend data-i18n="profile.filters">{{profile.filters}}</legend>
        <label for="filter-missing"><input type="checkbox" id="filter-missing"> <span id="filter-missing-label" data-i18n="profile.filter.hide_missing">{{profile.filter.hide_missing}}</span></label>
        <label for="filter-old"><input type="checkbox" id="filter-old"> <span id="filter-old-label"></span></label>
        <p id="filter-status" class="status-line" role="status"></p>
      </fieldset>
      <section class="card profile-section" id="sec-overview" aria-labelledby="h-overview">
        <h2 id="h-overview" data-i18n="profile.section.overview">{{profile.section.overview}}</h2>
        <p class="section-intro" data-i18n="profile.intro.overview">{{profile.intro.overview}}</p>
        <dl class="facts">
          <dt data-i18n="country.official">{{country.official}}</dt><dd id="fact-official"></dd>
          <dt data-i18n="country.iso2">{{country.iso2}}</dt><dd id="fact-iso2"></dd>
          <dt data-i18n="country.iso3">{{country.iso3}}</dt><dd id="fact-iso3"></dd>
          <dt data-i18n="country.region">{{country.region}}</dt><dd><span id="fact-region"></span><span id="fact-region-note" class="fact-note"></span></dd>
          <dt data-i18n="country.income">{{country.income}}</dt><dd><span id="fact-income"></span><span id="fact-income-note" class="fact-note"></span></dd>
          <dt data-i18n="country.status">{{country.status}}</dt><dd id="fact-status"></dd>
        </dl>
        <div id="cards-overview" class="stat-grid"></div>
      </section>
      <div id="profile-sections"></div>
      <section class="card" id="country-photos" aria-labelledby="h-photos" hidden>
        <h2 id="h-photos" data-i18n="photos.title">{{photos.title}}</h2>
        <p class="section-intro" id="photos-intro"></p>
        <div id="photos-list" class="photo-grid"></div>
      </section>
      <section class="card" id="ways-to-help" aria-labelledby="h-ways">
        <h2 id="h-ways" data-i18n="ways.title">{{ways.title}}</h2>
        <p class="section-intro" id="ways-intro"></p>
        <div id="ways-list"></div>
      </section>
      <section class="card" id="how-to-read" aria-labelledby="h-read">
        <h2 id="h-read" data-i18n="profile.read.title">{{profile.read.title}}</h2>
        <ul class="plain-list">
          <li id="read-1"></li>
          <li data-i18n="profile.read.2">{{profile.read.2}}</li>
          <li data-i18n="profile.read.3">{{profile.read.3}}</li>
          <li data-i18n="profile.read.4">{{profile.read.4}}</li>
          <li data-i18n="profile.read.5">{{profile.read.5}}</li>
        </ul>
        <p><a id="compare-link" href="compare.html"></a></p>
      </section>
    </div>
    <noscript><p class="alert" data-i18n="country.noscript">{{country.noscript}}</p></noscript>
  </div>'''

compare = '''  <div class="page-head"><div class="wrap">
    <h1 data-i18n="compare.title">{{compare.title}}</h1>
    <p data-i18n="compare.lede">{{compare.lede}}</p>
  </div></div>
  <div class="wrap section">
    <a class="back-link" href="explore.html" data-i18n="compare.back">{{compare.back}}</a>
    <form id="compare-form" class="compare-form" aria-label="{{a:compare.form.label}}" data-i18n-aria-label="compare.form.label" novalidate>
      <div class="field">
        <label for="compare-indicator" data-i18n="compare.indicator">{{compare.indicator}}</label>
        <select id="compare-indicator" required><option value="" data-i18n="compare.indicator.placeholder">{{compare.indicator.placeholder}}</option></select>
      </div>
      <div class="compare-countries" id="compare-countries"></div>
      <button type="submit" class="btn btn-primary" data-i18n="compare.submit">{{compare.submit}}</button>
    </form>
    <p id="compare-status" class="status-line" role="status"></p>
    <div id="compare-error"></div>
    <div id="compare-result" hidden></div>
    <noscript><p class="alert" data-i18n="compare.noscript">{{compare.noscript}}</p></noscript>
  </div>'''

search = '''  <div class="page-head"><div class="wrap">
    <h1 data-i18n="search.title">{{search.title}}</h1>
    <p data-i18n="search.lede">{{search.lede}}</p>
  </div></div>
  <div class="wrap section">
    <form id="site-search-form" class="search-page-form" action="search.html" method="get" role="search">
      <div class="search-row">
        <div class="field">
          <label for="site-search-q" data-i18n="search.label">{{search.label}}</label>
          <input id="site-search-q" name="q" type="search" autocomplete="off" maxlength="80" aria-describedby="site-search-hint" required>
          <p class="hint" id="site-search-hint" data-i18n="search.hint">{{search.hint}}</p>
        </div>
        <button class="btn btn-primary" type="submit" data-i18n="search.button">{{search.button}}</button>
      </div>
    </form>
    <p id="search-status" class="status-line" role="status"></p>
    <div id="search-error"></div>
    <div id="search-results"></div>
    <section class="card search-browse" aria-labelledby="search-browse-title">
      <h2 id="search-browse-title" data-i18n="search.browse.title">{{search.browse.title}}</h2>
      <ul class="plain-list">
        <li><a href="explore.html" data-i18n="nav.explore">{{nav.explore}}</a></li>
        <li><a href="issues.html" data-i18n="nav.issues">{{nav.issues}}</a></li>
        <li><a href="help.html" data-i18n="nav.help">{{nav.help}}</a></li>
      </ul>
    </section>
    <noscript><p class="alert" data-i18n="common.noscript">{{common.noscript}}</p></noscript>
  </div>'''


# Global Issues: explainers written from official pages. Each entry is
# (id, code of the Ways to Help issue category, official source links, ids of compare-page measures).
# The sources are intergovernmental or peer-reviewed; every sentence in the locale file is checked against them
# (see docs/ISSUES.md). No statistic is repeated on the page itself.
ISSUES = [
    ("uhc", "primary_care_clinics",
     ["https://www.who.int/news-room/fact-sheets/detail/universal-health-coverage-%28uhc%29"],
     ["SH.XPD.CHEX.GD.ZS"]),
    ("ntd", "neglected_tropical_disease",
     ["https://www.who.int/news-room/q-a-detail/neglected-tropical-diseases",
      "https://pmc.ncbi.nlm.nih.gov/articles/PMC10014038/table/T2"],
     []),
    ("rare", "rare_disease",
     ["https://link.springer.com/article/10.1186/s13023-024-03322-7",
      "https://www.pubmed.gov/26409619/"],
     []),
    ("wash", "water_sanitation_hygiene",
     ["https://data.unicef.org/topic/water-and-sanitation/drinking-water/",
      "https://data.unicef.org/topic/sanitation/",
      "https://www.who.int/teams/environment-climate-change-and-health/water-sanitation-and-health/monitoring-and-evidence/wash-monitoring"],
     ["SH.H2O.BASW.ZS", "SH.STA.BASS.ZS"]),
    ("nutrition", "nutrition_food_security",
     ["https://data.unicef.org/topic/nutrition/malnutrition/",
      "https://www.who.int/publications/i/item/9789240100190"],
     ["SH.STA.STNT.ZS"]),
    ("education", "education",
     ["https://uis.unesco.org/sites/default/files/documents/new-methodology-shows-258-million-children-adolescents-and-youth-are-out-school.pdf",
      "https://databank.worldbank.org/metadataglossary/gender-statistics/series/SE.PRM.UNER.MA"],
     ["SE.PRM.UNER"]),
    ("labour", "child_protection_labor",
     ["https://data.unicef.org/topic/child-protection/child-labour/",
      "https://www.ilo.org/resource/other/2024-global-estimates-child-labour-frequently-asked-questions",
      "https://ilostat.ilo.org/methods/concepts-and-definitions/description-child-labour-statistics"],
     ["SL.TLF.0714.ZS"]),
]


def issue_section(issue_id, help_code, sources, measures):
    k = f"issues.{issue_id}"
    src = "\n".join(
        f'          <li><a href="{html.escape(url, quote=True)}" rel="noopener noreferrer" data-i18n="{k}.src.{n}">{{{{{k}.src.{n}}}}}</a></li>'
        for n, url in enumerate(sources, 1))
    here = [f'          <li><a href="help.html?issue={help_code}" data-i18n="issues.link.help">{{{{issues.link.help}}}}</a></li>']
    here += [f'          <li><a href="compare.html?indicator=wdi.{code}" data-i18n="{k}.compare.{n}">{{{{{k}.compare.{n}}}}}</a></li>'
             for n, code in enumerate(measures, 1)]
    return f'''    <section class="card issue" id="{issue_id}" aria-labelledby="{issue_id}-title">
      <h2 id="{issue_id}-title" data-i18n="{k}.title">{{{{{k}.title}}}}</h2>
      <h3 data-i18n="issues.h.what">{{{{issues.h.what}}}}</h3>
      <p data-i18n="{k}.what">{{{{{k}.what}}}}</p>
      <h3 data-i18n="issues.h.measure">{{{{issues.h.measure}}}}</h3>
      <p data-i18n="{k}.measure">{{{{{k}.measure}}}}</p>
      <h3 data-i18n="issues.h.caveat">{{{{issues.h.caveat}}}}</h3>
      <p data-i18n="{k}.caveat">{{{{{k}.caveat}}}}</p>
      <div class="issue-links">
        <h3 data-i18n="issues.h.sources">{{{{issues.h.sources}}}}</h3>
        <ul class="plain-list">
{src}
        </ul>
        <h3 data-i18n="issues.h.here">{{{{issues.h.here}}}}</h3>
        <ul class="plain-list">
{chr(10).join(here)}
        </ul>
      </div>
    </section>'''


def issues_page():
    toc = "\n".join(f'        <li><a href="#{i}" data-i18n="issues.{i}.title">{{{{issues.{i}.title}}}}</a></li>' for i, *_ in ISSUES)
    sections = "\n".join(issue_section(*entry) for entry in ISSUES)
    return f'''  <div class="page-head"><div class="wrap">
    <h1 data-i18n="issues.title">{{{{issues.title}}}}</h1>
    <p data-i18n="issues.lede">{{{{issues.lede}}}}</p>
  </div></div>
  <div class="wrap section stack">
    <section class="card" aria-labelledby="issues-how-title">
      <h2 id="issues-how-title" data-i18n="issues.how.title">{{{{issues.how.title}}}}</h2>
      <ul class="plain-list">
{li("issues.how", 4)}
      </ul>
    </section>
    <nav class="card" aria-label="{{{{a:issues.toc.label}}}}" data-i18n-aria-label="issues.toc.label">
      <ul class="plain-list issue-toc">
{toc}
      </ul>
    </nav>
{sections}
  </div>'''


directory = '''  <div class="page-head"><div class="wrap">
    <h1 data-i18n="help.title">{{help.title}}</h1>
    <p data-i18n="help.lede">{{help.lede}}</p>
  </div></div>
  <div class="wrap section stack">
    <section class="card" aria-labelledby="how-title">
      <h2 id="how-title" data-i18n="help.how.title">{{help.how.title}}</h2>
      <ul class="plain-list">
''' + li("help.how", 5) + '''
      </ul>
    </section>
    <section class="card" aria-labelledby="legend-title">
      <h2 id="legend-title" data-i18n="help.legend.title">{{help.legend.title}}</h2>
      <dl class="legend">
        <dt data-i18n="help.status.verified">{{help.status.verified}}</dt><dd data-i18n="help.status.verified.def">{{help.status.verified.def}}</dd>
        <dt data-i18n="help.status.website_identified">{{help.status.website_identified}}</dt><dd data-i18n="help.status.website_identified.def">{{help.status.website_identified.def}}</dd>
        <dt data-i18n="help.status.under_review">{{help.status.under_review}}</dt><dd data-i18n="help.status.under_review.def">{{help.status.under_review.def}}</dd>
      </dl>
      <p class="hint" data-i18n="help.legend.suspended">{{help.legend.suspended}}</p>
    </section>
    <section aria-labelledby="find-title">
      <h2 id="find-title" data-i18n="help.filter.title">{{help.filter.title}}</h2>
      <form id="directory-filter" class="filter-form" novalidate>
        <div class="field">
          <label for="f-country" data-i18n="help.filter.country">{{help.filter.country}}</label>
          <select id="f-country"><option value="" data-i18n="help.filter.country.all">{{help.filter.country.all}}</option></select>
        </div>
        <div class="field">
          <label for="f-issue" data-i18n="help.filter.issue">{{help.filter.issue}}</label>
          <select id="f-issue"><option value="" data-i18n="help.filter.issue.all">{{help.filter.issue.all}}</option></select>
        </div>
        <div class="field">
          <label for="f-status" data-i18n="help.filter.status">{{help.filter.status}}</label>
          <select id="f-status"><option value="" data-i18n="help.filter.status.all">{{help.filter.status.all}}</option></select>
        </div>
        <div class="field">
          <label for="f-q" data-i18n="help.filter.q">{{help.filter.q}}</label>
          <input id="f-q" type="search" maxlength="80" autocomplete="off" aria-describedby="f-q-hint">
          <p class="hint" id="f-q-hint" data-i18n="help.filter.q.hint">{{help.filter.q.hint}}</p>
        </div>
        <div class="filter-actions">
          <button type="submit" class="btn btn-primary" data-i18n="help.filter.apply">{{help.filter.apply}}</button>
          <button type="button" class="btn" id="f-clear" data-i18n="help.filter.clear">{{help.filter.clear}}</button>
        </div>
      </form>
      <p class="status-line" id="directory-status" role="status"></p>
      <div id="directory-error"></div>
      <div id="directory-list" class="org-list"></div>
      <noscript><p class="alert" data-i18n="help.noscript">{{help.noscript}}</p></noscript>
    </section>
  </div>'''

about = '''  <div class="page-head"><div class="wrap">
    <h1 data-i18n="about.title">{{about.title}}</h1>
    <p data-i18n="about.lede">{{about.lede}}</p>
  </div></div>
  <div class="wrap section">
    <h2 data-i18n="about.principles.title">{{about.principles.title}}</h2>
    <ul class="plain-list">
''' + li("about.principle", 6) + '''
    </ul>
    <h2 data-i18n="about.terms.title">{{about.terms.title}}</h2>
    <p data-i18n="about.terms.text">{{about.terms.text}}</p>
    <h2 id="sources" data-i18n="about.sources.title">{{about.sources.title}}</h2>
    <p data-i18n="about.sources.lede">{{about.sources.lede}}</p>
    <p data-i18n="about.sources.reject">{{about.sources.reject}}</p>
    <div id="source-list" aria-live="polite"><p data-i18n="about.sources.loading">{{about.sources.loading}}</p></div>
    <h2 id="credit" data-i18n="about.credit.title">{{about.credit.title}}</h2>
    <p data-i18n="about.credit.text">{{about.credit.text}}</p>
    <p><a href="https://data.worldbank.org/summary-terms-of-use" rel="noopener noreferrer" data-i18n="about.credit.link">{{about.credit.link}}</a></p>
  </div>'''


# ============================================================================================ Phase 5: accounts
def fld(fid, key, kind="text", hint=None, extra="", name=None):
    """A labelled input with an optional hint and an error line that scripts fill in (never inline handlers)."""
    describedby = f' aria-describedby="{fid}-hint"' if hint else ""
    hint_html = f'\n      <p class="hint" id="{fid}-hint" data-i18n="{hint}">{{{{{hint}}}}}</p>' if hint else ""
    return f'''    <div class="field">
      <label for="{fid}" data-i18n="{key}">{{{{{key}}}}}</label>
      <input id="{fid}" name="{name or fid}" type="{kind}"{describedby} {extra}>{hint_html}
      <p class="field-error" id="{fid}-error" hidden></p>
    </div>'''


def area(fid, key, hint=None, rows=8, maxlength=10000):
    describedby = f' aria-describedby="{fid}-hint"' if hint else ""
    hint_html = f'\n      <p class="hint" id="{fid}-hint" data-i18n="{hint}">{{{{{hint}}}}}</p>' if hint else ""
    return f'''    <div class="field">
      <label for="{fid}" data-i18n="{key}">{{{{{key}}}}}</label>
      <textarea id="{fid}" name="{fid}" rows="{rows}" maxlength="{maxlength}"{describedby}></textarea>{hint_html}
      <p class="field-error" id="{fid}-error" hidden></p>
    </div>'''


def sel(fid, key, first=None, first_key=None):
    option = f'<option value="" data-i18n="{first_key}">{{{{{first_key}}}}}</option>' if first_key else ""
    return f'''    <div class="field">
      <label for="{fid}" data-i18n="{key}">{{{{{key}}}}}</label>
      <select id="{fid}" name="{fid}">{option}</select>
      <p class="field-error" id="{fid}-error" hidden></p>
    </div>'''


def formbox(fid):
    return f'    <div class="alert form-alert" id="{fid}-alert" role="alert" tabindex="-1" hidden></div>'


def narrow(title, lede, inner):
    return f'''  <div class="page-head"><div class="wrap">
    <h1 data-i18n="{title}">{{{{{title}}}}}</h1>
    <p data-i18n="{lede}">{{{{{lede}}}}}</p>
  </div></div>
  <div class="wrap section">
    <div class="form-page">
{inner}
    </div>
    <noscript><p class="alert" data-i18n="common.noscript">{{{{common.noscript}}}}</p></noscript>
  </div>'''


login = narrow("auth.login.title", "auth.login.lede", '''      <p id="login-already" class="alert alert-info" hidden><span data-i18n="auth.login.already">{{auth.login.already}}</span> <a href="account.html" data-i18n="auth.login.account">{{auth.login.account}}</a></p>
      <form id="login-form" class="card form-card" novalidate>
''' + formbox("login-form") + "\n" + fld("login-email", "auth.login.email", "email", extra='autocomplete="username" maxlength="254" required', name="email") + "\n" +
    fld("login-password", "auth.login.password", "password", extra='autocomplete="current-password" maxlength="256" required', name="password") + '''
        <button type="submit" class="btn btn-primary" data-i18n="auth.login.submit">{{auth.login.submit}}</button>
      </form>
      <p><a href="forgot.html" data-i18n="auth.login.forgot">{{auth.login.forgot}}</a></p>
      <p><a href="register.html" data-i18n="auth.login.new">{{auth.login.new}}</a></p>''')

register = narrow("auth.register.title", "auth.register.lede", '''      <form id="register-form" class="card form-card" novalidate>
''' + formbox("register-form") + "\n" + fld("reg-email", "auth.register.email", "email", "auth.register.email.hint", 'autocomplete="email" maxlength="254" required', "email") + "\n" +
    fld("reg-name", "auth.register.name", "text", "auth.register.name.hint", 'autocomplete="nickname" maxlength="30" required', "display_name") + "\n" +
    fld("reg-password", "auth.register.password", "password", "auth.register.password.hint", 'autocomplete="new-password" maxlength="128" required', "password") + '''
        <div class="field field-check">
          <label for="reg-terms"><input id="reg-terms" name="accept_terms" type="checkbox" aria-describedby="reg-terms-error"> <span id="reg-terms-label"></span></label>
          <p class="field-error" id="reg-terms-error" hidden></p>
        </div>
        <button type="submit" class="btn btn-primary" data-i18n="auth.register.submit">{{auth.register.submit}}</button>
      </form>
      <div id="register-done" class="card" hidden>
        <h2 data-i18n="auth.register.done">{{auth.register.done}}</h2>
        <p id="register-done-text"></p>
        <p><a class="btn btn-primary" href="community.html" data-i18n="auth.register.next">{{auth.register.next}}</a></p>
      </div>
      <p id="register-have"><a href="login.html" data-i18n="auth.register.have">{{auth.register.have}}</a></p>''')

forgot = narrow("auth.forgot.title", "auth.forgot.lede", '''      <form id="forgot-form" class="card form-card" novalidate>
''' + formbox("forgot-form") + "\n" + fld("forgot-email", "auth.login.email", "email", extra='autocomplete="email" maxlength="254" required', name="email") + '''
        <button type="submit" class="btn btn-primary" data-i18n="auth.forgot.submit">{{auth.forgot.submit}}</button>
      </form>
      <p id="forgot-sent" class="alert alert-info" role="status" hidden data-i18n="auth.forgot.sent">{{auth.forgot.sent}}</p>''')

reset = narrow("auth.reset.title", "auth.reset.title", '''      <p id="reset-missing" class="alert" hidden><span data-i18n="auth.reset.missing">{{auth.reset.missing}}</span> <a href="forgot.html" data-i18n="auth.login.forgot">{{auth.login.forgot}}</a></p>
      <form id="reset-form" class="card form-card" novalidate hidden>
''' + formbox("reset-form") + "\n" + fld("reset-password", "auth.reset.password", "password", "auth.register.password.hint", 'autocomplete="new-password" maxlength="128" required', "password") + '''
        <button type="submit" class="btn btn-primary" data-i18n="auth.reset.submit">{{auth.reset.submit}}</button>
      </form>
      <p id="reset-done" class="alert alert-info" role="status" hidden><span data-i18n="auth.reset.done">{{auth.reset.done}}</span> <a href="login.html" data-i18n="auth.login.title">{{auth.login.title}}</a></p>''')

verify = narrow("auth.verify.title", "auth.verify.title", '''      <p id="verify-status" class="alert alert-info" role="status" data-i18n="auth.verify.working">{{auth.verify.working}}</p>
      <p id="verify-next" hidden><a class="btn btn-primary" href="community.html" data-i18n="auth.register.next">{{auth.register.next}}</a></p>''')

account = ('''  <div class="page-head"><div class="wrap">
    <h1 data-i18n="account.title">{{account.title}}</h1>
    <p data-i18n="account.lede">{{account.lede}}</p>
  </div></div>
  <div class="wrap section">
    <p id="account-needsignin" class="alert" hidden><span data-i18n="account.needsignin">{{account.needsignin}}</span> <a href="login.html" data-i18n="common.signin_link">{{common.signin_link}}</a></p>
    <div id="account-content" class="stack" hidden>
      <section class="card" aria-labelledby="acc-overview">
        <h2 id="acc-overview" data-i18n="account.overview">{{account.overview}}</h2>
        <dl class="facts">
          <dt data-i18n="account.name">{{account.name}}</dt><dd id="acc-name"></dd>
          <dt data-i18n="account.email">{{account.email}}</dt><dd><span id="acc-email"></span> <span id="acc-email-state" class="badge"></span></dd>
          <dt data-i18n="account.role">{{account.role}}</dt><dd id="acc-role"></dd>
          <dt data-i18n="account.status">{{account.status}}</dt><dd id="acc-status"></dd>
          <dt id="acc-until-label" data-i18n="account.restricted_until" hidden>{{account.restricted_until}}</dt><dd id="acc-until" hidden></dd>
          <dt data-i18n="account.joined">{{account.joined}}</dt><dd id="acc-joined"></dd>
        </dl>
        <p id="acc-resend-row" hidden><button type="button" class="btn" id="acc-resend" data-i18n="account.resend">{{account.resend}}</button></p>
        <p id="acc-resend-status" class="status-line" role="status"></p>
      </section>
      <section class="card" id="acc-staff" aria-labelledby="acc-staff-title" hidden>
        <h2 id="acc-staff-title" data-i18n="account.staff.title">{{account.staff.title}}</h2>
        <p id="acc-staff-mod" hidden><a href="moderation.html" data-i18n="account.staff.moderation">{{account.staff.moderation}}</a></p>
        <p id="acc-staff-admin" hidden><a href="admin.html" data-i18n="account.staff.admin">{{account.staff.admin}}</a></p>
      </section>
      <section class="card" aria-labelledby="acc-notices-title">
        <h2 id="acc-notices-title" data-i18n="account.notices.title">{{account.notices.title}}</h2>
        <div id="acc-notices" aria-live="polite"></div>
      </section>
      <section class="card" aria-labelledby="acc-name-title">
        <h2 id="acc-name-title" data-i18n="account.name.title">{{account.name.title}}</h2>
        <form id="name-form" class="form-card" novalidate>
''' + formbox("name-form") + "\n" + fld("name-new", "account.name.new", "text", extra='maxlength="30" required autocomplete="nickname"', name="display_name") + '''
          <button type="submit" class="btn btn-primary" data-i18n="account.name.submit">{{account.name.submit}}</button>
        </form>
      </section>
      <section class="card" aria-labelledby="acc-password-title">
        <h2 id="acc-password-title" data-i18n="account.password.title">{{account.password.title}}</h2>
        <form id="password-form" class="form-card" novalidate>
''' + formbox("password-form") + "\n" + fld("pw-current", "account.password.current", "password", extra='autocomplete="current-password" maxlength="256" required', name="current_password") + "\n" +
    fld("pw-new", "account.password.new", "password", "auth.register.password.hint", 'autocomplete="new-password" maxlength="128" required', "new_password") + '''
          <button type="submit" class="btn btn-primary" data-i18n="account.password.submit">{{account.password.submit}}</button>
        </form>
      </section>
      <section class="card" aria-labelledby="acc-email-title">
        <h2 id="acc-email-title" data-i18n="account.email.title">{{account.email.title}}</h2>
        <form id="email-form" class="form-card" novalidate>
''' + formbox("email-form") + "\n" + fld("em-new", "account.email.new", "email", extra='autocomplete="email" maxlength="254" required', name="new_email") + "\n" +
    fld("em-password", "account.password.current", "password", extra='autocomplete="current-password" maxlength="256" required', name="password") + '''
          <button type="submit" class="btn btn-primary" data-i18n="account.email.submit">{{account.email.submit}}</button>
        </form>
      </section>
      <section class="card" aria-labelledby="acc-data-title">
        <h2 id="acc-data-title" data-i18n="account.data.title">{{account.data.title}}</h2>
        <p data-i18n="account.data.text">{{account.data.text}}</p>
        <p><a class="btn" id="acc-export" download="global-awareness-my-data.json" data-i18n="account.data.download">{{account.data.download}}</a></p>
        <p>
          <button type="button" class="btn" id="acc-signout" data-i18n="account.signout">{{account.signout}}</button>
          <button type="button" class="btn" id="acc-signout-all" data-i18n="account.signout.all">{{account.signout.all}}</button>
        </p>
      </section>
      <section class="card" aria-labelledby="acc-delete-title">
        <h2 id="acc-delete-title" data-i18n="account.delete.title">{{account.delete.title}}</h2>
        <p data-i18n="account.delete.text">{{account.delete.text}}</p>
        <form id="delete-form" class="form-card" novalidate>
''' + formbox("delete-form") + "\n" + fld("del-password", "account.delete.password", "password", extra='autocomplete="current-password" maxlength="256" required', name="password") + '''
          <div class="field field-check"><label for="del-content"><input id="del-content" name="delete_content" type="checkbox"> <span data-i18n="account.delete.content">{{account.delete.content}}</span></label></div>
          <button type="submit" class="btn btn-danger" data-i18n="account.delete.submit">{{account.delete.submit}}</button>
        </form>
      </section>
    </div>
    <p id="account-status" class="status-line" role="status"></p>
    <noscript><p class="alert" data-i18n="common.noscript">{{common.noscript}}</p></noscript>
  </div>''')

# ============================================================================================ Phase 5: community
community = ('''  <div class="page-head"><div class="wrap">
    <h1 data-i18n="community.title">{{community.title}}</h1>
    <p data-i18n="community.lede">{{community.lede}}</p>
    <p id="community-rules"></p>
  </div></div>
  <div class="wrap section">
    <p><a class="btn btn-primary" id="community-start" href="discussion-new.html" data-i18n="community.start">{{community.start}}</a></p>
    <section aria-labelledby="community-find">
      <h2 id="community-find" data-i18n="community.filter.title">{{community.filter.title}}</h2>
      <form id="community-filter" class="filter-form" novalidate>
''' + sel("cf-category", "community.filter.category", first_key="cat.all") + "\n" + sel("cf-country", "community.filter.country", first_key="community.filter.country.all") + '''
        <div class="field">
          <label for="cf-q" data-i18n="community.filter.q">{{community.filter.q}}</label>
          <input id="cf-q" type="search" maxlength="80" autocomplete="off">
        </div>
        <div class="filter-actions">
          <button type="submit" class="btn btn-primary" data-i18n="community.filter.apply">{{community.filter.apply}}</button>
          <button type="button" class="btn" id="cf-clear" data-i18n="community.filter.clear">{{community.filter.clear}}</button>
        </div>
      </form>
    </section>
    <p class="status-line" id="community-status" role="status"></p>
    <div id="community-error"></div>
    <div id="community-list" class="post-list"></div>
    <nav class="pager" id="community-pager" aria-label="{{a:community.title}}" hidden>
      <button type="button" class="btn" id="pager-prev" data-i18n="common.previous">{{common.previous}}</button>
      <button type="button" class="btn" id="pager-next" data-i18n="common.next">{{common.next}}</button>
    </nav>
    <noscript><p class="alert" data-i18n="common.noscript">{{common.noscript}}</p></noscript>
  </div>''')

discussion_new = narrow("post.new.title", "post.new.lede", '''      <p id="new-blocked" class="alert" role="status" hidden></p>
      <form id="post-form" class="card form-card" novalidate>
''' + formbox("post-form") + "\n" + fld("pn-title", "post.new.field.title", "text", "post.new.field.title.hint", 'maxlength="150" required autocomplete="off"', "title") + "\n" +
    sel("pn-category", "post.new.field.category") + "\n" + sel("pn-country", "post.new.field.country", first_key="post.new.field.country.none") + "\n" +
    area("pn-content", "post.new.field.content", "post.new.field.content.hint", 10, 10000) + '''
        <div id="pn-screen" class="alert screen-warning" role="alert" tabindex="-1" hidden>
          <p><strong data-i18n="screen.title">{{screen.title}}</strong></p>
          <ul id="pn-screen-list" class="plain-list"></ul>
          <p><button type="button" class="btn btn-primary" id="pn-confirm" data-i18n="screen.confirm">{{screen.confirm}}</button> <button type="button" class="btn" id="pn-edit" data-i18n="screen.edit">{{screen.edit}}</button></p>
        </div>
        <button type="submit" class="btn btn-primary" id="pn-submit" data-i18n="post.new.submit">{{post.new.submit}}</button>
      </form>
      <p id="new-held" class="alert alert-info" role="status" hidden></p>
      <p class="hint"><a href="guidelines.html" data-i18n="footer.guidelines">{{footer.guidelines}}</a></p>''')

discussion = ('''  <div class="wrap section">
    <a class="back-link" href="community.html" data-i18n="discussion.back">{{discussion.back}}</a>
    <h1 id="d-title" data-i18n="discussion.title.loading">{{discussion.title.loading}}</h1>
    <div id="d-error"></div>
    <div id="d-content" hidden>
      <article class="card" id="d-post" aria-labelledby="d-title">
        <p class="post-meta" id="d-meta"></p>
        <p class="alert alert-info" id="d-status" hidden></p>
        <div class="post-body" id="d-body"></div>
        <div id="d-reactions" class="reactions" role="group" aria-label="{{a:discussion.reactions}}" data-i18n-aria-label="discussion.reactions"></div>
        <p class="status-line" id="d-action-status" role="status"></p>
        <div id="d-actions" class="post-actions"></div>
        <div id="d-forms"></div>
      </article>
      <section class="card" id="d-mod" aria-labelledby="d-mod-title" hidden>
        <h2 id="d-mod-title" data-i18n="discussion.mod.title">{{discussion.mod.title}}</h2>
        <p id="d-mod-flags"></p>
        <div id="d-mod-form"></div>
      </section>
      <section class="card" aria-labelledby="d-comments-title">
        <h2 id="d-comments-title" data-i18n="discussion.comments.title">{{discussion.comments.title}}</h2>
        <div id="d-comments"></div>
        <div id="d-comment-box"></div>
      </section>
    </div>
    <noscript><p class="alert" data-i18n="common.noscript">{{common.noscript}}</p></noscript>
  </div>''')

moderation = ('''  <div class="page-head"><div class="wrap">
    <h1 data-i18n="mod.title">{{mod.title}}</h1>
    <p data-i18n="mod.lede">{{mod.lede}}</p>
  </div></div>
  <div class="wrap section">
    <p id="mod-denied" class="alert" role="alert" hidden></p>
    <div id="mod-content" class="stack" hidden>
      <section class="card" aria-labelledby="mod-held-title">
        <h2 id="mod-held-title" data-i18n="mod.held.title">{{mod.held.title}}</h2>
        <div id="mod-held"></div>
      </section>
      <section class="card" aria-labelledby="mod-reported-title">
        <h2 id="mod-reported-title" data-i18n="mod.reported.title">{{mod.reported.title}}</h2>
        <div id="mod-reported"></div>
      </section>
      <section class="card" aria-labelledby="mod-appeals-title">
        <h2 id="mod-appeals-title" data-i18n="mod.appeals.title">{{mod.appeals.title}}</h2>
        <div id="mod-appeals"></div>
      </section>
      <section class="card" aria-labelledby="mod-trail-title">
        <h2 id="mod-trail-title" data-i18n="mod.trail.title">{{mod.trail.title}}</h2>
        <div id="mod-trail"></div>
      </section>
    </div>
    <p id="mod-status" class="status-line" role="status"></p>
    <noscript><p class="alert" data-i18n="common.noscript">{{common.noscript}}</p></noscript>
  </div>''')

admin_sections = [("overview", "admin.overview.title"), ("users", "admin.users.title"), ("orgs", "admin.orgs.title"),
                  ("reports", "admin.reports.title"), ("privacy", "admin.privacy.title"), ("audit", "admin.audit.title"),
                  ("review", "admin.review.title"), ("health", "admin.health.title")]
admin_toc = "\n".join(f'        <li><a href="#adm-{k}" data-i18n="{t}">{{{{{t}}}}}</a></li>' for k, t in admin_sections)
admin_blocks = "\n".join(f'''      <section class="card" id="adm-{k}" aria-labelledby="adm-{k}-title">
        <h2 id="adm-{k}-title" data-i18n="{t}">{{{{{t}}}}}</h2>
        <div id="adm-{k}-body" aria-live="polite"></div>
      </section>''' for k, t in admin_sections)
admin = f'''  <div class="page-head"><div class="wrap">
    <h1 data-i18n="admin.title">{{{{admin.title}}}}</h1>
    <p data-i18n="admin.lede">{{{{admin.lede}}}}</p>
  </div></div>
  <div class="wrap section">
    <p id="admin-denied" class="alert" role="alert" hidden></p>
    <div id="admin-content" class="stack" hidden>
      <nav class="card toc" aria-labelledby="adm-nav-title">
        <h2 id="adm-nav-title" class="toc-title" data-i18n="admin.nav">{{{{admin.nav}}}}</h2>
        <ol class="toc-list">
{admin_toc}
        </ol>
      </nav>
{admin_blocks}
    </div>
    <p id="admin-status" class="status-line" role="status"></p>
    <noscript><p class="alert" data-i18n="common.noscript">{{{{common.noscript}}}}</p></noscript>
  </div>'''

# ============================================================================================ Phase 5: legal pages
def legal(name, sections, extra=""):
    parts = [f'''  <div class="page-head"><div class="wrap">
    <h1 data-i18n="{name}.title">{{{{{name}.title}}}}</h1>
    <p data-i18n="{name}.lede">{{{{{name}.lede}}}}</p>
  </div></div>
  <div class="wrap section legal">''']
    for sid, count, kind in sections:
        parts.append(f'    <section aria-labelledby="{name}-{sid}"><h2 id="{name}-{sid}" data-i18n="{name}.{sid}.title">{{{{{name}.{sid}.title}}}}</h2>')
        if kind == "ul":
            parts.append('    <ul class="plain-list">\n' + li(f"{name}.{sid}", count) + '\n    </ul>')
        else:
            parts.extend(f'    <p data-i18n="{name}.{sid}.{i}">{{{{{name}.{sid}.{i}}}}}</p>' for i in range(1, count + 1))
        parts.append("    </section>")
    parts.append('    <p class="hint" data-i18n="legal.updated">{{legal.updated}}</p>')
    parts.append('    <p class="hint" data-i18n="legal.contact">{{legal.contact}}</p>')
    parts.append(extra)
    parts.append("  </div>")
    return "\n".join(parts)


privacy_request = ('''    <section aria-labelledby="privacy-request-title" class="card">
      <h2 id="privacy-request-title" data-i18n="privacy.request.title">{{privacy.request.title}}</h2>
      <p data-i18n="privacy.request.lede">{{privacy.request.lede}}</p>
      <form id="privacy-form" class="form-card" novalidate>
''' + formbox("privacy-form") + "\n" + sel("pr-kind", "privacy.request.kind") + "\n" +
    fld("pr-contact", "privacy.request.contact", "email", extra='autocomplete="email" maxlength="254" required', name="contact") + "\n" +
    area("pr-details", "privacy.request.details", None, 5, 1000) + '''
        <div class="hp-field" aria-hidden="true"><label for="pr-website">Website</label><input id="pr-website" name="website" type="text" tabindex="-1" autocomplete="off"></div>
        <button type="submit" class="btn btn-primary" data-i18n="privacy.request.submit">{{privacy.request.submit}}</button>
      </form>
      <p id="privacy-done" class="alert alert-info" role="status" hidden data-i18n="privacy.request.done">{{privacy.request.done}}</p>
    </section>''')

privacy = legal("privacy", [("reading", 3, "p"), ("account", 3, "p"), ("cookie", 2, "p"), ("content", 3, "p"), ("keep", 3, "p"),
                            ("rights", 3, "ul"), ("security", 2, "p"), ("others", 1, "p"), ("age", 1, "p")], privacy_request)
terms = legal("terms", [("what", 2, "p"), ("money", 1, "p"), ("account", 2, "p"), ("content", 2, "p"), ("service", 1, "p"), ("change", 1, "p")])
guidelines = legal("guidelines", [("welcome", 4, "ul"), ("not", 6, "ul"), ("how", 5, "ul")])


SITE = "Global Awareness"
page("index.html", SITE, "Global Awareness towards causes that matter: sourced information on healthcare, living conditions and education around the world.", "index.html", home, ["js/globe.js", "js/intro.js", "js/pages/home.js"], intro)
page("explore.html", f"Explore countries – {SITE}", "Browse countries and territories and open their profiles.", "explore.html", explore, ["js/pages/explore.js"])
page("country.html", f"Country profile – {SITE}", "Country profile.", None, country, ["js/chart.js", "js/pages/country.js"])
page("compare.html", f"Compare countries – {SITE}", "Compare one measure across two to four countries, with the reasons figures may not be comparable.", None, compare, ["js/pages/compare.js"])
page("issues.html", f"Global Issues – {SITE}", "Sourced explainers on healthcare access, neglected tropical and rare diseases, water, nutrition, education and child labor.", "issues.html", issues_page(), [])
page("search.html", f"Search – {SITE}", "Search countries, global issues, measures and listed organizations.", None, search, ["js/pages/search.js"])
page("help.html", f"Ways to Help – {SITE}", "Organizations with documented programs, and how each was checked.", "help.html", directory, ["js/pages/help.js"])
page("community.html", f"Community – {SITE}", "Public discussions on healthcare inequality and humanitarian work.", "community.html", community, ["js/pages/community.js"])
page("login.html", f"Sign in – {SITE}", "Sign in to take part in discussions.", "login.html", login, ["js/pages/auth.js"])
page("register.html", f"Create an account – {SITE}", "Create an optional account to take part in discussions.", "register.html", register, ["js/pages/auth.js"])
page("forgot.html", f"Reset your password – {SITE}", "Ask for a link to reset your password.", "forgot.html", forgot, ["js/pages/auth.js"])
page("reset.html", f"Choose a new password – {SITE}", "Choose a new password.", "reset.html", reset, ["js/pages/auth.js"])
page("verify.html", f"Confirm your email – {SITE}", "Confirm your email address.", "verify.html", verify, ["js/pages/auth.js"])
page("account.html", f"Your account – {SITE}", "Manage your account, data and moderation notices.", "account.html", account, ["js/pages/account.js"])
page("discussion-new.html", f"Start a discussion – {SITE}", "Start a public discussion.", "community.html", discussion_new, ["js/pages/post-new.js"])
page("discussion.html", f"Discussion – {SITE}", "A public discussion.", "community.html", discussion, ["js/pages/discussion.js"])
page("moderation.html", f"Moderation – {SITE}", "Review queue for moderators.", None, moderation, ["js/pages/moderation.js"])
page("admin.html", f"Administrator dashboard – {SITE}", "Administrator dashboard.", None, admin, ["js/pages/admin.js"])
page("privacy.html", f"Privacy policy – {SITE}", "What Global Awareness collects and why.", None, privacy, ["js/pages/privacy.js"])
page("terms.html", f"Terms of use – {SITE}", "Rules for using Global Awareness.", None, terms, [])
page("guidelines.html", f"Community guidelines – {SITE}", "What is welcome and what is not in discussions.", None, guidelines, [])
page("about.html", f"About – {SITE}", "Our mission, principles and approved data sources.", "about.html", about, ["js/pages/about.js"])
print("built")
