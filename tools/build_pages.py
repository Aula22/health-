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

def header(current):
    items = []
    for href, key in NAV:
        cur = ' aria-current="page"' if href == current else ""
        items.append(f'        <li><a href="{href}"{cur} data-i18n="{key}">{{{{{key}}}}}</a></li>')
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
    <p><a href="about.html#sources" data-i18n="footer.sources">{{footer.sources}}</a></p>
    <p><a href="about.html#credit" data-i18n="footer.credit">{{footer.credit}}</a></p>
  </div>
</footer>'''

def li(prefix, n):
    return "\n".join(f'      <li data-i18n="{prefix}.{i}">{{{{{prefix}.{i}}}}}</li>' for i in range(1, n + 1))

def page(filename, title, description, current, body, scripts, extra=''):
    script_tags = "\n".join(f'<script src="{s}" defer></script>' for s in ["js/ga.js"] + scripts)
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
        <p class="hint"><button type="button" class="btn btn-small js-only" id="replay-intro" data-i18n="intro.replay" hidden>{{intro.replay}}</button></p>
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

def stub(name, n):
    return f'''  <div class="page-head"><div class="wrap">
    <h1 data-i18n="{name}.title">{{{{{name}.title}}}}</h1>
    <p data-i18n="{name}.lede">{{{{{name}.lede}}}}</p>
  </div></div>
  <div class="wrap section">
    <p class="pill" data-i18n="stub.status">{{{{stub.status}}}}</p>
    <p data-i18n="stub.text">{{{{stub.text}}}}</p>
    <h2 data-i18n="stub.includes">{{{{stub.includes}}}}</h2>
    <ul class="plain-list">
''' + li(f"{name}.item", n) + '''
    </ul>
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

SITE = "Global Awareness"
page("index.html", SITE, "Global Awareness towards causes that matter: sourced information on healthcare, living conditions and education around the world.", "index.html", home, ["js/globe.js", "js/intro.js", "js/pages/home.js"], intro)
page("explore.html", f"Explore countries – {SITE}", "Browse countries and territories and open their profiles.", "explore.html", explore, ["js/pages/explore.js"])
page("country.html", f"Country profile – {SITE}", "Country profile.", None, country, ["js/chart.js", "js/pages/country.js"])
page("compare.html", f"Compare countries – {SITE}", "Compare one measure across two to four countries, with the reasons figures may not be comparable.", None, compare, ["js/pages/compare.js"])
page("issues.html", f"Global Issues – {SITE}", "Cross-country explainers on healthcare, water, education and child labor.", "issues.html", stub("issues", 4), [])
page("help.html", f"Ways to Help – {SITE}", "Organizations with documented programs, and how each was checked.", "help.html", directory, ["js/pages/help.js"])
page("community.html", f"Community – {SITE}", "Public discussions on healthcare inequality and humanitarian work.", "community.html", stub("community", 4), [])
page("about.html", f"About – {SITE}", "Our mission, principles and approved data sources.", "about.html", about, ["js/pages/about.js"])
print("built")
