(function () {
  'use strict';
  var GA = window.GA;
  var Chart = window.GAChart;
  var heading = document.getElementById('country-name');
  var content = document.getElementById('country-content');
  var errorBox = document.getElementById('country-error');
  if (!heading || !content || !errorBox) return;

  var TYPES = ['estimated', 'modeled', 'observed', 'projected'];
  var profile = null;

  // ---- small helpers -------------------------------------------------------------------------
  function text(tag, className, value) {
    var attrs = { text: value };
    if (className) attrs['class'] = className;
    return GA.el(tag, attrs);
  }

  function idFor(prefix, code) {
    return prefix + '-' + String(code).toLowerCase().replace(/[^a-z0-9]+/g, '-');
  }

  function typeLabel(type) {
    return TYPES.indexOf(type) >= 0 ? GA.t('stat.type.' + type) : type;
  }

  function link(url, label) {
    var safe = GA.safeUrl(url);
    if (!safe) return text('span', '', label);
    return GA.el('a', { href: safe, rel: 'noopener noreferrer', text: label });
  }

  function setField(id, value) {
    var target = document.getElementById(id);
    if (!target) return;
    target.textContent = '';
    if (value) target.textContent = value;
    else target.appendChild(text('span', 'missing', GA.t('country.unavailable')));
  }

  function fail(message, retry) {
    content.hidden = true;
    GA.showError(errorBox, message, retry);
  }

  function display(ind, value) {
    return GA.formatValue(value, ind.unit, ind.decimals);
  }

  // The number without its unit (the unit is given once, next to the name): "33.3", "12.5%".
  function short(ind, value) {
    var number = GA.formatNumber(value, ind.decimals);
    return ind.unit && ind.unit.charAt(0) === '%' ? number + '%' : number;
  }

  // Large axis numbers are abbreviated (250M); every other number on the page is written in full.
  function tickFormat(ind, series) {
    var big = Math.max.apply(null, series.map(function (p) { return Math.abs(p.value); })) >= 10000;
    return function (value, decimals) {
      if (!big) return GA.formatNumber(value, decimals);
      try {
        return new Intl.NumberFormat(GA.config.locale, { notation: 'compact', maximumFractionDigits: 1 }).format(value);
      } catch (e) {
        return GA.formatNumber(value, 0);
      }
    };
  }

  // ---- source details -------------------------------------------------------------------------
  function metaRow(list, label, valueNode) {
    list.appendChild(GA.el('dt', { text: label }));
    list.appendChild(GA.el('dd', {}, [valueNode]));
  }

  function details(ind) {
    var box = GA.el('details', { 'class': 'stat-details' });
    box.appendChild(GA.el('summary', { text: GA.t('stat.details') }));
    var list = GA.el('dl', { 'class': 'meta' });
    metaRow(list, GA.t('stat.definition'), document.createTextNode(ind.definition));
    if (ind.unit) metaRow(list, GA.t('stat.unit'), document.createTextNode(ind.unit));
    if (ind.comparability_note) metaRow(list, GA.t('stat.note'), document.createTextNode(ind.comparability_note));
    var latest = ind.latest;
    if (latest) {
      var p = latest.provenance;
      metaRow(list, GA.t('stat.datatype'), document.createTextNode(typeLabel(latest.data_type) + '. ' + GA.t('stat.type.' + latest.data_type + '.desc')));
      metaRow(list, GA.t('stat.source'), link(p.source_url, p.source_name + ' (' + p.publisher + ')'));
      if (p.original_providers) metaRow(list, GA.t('stat.original'), document.createTextNode(p.original_providers));
      metaRow(list, GA.t('stat.dataset'), link(p.dataset_url, p.dataset_title));
      if (p.original_indicator_code) metaRow(list, GA.t('stat.code'), text('code', '', p.original_indicator_code));
      if (p.methodology_url) metaRow(list, GA.t('stat.methodology'), link(p.methodology_url, p.methodology_url));
      if (p.license_url) metaRow(list, GA.t('stat.license'), link(p.license_url, p.license_url));
      if (p.publication_date) metaRow(list, GA.t('stat.published'), document.createTextNode(p.publication_date));
      metaRow(list, GA.t('stat.retrieved'), document.createTextNode(p.retrieval_date));
      metaRow(list, GA.t('stat.limits'), document.createTextNode(p.limitations || GA.t('stat.limits.pointer')));
      if (p.methodology_notes) metaRow(list, GA.t('stat.compiled'), document.createTextNode(p.methodology_notes));
      metaRow(list, GA.t('stat.review'), document.createTextNode(GA.t('stat.review.' + latest.verification_status)));
    }
    box.appendChild(list);
    return box;
  }

  // ---- chart + table alternative --------------------------------------------------------------
  function chartFigure(ind) {
    var numeric = ind.series.filter(function (p) { return p.value !== null; });
    var figure = GA.el('figure', { 'class': 'stat-chart' });
    if (numeric.length < 2) {
      figure.appendChild(text('figcaption', 'chart-note', GA.t('chart.single')));
      return figure;
    }
    var country = profile.country.name;
    var first = numeric[0].year, last = numeric[numeric.length - 1].year;
    var id = idFor('chart', ind.code);
    var pointsText = numeric.map(function (p) { return p.year + ': ' + display(ind, p.value); }).join('; ');
    var svg = Chart.line(numeric.map(function (p) {
      return { year: p.year, value: p.value, projected: p.data_type === 'projected' };
    }), {
      id: id, unit: ind.unit || '', decimals: ind.decimals, yearLabel: GA.t('chart.year'),
      format: function (v, d) { return GA.formatNumber(v, d); },
      tickFormat: tickFormat(ind, numeric),
      title: GA.t('chart.title', { name: ind.name, country: country, first: first, last: last }),
      description: GA.t('chart.desc', { name: ind.name, country: country, unit: ind.unit || '', points: pointsText })
    });
    figure.appendChild(svg);
    var caption = GA.t('chart.caption') + (numeric.some(function (p) { return p.data_type === 'projected'; }) ? ' ' + GA.t('chart.projection') : '');
    figure.appendChild(text('figcaption', 'chart-note', caption));

    var table = GA.el('details', { 'class': 'chart-table' });
    table.appendChild(GA.el('summary', { text: GA.t('chart.table') }));
    var grid = GA.el('table');
    grid.appendChild(GA.el('caption', { 'class': 'visually-hidden', text: ind.name + ', ' + country }));
    grid.appendChild(GA.el('thead', {}, [GA.el('tr', {}, [
      GA.el('th', { scope: 'col', text: GA.t('chart.year') }),
      GA.el('th', { scope: 'col', text: GA.t('chart.value') }),
      GA.el('th', { scope: 'col', text: GA.t('chart.type') })
    ])]));
    var body = GA.el('tbody');
    numeric.forEach(function (p) {
      body.appendChild(GA.el('tr', {}, [
        GA.el('th', { scope: 'row', text: String(p.year) }),
        GA.el('td', { text: display(ind, p.value) }),
        GA.el('td', { text: typeLabel(p.data_type) })
      ]));
    });
    grid.appendChild(body);
    table.appendChild(grid);
    figure.appendChild(table);
    return figure;
  }

  // ---- one indicator --------------------------------------------------------------------------
  function changeLine(ind) {
    var c = ind.change;
    if (!c) return null;
    var vars = {
      from_year: c.from_year, to_year: c.to_year, from: short(ind, c.from_value), to: short(ind, c.to_value),
      trend: GA.t('trend.' + c.trend)
    };
    var key = 'stat.change';
    if (c.percent !== null) {
      var sign = c.percent > 0 ? '+' : '';
      vars.percent = sign + GA.formatNumber(c.percent, 1) + '%';
      key = 'stat.change.percent';
    }
    return text('p', 'stat-change trend-' + c.trend, GA.t(key, vars));
  }

  function conflictBlock(ind) {
    var items = ind.conflicts;
    if (!items.length) return null;
    var box = GA.el('div', { 'class': 'stat-conflict' });
    items.forEach(function (conflict) {
      box.appendChild(text('p', '', GA.t('stat.conflict', { year: conflict.year })));
      var list = GA.el('ul');
      conflict.values.forEach(function (v) {
        var shown = v.value !== null ? display(ind, v.value) : v.text;
        list.appendChild(text('li', '', v.source_name + ': ' + shown));
      });
      box.appendChild(list);
    });
    return box;
  }

  function statCard(ind) {
    var id = idFor('stat', ind.code);
    var latest = ind.latest;
    var article = GA.el('article', {
      'class': 'stat' + (ind.available ? '' : ' stat-missing'), id: id,
      'data-available': ind.available ? '1' : '0', 'data-old': latest && latest.outdated ? '1' : '0'
    });
    article.appendChild(text('h3', 'stat-name', ind.name));
    if (!latest) {
      article.appendChild(text('p', 'stat-value missing', GA.t('country.unavailable')));
      article.appendChild(text('p', 'stat-explain', GA.t('stat.nodata.explain')));
      article.appendChild(details(ind));
      return article;
    }
    var value = GA.el('p', { 'class': 'stat-value' });
    if (latest.value !== null) {
      // The number is large and the unit small, but they read together: "12.5% of population".
      var number = GA.formatNumber(latest.value, ind.decimals);
      var unit = ind.unit || '';
      if (unit.charAt(0) === '%') { number += '%'; unit = unit.slice(1).trim(); }
      value.appendChild(text('strong', '', number));
      if (unit) {
        value.appendChild(document.createTextNode(' '));
        value.appendChild(text('span', 'stat-unit', unit));
      }
    } else {
      value.appendChild(text('strong', '', latest.text));
    }
    article.appendChild(value);
    var badges = GA.el('p', { 'class': 'stat-badges' });
    badges.appendChild(text('span', 'badge', GA.t('stat.year', { year: latest.year })));
    badges.appendChild(text('span', 'badge badge-type badge-' + latest.data_type, typeLabel(latest.data_type)));
    if (latest.outdated) badges.appendChild(text('span', 'badge badge-old', GA.t('stat.older', { age: latest.age_years })));
    article.appendChild(badges);
    if (latest.outdated) article.appendChild(text('p', 'stat-explain', GA.t('stat.older.explain', { year: latest.year })));
    var change = changeLine(ind);
    if (change) article.appendChild(change);
    var conflict = conflictBlock(ind);
    if (conflict) article.appendChild(conflict);
    if (ind.value_kind === 'numeric') article.appendChild(chartFigure(ind));
    article.appendChild(details(ind));
    return article;
  }

  // ---- sections -------------------------------------------------------------------------------
  function sectionTitle(key) { return GA.t('profile.section.' + key); }

  function progressSummary(allIndicators) {
    var box = GA.el('div', { 'class': 'progress-summary' });
    box.appendChild(text('h3', '', GA.t('progress.summary.title')));
    var rows = allIndicators.filter(function (i) { return i.change; });
    if (!rows.length) {
      box.appendChild(text('p', 'missing', GA.t('progress.summary.none', { years: 5 })));
      return box;
    }
    var table = GA.el('table', { 'class': 'data-table' });
    table.appendChild(GA.el('caption', { text: GA.t('progress.summary.caption') }));
    table.appendChild(GA.el('thead', {}, [GA.el('tr', {}, ['measure', 'period', 'from', 'to', 'change'].map(function (k) {
      return GA.el('th', { scope: 'col', text: GA.t('progress.col.' + k) });
    }))]));
    var body = GA.el('tbody');
    rows.forEach(function (ind) {
      var c = ind.change;
      var percent = c.percent === null ? '' : ', ' + (c.percent > 0 ? '+' : '') + GA.formatNumber(c.percent, 1) + '%';
      var name = GA.el('th', { scope: 'row' }, [GA.el('a', { href: '#' + idFor('stat', ind.code), text: ind.name })]);
      if (ind.unit) name.appendChild(text('span', 'stat-unit unit-under', ind.unit));
      body.appendChild(GA.el('tr', { 'class': 'trend-' + c.trend }, [
        name,
        GA.el('td', { text: c.from_year + ' – ' + c.to_year }),
        GA.el('td', { text: short(ind, c.from_value) }),
        GA.el('td', { text: short(ind, c.to_value) }),
        GA.el('td', { text: GA.t('trend.' + c.trend) + percent })
      ]));
    });
    table.appendChild(body);
    box.appendChild(GA.scrollTable(table, GA.t('progress.summary.caption')));
    return box;
  }

  // ---- statements from official sources (topics with no loaded statistics) -------------------------
  var FACTS_URL = 'data/sourced-facts.json';
  var KIND_KEY = { peer_reviewed: 'facts.kind.peer_reviewed', official_report: 'facts.kind.official_report', official_page: 'facts.kind.official_page' };

  function validFact(f) {
    return !!f && typeof f.topic === 'string' && typeof f.scope === 'string' && typeof f.statement === 'string' && f.statement !== '' &&
      !!f.source && typeof f.source.url === 'string' && /^https:\/\//.test(f.source.url) && typeof f.source.title === 'string' &&
      typeof f.source.publisher === 'string' && !!KIND_KEY[f.source.kind] && typeof f.period === 'string' && typeof f.read_on === 'string';
  }

  function factItem(f) {
    var item = GA.el('li', { 'class': 'fact' });
    item.appendChild(text('p', 'fact-text', f.statement));
    var meta = GA.el('p', { 'class': 'fact-meta' });
    meta.appendChild(document.createTextNode(GA.t('facts.source') + ' '));
    meta.appendChild(link(f.source.url, f.source.title));
    meta.appendChild(document.createTextNode(', ' + f.source.publisher + ' (' + GA.t(KIND_KEY[f.source.kind]) + '). ' +
      GA.t('facts.period', { period: f.period }) + ' ' + GA.t('facts.read', { date: f.read_on })));
    item.appendChild(meta);
    if (typeof f.note === 'string' && f.note) item.appendChild(text('p', 'fact-meta', GA.t('facts.note') + ' ' + f.note));
    return item;
  }

  function factGroup(box, topic, part, facts, title) {
    if (!facts.length) return;
    var id = 'facts-' + topic + '-' + part;
    box.appendChild(GA.el('h3', { id: id, text: title }));
    var list = GA.el('ul', { 'class': 'fact-list' });
    list.setAttribute('aria-labelledby', id);
    facts.forEach(function (f) { list.appendChild(factItem(f)); });
    box.appendChild(list);
  }

  function fillFacts(country, doc) {
    var all = (doc && Array.isArray(doc.facts) ? doc.facts : []).filter(validFact);
    content.querySelectorAll('.sourced-facts').forEach(function (box) {
      var topic = box.getAttribute('data-topic');
      var own = all.filter(function (f) { return f.topic === topic && f.scope === country.iso3; });
      var world = all.filter(function (f) { return f.topic === topic && f.scope === 'global'; });
      box.textContent = '';
      if (!own.length && !world.length) return;
      box.appendChild(text('p', 'fact-intro', GA.t('facts.intro')));
      factGroup(box, topic, 'country', own, GA.t('facts.title.country', { name: country.name }));
      factGroup(box, topic, 'world', world, GA.t('facts.title.world'));
    });
  }

  function loadFacts(country) {
    if (!content.querySelector('.sourced-facts')) return;
    fetch(FACTS_URL, { headers: { Accept: 'application/json' }, credentials: 'omit' }).then(function (res) {
      if (!res.ok) throw new Error('facts ' + res.status);
      return res.json();
    }).then(function (doc) { fillFacts(country, doc); }, function () {
      content.querySelectorAll('.sourced-facts').forEach(function (box) {
        box.textContent = '';
        box.appendChild(text('p', 'missing', GA.t('facts.error')));
      });
    });
  }

  // Profile topic -> the section of issues.html that explains it.
  var EXPLAINER = { neglected_tropical_disease: 'ntd', rare_disease: 'rare' };

  function renderSection(section, all) {
    var key = section.key;
    var wrapper = GA.el('section', { 'class': 'card profile-section', id: 'sec-' + key, 'aria-labelledby': 'h-' + key });
    wrapper.appendChild(GA.el('h2', { id: 'h-' + key, text: sectionTitle(key) }));
    wrapper.appendChild(text('p', 'section-intro', GA.t('profile.intro.' + key)));
    section.categories_without_data.forEach(function (category) {
      var topic = GA.t('profile.category.' + category);
      var notice = text('p', 'notice', GA.t('profile.nodata.topic', { topic: topic }));
      // Where the site has a sourced explainer for the topic, point to it (it names the official organizations that publish the figures).
      if (EXPLAINER[category]) {
        notice.appendChild(document.createTextNode(' '));
        notice.appendChild(GA.el('a', { href: 'issues.html#' + EXPLAINER[category], text: GA.t('profile.nodata.explainer', { topic: topic }) }));
      }
      wrapper.appendChild(notice);
      // Statements from official sources fill in under the notice once the facts file has loaded (see fillFacts).
      var facts = GA.el('div', { 'class': 'sourced-facts' });
      facts.setAttribute('data-topic', category);
      wrapper.appendChild(facts);
    });
    if (key === 'progress') wrapper.appendChild(progressSummary(all));
    if (!section.indicators.length) {
      if (!section.categories_without_data.length) wrapper.appendChild(text('p', 'missing', GA.t('profile.nosection')));
      return wrapper;
    }
    var grid = GA.el('div', { 'class': 'stat-grid' });
    section.indicators.forEach(function (ind) { grid.appendChild(statCard(ind)); });
    wrapper.appendChild(grid);
    return wrapper;
  }

  function renderOverview(section) {
    var grid = document.getElementById('cards-overview');
    grid.textContent = '';
    section.indicators.forEach(function (ind) { grid.appendChild(statCard(ind)); });
  }

  function renderFacts(p) {
    var c = p.country;
    heading.textContent = c.name;
    document.title = c.name + ' – ' + GA.t('site.name');
    var flag = document.getElementById('country-flag');
    flag.textContent = p.flag;
    flag.hidden = !p.flag;
    setField('fact-official', c.official_name);
    setField('fact-iso2', c.iso2);
    setField('fact-iso3', c.iso3);
    setField('fact-region', p.region ? p.region.value : null);
    setField('fact-income', p.income_group ? p.income_group.value : null);
    document.getElementById('fact-region-note').textContent = p.region ? ' ' + GA.t('country.region.note', { date: p.region.as_of }) : '';
    document.getElementById('fact-income-note').textContent = p.income_group ? ' ' + GA.t('country.income.note', { date: p.income_group.as_of }) : '';
    setField('fact-status', GA.t('country.status.' + c.profile_status));
  }

  function renderBanner(p) {
    var box = document.getElementById('profile-banner');
    box.textContent = '';
    var status = p.country.profile_status;
    var message = null;
    if (p.indicators_with_data === 0 && !p.income_group && !p.region) message = GA.t('profile.banner.not_started');
    else if (status !== 'published') message = GA.t('profile.banner.in_review');
    if (message) box.appendChild(GA.el('div', { 'class': 'alert alert-info', role: 'note' }, [text('p', '', message)]));
  }

  function renderToc(p) {
    var list = document.getElementById('profile-toc');
    list.textContent = '';
    p.sections.forEach(function (section) {
      list.appendChild(GA.el('li', {}, [GA.el('a', { href: '#sec-' + section.key, text: sectionTitle(section.key) })]));
    });
    list.appendChild(GA.el('li', {}, [GA.el('a', { href: '#ways-to-help', text: GA.t('ways.title') })]));
  }

  // ---- Photographs: the approved, credited photographs taken in this country ---------------------
  function safeLink(value) { return typeof value === 'string' && /^https?:\/\//i.test(value) ? value : null; }

  function externalLink(label, href) {
    var a = GA.el('a', { href: href, text: label, target: '_blank', rel: 'noopener noreferrer' });
    a.appendChild(GA.el('span', { 'class': 'visually-hidden', text: ' ' + GA.t('intro.newtab') }));
    return a;
  }

  function photoFigure(photo) {
    var img = GA.el('img', { src: photo.url, alt: photo.alt_text, loading: 'lazy', decoding: 'async' });
    var meta = [];
    if (photo.taken_year) meta.push(GA.t('intro.year', { year: photo.taken_year }));
    meta.push(GA.t('intro.credit', { credit: photo.credit }));
    var links = GA.el('p', { 'class': 'photo-links' });
    var licenseText = GA.t('intro.license', { license: photo.license_name });
    var licenseUrl = safeLink(photo.license_url);
    if (licenseUrl) links.appendChild(externalLink(licenseText, licenseUrl)); else links.appendChild(document.createTextNode(licenseText));
    var sourceUrl = safeLink(photo.source_url);
    if (sourceUrl) {
      links.appendChild(document.createTextNode(' · '));
      links.appendChild(externalLink(GA.t('intro.source'), sourceUrl));
    }
    return GA.el('figure', { 'class': 'country-photo' }, [
      GA.el('div', { 'class': 'photo-frame' }, [img]),
      GA.el('figcaption', {}, [text('p', 'photo-caption', photo.caption), text('p', 'photo-meta', meta.join(' · ')), links])
    ]);
  }

  function loadPhotos(country) {
    var section = document.getElementById('country-photos');
    var host = document.getElementById('photos-list');
    section.hidden = true;
    host.textContent = '';
    var old = document.getElementById('toc-photos');
    if (old) old.parentNode.removeChild(old);
    GA.apiGet('/media/intro').then(function (list) {
      var mine = (Array.isArray(list) ? list : []).filter(function (p) {
        return p && p.country_iso2 === country.iso2 && typeof p.url === 'string' && /^media\/[A-Za-z0-9._-]+$/.test(p.url) && p.alt_text;
      });
      if (!mine.length) return;  // no approved photograph from here yet: the section simply is not shown
      document.getElementById('photos-intro').textContent = GA.t('photos.intro', { country: country.name });
      mine.forEach(function (photo) { host.appendChild(photoFigure(photo)); });
      section.hidden = false;
      var toc = document.getElementById('profile-toc');
      var item = GA.el('li', { id: 'toc-photos' }, [GA.el('a', { href: '#country-photos', text: GA.t('photos.title') })]);
      toc.insertBefore(item, toc.lastChild);  // just before "Ways to Help"
    }, function () { /* photographs are an extra: a failure to load them never gets in the way of the profile */ });
  }

  // ---- Ways to Help: organizations with a documented program in this country ----------------
  var WAYS_LIMIT = 5;

  function directoryLink(iso2, label) {
    return GA.el('p', {}, [GA.el('a', { href: 'help.html?country=' + encodeURIComponent(iso2), text: label })]);
  }

  function loadWays(country) {
    var intro = document.getElementById('ways-intro');
    var host = document.getElementById('ways-list');
    intro.textContent = GA.t('ways.intro', { country: country.name });
    host.textContent = '';
    GA.apiGet('/organizations', { country: country.iso2, limit: WAYS_LIMIT }).then(function (data) {
      host.textContent = '';
      if (!data.items.length) {
        host.appendChild(text('p', 'missing', GA.t('ways.none', { country: country.name })));
        host.appendChild(GA.el('p', {}, [GA.el('a', { href: 'help.html', text: GA.t('ways.all') })]));
        return;
      }
      var ul = GA.el('ul', { 'class': 'ways' });
      data.items.forEach(function (org) {
        var item = GA.el('li');
        item.appendChild(GA.el('a', { href: 'help.html?country=' + encodeURIComponent(country.iso2) + '#org-' + encodeURIComponent(org.slug), text: org.name }));
        item.appendChild(document.createTextNode(' '));
        item.appendChild(text('span', 'badge badge-org badge-org-' + org.status, GA.t('help.status.' + org.status)));
        var programs = GA.el('ul', { 'class': 'plain-list' });
        org.programs.filter(function (pr) { return pr.matches_filter; }).forEach(function (pr) {
          programs.appendChild(text('li', '', pr.name + ' – ' + GA.t('help.issue.' + pr.issue_category)));
        });
        item.appendChild(programs);
        ul.appendChild(item);
      });
      host.appendChild(ul);
      host.appendChild(directoryLink(country.iso2, data.total > WAYS_LIMIT
        ? GA.t('ways.more', { count: data.total, country: country.name }) : GA.t('ways.all')));
    }, function () {
      host.textContent = '';
      host.appendChild(text('p', 'missing', GA.t('ways.error')));
      host.appendChild(directoryLink(country.iso2, GA.t('ways.all')));
    });
  }

  // ---- filters --------------------------------------------------------------------------------
  function applyFilters() {
    var hideMissing = document.getElementById('filter-missing').checked;
    var hideOld = document.getElementById('filter-old').checked;
    var cards = content.querySelectorAll('.stat');
    var shown = 0;
    cards.forEach(function (card) {
      var hide = (hideMissing && card.getAttribute('data-available') === '0') ||
                 (hideOld && card.getAttribute('data-old') === '1');
      card.hidden = hide;
      if (!hide) shown += 1;
    });
    document.getElementById('filter-status').textContent =
      (hideMissing || hideOld) ? GA.t('profile.filter.status', { shown: shown, total: cards.length }) : '';
  }

  function render(p) {
    profile = p;
    var years = p.outdated_after_years;
    renderFacts(p);
    renderBanner(p);
    renderToc(p);
    document.getElementById('filter-old-label').textContent = GA.t('profile.filter.hide_old', { years: years });
    document.getElementById('read-1').textContent = GA.t('profile.read.1', { years: years });
    var all = [];
    p.sections.forEach(function (s) { all = all.concat(s.indicators); });
    var host = document.getElementById('profile-sections');
    host.textContent = '';
    p.sections.forEach(function (section) {
      if (section.key === 'overview') renderOverview(section);
      else host.appendChild(renderSection(section, all));
    });
    var compare = document.getElementById('compare-link');
    compare.textContent = GA.t('profile.compare', { name: p.country.name });
    compare.setAttribute('href', 'compare.html?countries=' + encodeURIComponent(p.country.iso2));
    document.getElementById('filter-missing').checked = false;
    document.getElementById('filter-old').checked = false;
    applyFilters();
    content.hidden = false;
    loadWays(p.country);
    loadPhotos(p.country);
    loadFacts(p.country);
  }

  function load() {
    var code = (new URLSearchParams(window.location.search).get('code') || '').trim();
    errorBox.textContent = '';
    if (!/^[A-Za-z]{2,3}$/.test(code)) {
      fail(GA.t('error.invalidcode'));
      return;
    }
    GA.apiGet('/countries/' + encodeURIComponent(code) + '/profile').then(
      render,
      function (err) {
        if (err && err.status === 404) fail(GA.t('error.notfound', { code: code }));
        else fail(GA.t('error.generic'), load);
      }
    );
  }

  document.getElementById('filter-missing').addEventListener('change', applyFilters);
  document.getElementById('filter-old').addEventListener('change', applyFilters);
  GA.ready.then(load);
})();
