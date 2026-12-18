(function () {
  'use strict';
  var GA = window.GA;
  var form = document.getElementById('compare-form');
  var indicatorSelect = document.getElementById('compare-indicator');
  var countriesHost = document.getElementById('compare-countries');
  var statusLine = document.getElementById('compare-status');
  var errorBox = document.getElementById('compare-error');
  var result = document.getElementById('compare-result');
  if (!form || !indicatorSelect || !countriesHost || !statusLine || !errorBox || !result) return;

  var SLOTS = 4;
  var REQUIRED = 2;
  var SECTIONS = ['overview', 'healthcare', 'diseases', 'living', 'education', 'child_labor', 'humanitarian', 'progress'];
  var selects = [];
  var runId = 0;

  function text(tag, className, value) {
    var attrs = { text: value };
    if (className) attrs['class'] = className;
    return GA.el(tag, attrs);
  }

  function option(value, label) {
    return GA.el('option', { value: value, text: label });
  }

  function buildSelects(countries) {
    countriesHost.textContent = '';
    selects = [];
    for (var n = 1; n <= SLOTS; n++) {
      var id = 'compare-country-' + n;
      var optional = n > REQUIRED;
      var select = GA.el('select', { id: id });
      select.appendChild(option('', optional ? GA.t('compare.country.none') : GA.t('compare.country.placeholder')));
      countries.forEach(function (c) { select.appendChild(option(c.iso2, c.name)); });
      var label = GA.el('label', { 'for': id, text: GA.t(optional ? 'compare.country.optional' : 'compare.country', { n: n }) });
      countriesHost.appendChild(GA.el('div', { 'class': 'field' }, [label, select]));
      selects.push(select);
    }
  }

  function buildIndicators(indicators) {
    SECTIONS.forEach(function (section) {
      var inSection = indicators.filter(function (i) { return i.section === section; });
      if (!inSection.length) return;
      var group = GA.el('optgroup', { label: GA.t('profile.section.' + section) });
      inSection.forEach(function (i) {
        group.appendChild(option(i.code, i.unit ? i.name + ' (' + i.unit + ')' : i.name));
      });
      indicatorSelect.appendChild(group);
    });
  }

  function selectedCountries() {
    var seen = {};
    return selects.map(function (s) { return s.value; }).filter(function (v) {
      if (!v || seen[v]) return false;
      seen[v] = true;
      return true;
    });
  }

  function syncUrl(codes, indicator) {
    var url = new URL(window.location.href);
    url.searchParams.set('countries', codes.join(','));
    url.searchParams.set('indicator', indicator);
    window.history.replaceState(null, '', url.toString());
  }

  // ---- result ---------------------------------------------------------------------------------
  function show(data, value) {
    return value === null || value === undefined ? GA.t('compare.unavailable')
      : GA.formatValue(value, data.indicator.unit, data.indicator.decimals);
  }

  function caveatText(data, caveat) {
    var names = {};
    data.countries.forEach(function (c) { names[c.iso2] = c.name; });
    var countries = caveat.countries.map(function (code) { return names[code] || code; }).join(', ');
    switch (caveat.kind) {
      case 'missing_data': return GA.t('caveat.missing_data', { countries: countries });
      case 'different_years':
        return GA.t('caveat.different_years.' + caveat.severity, { years: (caveat.years || []).join(', '), span: caveat.span });
      case 'outdated': return GA.t('caveat.outdated', { years: data.outdated_after_years, countries: countries });
      case 'different_data_types': return GA.t('caveat.different_data_types');
      case 'different_sources': return GA.t('caveat.different_sources');
      case 'sources_disagree': return GA.t('caveat.sources_disagree', { countries: countries });
      default: return caveat.kind;
    }
  }

  function typeLabel(type) {
    return GA.t('stat.type.' + type);
  }

  function resultsTable(data) {
    var table = GA.el('table', { 'class': 'data-table' });
    table.appendChild(GA.el('caption', { text: GA.t('compare.table.caption') }));
    table.appendChild(GA.el('thead', {}, [GA.el('tr', {}, ['country', 'value', 'year', 'type', 'source'].map(function (k) {
      return GA.el('th', { scope: 'col', text: GA.t('compare.col.' + k) });
    }))]));
    var body = GA.el('tbody');
    data.countries.forEach(function (c) {
      var name = GA.el('th', { scope: 'row' }, [GA.el('a', { href: 'country.html?code=' + encodeURIComponent(c.iso2), text: c.name })]);
      if (!c.latest) {
        body.appendChild(GA.el('tr', { 'class': 'row-missing' }, [name,
          GA.el('td', { colspan: '4' }, [text('span', 'missing', GA.t('compare.unavailable'))])]));
        return;
      }
      var p = c.latest.provenance;
      var source = GA.safeUrl(p.dataset_url)
        ? GA.el('a', { href: p.dataset_url, rel: 'noopener noreferrer', text: p.source_name })
        : document.createTextNode(p.source_name);
      var cell = GA.el('td', {}, [source]);
      body.appendChild(GA.el('tr', {}, [
        name,
        GA.el('td', { text: show(data, c.latest.value) }),
        GA.el('td', { text: String(c.latest.year) + (c.latest.outdated ? ' – ' + GA.t('stat.older', { age: c.latest.age_years }) : '') }),
        GA.el('td', { text: typeLabel(c.latest.data_type) }),
        cell
      ]));
    });
    table.appendChild(body);
    return GA.scrollTable(table, GA.t('compare.table.caption'));
  }

  function bars(data) {
    var available = data.countries.filter(function (c) { return c.latest && c.latest.value !== null; });
    var max = Math.max.apply(null, available.map(function (c) { return Math.abs(c.latest.value); }).concat([0]));
    var box = GA.el('figure', { 'class': 'bars-figure' });
    box.appendChild(text('figcaption', 'bars-title', GA.t('compare.bars.title')));
    var list = GA.el('ol', { 'class': 'bars' });
    data.countries.forEach(function (c) {
      var row = GA.el('li', { 'class': 'bar-row' });
      if (!c.latest || c.latest.value === null) {
        row.appendChild(text('span', 'bar-label', c.name));
        row.appendChild(text('span', 'bar-value missing', GA.t('compare.unavailable')));
        list.appendChild(row);
        return;
      }
      row.appendChild(text('span', 'bar-label', c.name + ' (' + c.latest.year + ')'));
      var bar = GA.el('span', { 'class': 'bar' });
      bar.style.width = (max > 0 ? Math.max(1, Math.abs(c.latest.value) / max * 100) : 1) + '%';
      row.appendChild(GA.el('span', { 'class': 'bar-track', 'aria-hidden': 'true' }, [bar]));
      row.appendChild(text('span', 'bar-value', show(data, c.latest.value)));
      list.appendChild(row);
    });
    box.appendChild(list);
    box.appendChild(text('p', 'chart-note', GA.t('compare.bars.caption')));
    return box;
  }

  function commonYear(data) {
    var have = data.countries.filter(function (c) { return c.available; });
    if (have.length < 2) return null;
    var box = GA.el('section', { 'class': 'compare-block' });
    if (data.common_year === null) {
      box.appendChild(text('p', 'notice', GA.t('compare.common.none')));
      return box;
    }
    box.appendChild(text('h3', '', GA.t('compare.common.title', { year: data.common_year })));
    box.appendChild(text('p', '', GA.t('compare.common.text', { year: data.common_year })));
    var list = GA.el('ul', { 'class': 'plain-list' });
    have.forEach(function (c) {
      list.appendChild(text('li', '', c.name + ': ' + show(data, data.common_values[c.iso2])));
    });
    box.appendChild(list);
    return box;
  }

  function render(data) {
    result.textContent = '';
    var heading = GA.el('h2', { id: 'compare-heading', tabindex: '-1', text: data.indicator.name });
    result.appendChild(heading);
    if (data.indicator.unit) result.appendChild(text('p', 'unit-line', data.indicator.unit));

    var caveats = GA.el('section', { 'class': 'compare-block', 'aria-labelledby': 'caveat-title' });
    caveats.appendChild(GA.el('h3', { id: 'caveat-title', text: GA.t('compare.caveats.title') }));
    if (data.caveats.length) {
      var list = GA.el('ul', { 'class': 'caveats' });
      data.caveats.forEach(function (c) {
        list.appendChild(text('li', 'caveat caveat-' + c.severity, caveatText(data, c)));
      });
      caveats.appendChild(list);
    } else {
      caveats.appendChild(text('p', '', GA.t('compare.caveats.none')));
    }
    if (data.comparability_note) caveats.appendChild(text('p', 'notice', GA.t('compare.note') + ': ' + data.comparability_note));
    result.appendChild(caveats);

    result.appendChild(bars(data));
    result.appendChild(resultsTable(data));
    var common = commonYear(data);
    if (common) result.appendChild(common);

    var definition = GA.el('details', { 'class': 'stat-details' });
    definition.appendChild(GA.el('summary', { text: GA.t('compare.definition') }));
    definition.appendChild(text('p', '', data.indicator.definition));
    result.appendChild(definition);
    result.hidden = false;
    return heading;
  }

  function run(codes, indicator) {
    var id = ++runId;
    errorBox.textContent = '';
    statusLine.textContent = GA.t('compare.loading');
    syncUrl(codes, indicator);
    GA.apiGet('/compare', { countries: codes.join(','), indicator: indicator }).then(
      function (data) {
        if (id !== runId) return;
        statusLine.textContent = '';
        render(data).focus();
      },
      function (err) {
        if (id !== runId) return;
        statusLine.textContent = '';
        result.hidden = true;
        GA.showError(errorBox, err && err.status === 404 ? GA.t('compare.error.notfound') : GA.t('error.generic'),
          function () { run(codes, indicator); });
      }
    );
  }

  form.addEventListener('submit', function (event) {
    event.preventDefault();
    errorBox.textContent = '';
    var indicator = indicatorSelect.value;
    var codes = selectedCountries();
    if (!indicator) { GA.showError(errorBox, GA.t('compare.error.indicator')); indicatorSelect.focus(); return; }
    if (codes.length < REQUIRED) { GA.showError(errorBox, GA.t('compare.error.countries')); return; }
    run(codes, indicator);
  });

  GA.ready.then(function () {
    Promise.all([GA.apiGet('/indicators'), GA.apiGet('/countries', { limit: 300 })]).then(function (values) {
      var indicators = values[0], countries = values[1].items;
      buildSelects(countries);
      if (!indicators.length) {
        statusLine.textContent = GA.t('compare.noindicators');
        return;
      }
      buildIndicators(indicators);
      var params = new URLSearchParams(window.location.search);
      var known = {};
      countries.forEach(function (c) { known[c.iso2] = true; });
      var codes = (params.get('countries') || '').split(',').map(function (c) { return c.trim().toUpperCase(); })
        .filter(function (c) { return known[c]; }).slice(0, SLOTS);
      codes.forEach(function (code, index) { selects[index].value = code; });
      var wanted = params.get('indicator') || '';
      if (indicators.some(function (i) { return i.code === wanted; })) indicatorSelect.value = wanted;
      if (codes.length >= REQUIRED && indicatorSelect.value) run(selectedCountries(), indicatorSelect.value);
    }, function () {
      GA.showError(errorBox, GA.t('error.generic'), function () { window.location.reload(); });
    });
  });
})();
