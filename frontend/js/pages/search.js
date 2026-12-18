// Site search. Looks only at what this site really has: countries and organizations come from the API,
// measures come from the API's list of measures, and the explainers and topics come from the locale file.
// Every result is written with textContent, and the query is never put into HTML.
(function () {
  'use strict';
  var GA = window.GA;
  var form = document.getElementById('site-search-form');
  var input = document.getElementById('site-search-q');
  var statusLine = document.getElementById('search-status');
  var errorBox = document.getElementById('search-error');
  var results = document.getElementById('search-results');
  if (!form || !input || !statusLine || !errorBox || !results) return;

  var MIN_LENGTH = 2;
  var PER_GROUP = 10;
  // The explainers on issues.html and the topics of the Ways to Help directory (the same codes the API uses).
  var ISSUES = ['uhc', 'ntd', 'rare', 'wash', 'nutrition', 'education', 'labour'];
  var TOPICS = ['maternal_newborn_health', 'child_health', 'essential_medicines_supplies', 'primary_care_clinics',
    'infectious_disease', 'neglected_tropical_disease', 'rare_disease', 'water_sanitation_hygiene',
    'nutrition_food_security', 'education', 'child_protection_labor', 'emergency_humanitarian', 'mental_health'];
  var requestId = 0;

  // Case and accents never matter: "turkiye" finds Türkiye.
  function fold(text) {
    return String(text || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/\s+/g, ' ').trim();
  }

  function matchesAll(haystack, terms) {
    var hay = fold(haystack);
    return terms.every(function (term) { return hay.indexOf(term) !== -1; });
  }

  function firstSentence(text) {
    var match = /^.*?[.!?](\s|$)/.exec(text);
    return (match ? match[0] : text).trim();
  }

  // ---- matches that need no server ---------------------------------------------------------------
  function searchIssues(terms) {
    var found = [];
    ISSUES.forEach(function (id) {
      var base = 'issues.' + id;
      var title = GA.t(base + '.title');
      var body = [GA.t(base + '.what'), GA.t(base + '.measure'), GA.t(base + '.caveat'), GA.t('search.kw.issue.' + id)].join(' ');
      if (!matchesAll(title + ' ' + body, terms)) return;
      found.push({ score: matchesAll(title, terms) ? 2 : 1, href: 'issues.html#' + id, title: title, snippet: firstSentence(GA.t(base + '.what')) });
    });
    return found.sort(function (a, b) { return b.score - a.score; });
  }

  function searchTopics(terms) {
    var found = [];
    TOPICS.forEach(function (code) {
      var title = GA.t('help.issue.' + code);
      if (!matchesAll(title + ' ' + GA.t('search.kw.' + code), terms)) return;
      found.push({ score: matchesAll(title, terms) ? 2 : 1, href: 'help.html?issue=' + encodeURIComponent(code), title: title, snippet: GA.t('search.topic.snippet') });
    });
    return found.sort(function (a, b) { return b.score - a.score; });
  }

  // ---- showing results ---------------------------------------------------------------------------
  function group(id, titleKey, items, total, moreLink) {
    var heading = GA.el('h2', { id: 'sr-' + id, text: GA.t(titleKey, { count: total }) });
    var list = GA.el('ul', { class: 'result-list' });
    items.slice(0, PER_GROUP).forEach(function (item) {
      var entry = GA.el('li');
      entry.appendChild(GA.el('a', { href: item.href, text: item.title }));
      if (item.snippet) entry.appendChild(GA.el('p', { class: 'result-snippet', text: item.snippet }));
      list.appendChild(entry);
    });
    var section = GA.el('section', { 'aria-labelledby': 'sr-' + id, class: 'result-group' }, [heading, list]);
    if (moreLink && total > PER_GROUP) {
      section.appendChild(GA.el('p', {}, [GA.el('a', { href: moreLink.href, text: moreLink.text })]));
    }
    return section;
  }

  function countryItems(data) {
    return data.items.map(function (c) { return { href: 'country.html?code=' + encodeURIComponent(c.iso2), title: c.name }; });
  }

  function orgItems(data) {
    return data.items.map(function (o) {
      return { href: 'help.html?q=' + encodeURIComponent(o.name.slice(0, 80)), title: o.name, snippet: GA.t('search.org.snippet', { status: GA.t('help.status.' + o.status) }) };
    });
  }

  function measureItems(list, terms) {
    return list.filter(function (m) { return matchesAll(m.name + ' ' + (m.unit || ''), terms); }).map(function (m) {
      return { href: 'compare.html?indicator=' + encodeURIComponent(m.code), title: m.unit ? m.name + ' (' + m.unit + ')' : m.name, snippet: GA.t('search.measure.snippet') };
    });
  }

  function render(query, parts) {
    results.textContent = '';
    var total = 0;
    var failed = [];
    function add(id, key, items, count, more) {
      if (items === null) { failed.push(GA.t('search.name.' + id)); return; }
      if (!items.length) return;
      total += count;
      results.appendChild(group(id, key, items, count, more));
    }
    add('countries', 'search.group.countries', parts.countries && countryItems(parts.countries), parts.countries ? parts.countries.total : 0,
      { href: 'explore.html?q=' + encodeURIComponent(query), text: GA.t('search.more.countries', { query: query }) });
    add('issues', 'search.group.issues', parts.issues, parts.issues.length);
    add('topics', 'search.group.topics', parts.topics, parts.topics.length);
    add('measures', 'search.group.measures', parts.measures, parts.measures ? parts.measures.length : 0);
    add('orgs', 'search.group.orgs', parts.orgs && orgItems(parts.orgs), parts.orgs ? parts.orgs.total : 0,
      { href: 'help.html?q=' + encodeURIComponent(query.slice(0, 80)), text: GA.t('search.more.orgs', { query: query }) });

    errorBox.textContent = '';
    if (failed.length) {
      errorBox.appendChild(GA.el('div', { class: 'alert', role: 'alert' }, [GA.el('p', { text: GA.t('search.partial', { groups: failed.join(', ') }) })]));
    }
    if (total === 0 && !failed.length) statusLine.textContent = GA.t('search.none', { query: query });
    else if (total === 1) statusLine.textContent = GA.t('search.count.one', { query: query });
    else if (total === 0) statusLine.textContent = '';
    else statusLine.textContent = GA.t('search.count', { count: total, query: query });
  }

  // A request that fails is reported as "could not be loaded"; it never blocks the other groups.
  function settle(promise) {
    return promise.then(function (value) { return value; }, function () { return null; });
  }

  function run(query) {
    var id = ++requestId;
    errorBox.textContent = '';
    var terms = fold(query).split(' ').filter(Boolean);
    if (!terms.length) {
      results.textContent = '';
      statusLine.textContent = GA.t('search.empty');
      return;
    }
    if (fold(query).length < MIN_LENGTH) {
      results.textContent = '';
      statusLine.textContent = GA.t('search.short');
      return;
    }
    statusLine.textContent = GA.t('search.loading');
    Promise.all([
      settle(GA.apiGet('/countries', { q: query, limit: PER_GROUP })),
      settle(GA.apiGet('/organizations', { q: query.slice(0, 80), limit: PER_GROUP })),
      settle(GA.apiGet('/indicators'))
    ]).then(function (values) {
      if (id !== requestId) return;
      render(query, {
        countries: values[0],
        orgs: values[1],
        measures: values[2] === null ? null : measureItems(values[2], terms),
        issues: searchIssues(terms),
        topics: searchTopics(terms)
      });
    });
  }

  function syncUrl(query) {
    var url = new URL(window.location.href);
    if (query) url.searchParams.set('q', query); else url.searchParams.delete('q');
    try { window.history.pushState(null, '', url.toString()); } catch (e) { /* the page still works */ }
  }

  form.addEventListener('submit', function (event) {
    event.preventDefault();
    var query = input.value.trim().slice(0, 80);
    syncUrl(query);
    run(query);
  });

  GA.ready.then(function () {
    var initial = (new URLSearchParams(window.location.search).get('q') || '').trim().slice(0, 80);
    input.value = initial;
    run(initial);
  });
  window.addEventListener('popstate', function () {
    var again = (new URLSearchParams(window.location.search).get('q') || '').trim().slice(0, 80);
    input.value = again;
    run(again);
  });
})();
