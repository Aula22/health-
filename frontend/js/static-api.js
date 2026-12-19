// The read-only copy of the site (for hosts that serve plain files, such as GitHub Pages).
//
// The full site answers questions with a server. A copy made by tools/export_static.py has no server, so the answers it would have given are
// saved as JSON files (api/*.json) and this script gives the page scripts the same answers: it reads the saved file and applies the same
// filters the server applies (name search ignoring case and accents, country / topic / status filters, paging). Nothing here ever sends data
// anywhere. The same filters are tested against the real server (backend/tests/test_static_api.py), so the two cannot drift apart unnoticed.
//
// It is only loaded on pages of an exported copy (the export adds the script tag); the normal site never loads it.
(function (root, factory) {
  'use strict';
  var api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.GAStatic = api.create(api.loadFromSite);
}(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  var PUBLIC_STATUSES = ['verified', 'website_identified', 'under_review'];

  // The same folding the server uses: no accents, no capitals ("Côte d'Ivoire" -> "cote d'ivoire").
  function fold(value) {
    return String(value).normalize('NFKD').replace(/[^\x00-\x7f]/g, '').toLowerCase().trim();
  }

  function failure(status, message) {
    var err = new Error('HTTP ' + status);
    err.status = status;
    err.detail = message;
    return err;
  }

  function wholeNumber(value, fallback, low, high) {
    if (value === undefined || value === null || value === '') return fallback;
    var n = Number(value);
    if (!/^\d+$/.test(String(value)) || n < low || n > high) throw failure(422, 'out of range');
    return n;
  }

  function checkQuery(q, max) {
    if (q !== undefined && q !== null && String(q).length > max) throw failure(422, 'too long');
    return q ? fold(q) : '';
  }

  function countries(all, p) {
    var needle = checkQuery(p.q, 80);
    var limit = wholeNumber(p.limit, 300, 1, 300);
    var offset = wholeNumber(p.offset, 0, 0, Infinity);
    var code = needle.toUpperCase();
    var items = all.items.filter(function (c) {
      return !needle || fold(c.name).indexOf(needle) !== -1 || c.iso2 === code || c.iso3 === code;
    });
    return { total: items.length, items: items.slice(offset, offset + limit) };
  }

  function programMatches(program, country, issue) {
    return (!country || program.countries.some(function (c) { return c.iso2 === country; })) && (!issue || program.issue_category === issue);
  }

  function organizations(all, p) {
    var country = null;
    if (p.country) {
      if (!/^[A-Za-z]{2}$/.test(p.country)) throw failure(422, 'country');
      country = String(p.country).toUpperCase();
    }
    var issue = p.issue || null;       // an unknown topic simply matches nothing here (the server answers 422; the pages never send one)
    var status = p.status || null;
    if (status && PUBLIC_STATUSES.indexOf(status) === -1) throw failure(422, 'status');
    var needle = checkQuery(p.q, 80);
    var limit = wholeNumber(p.limit, 50, 1, 50);
    var offset = wholeNumber(p.offset, 0, 0, Infinity);

    var items = [];
    all.forEach(function (org) {
      if (status && org.status !== status) return;
      if ((country || issue) && !org.programs.some(function (pr) { return programMatches(pr, country, issue); })) return;
      if (needle) {
        var parts = [org.name, org.mission];
        org.programs.forEach(function (pr) {
          parts.push(pr.name);
          pr.countries.forEach(function (c) { parts.push(c.name); });
        });
        if (fold(parts.join(' ')).indexOf(needle) === -1) return;
      }
      var programs = org.programs.map(function (pr) {
        var copy = Object.assign({}, pr);
        copy.matches_filter = programMatches(pr, country, issue);
        return copy;
      });
      programs.sort(function (a, b) {          // matching programs first, then by name (stable)
        if (a.matches_filter !== b.matches_filter) return a.matches_filter ? -1 : 1;
        var x = a.name.toLowerCase(), y = b.name.toLowerCase();
        return x < y ? -1 : x > y ? 1 : 0;
      });
      items.push(Object.assign({}, org, { programs: programs }));
    });
    return { total: items.length, items: items.slice(offset, offset + limit) };
  }

  // ---- comparisons ------------------------------------------------------------------------------------------------------------
  // The server's /compare (backend/app/profile.py, build_comparison) is a few lines of arithmetic over each country's own figures, and every
  // country's saved profile already holds those figures, so the copy can answer it too: the same checks in the same order, the same caveats.
  // backend/tests/test_static_api.py asks the real server and this script the same questions and requires identical answers.
  var MIN_COMPARE = 2, MAX_COMPARE = 5;
  var TEXT_FACTS = ['wb.region', 'wb.income_group'];       // backend/app/indicator_catalog.py: REGION_CODE and INCOME_CODE
  var COMPARABLE_YEAR_GAP = 2;            // the same number as COMPARABLE_YEAR_GAP in backend/app/profile.py (a test compares them)

  function findIndicator(profile, code) {
    for (var s = 0; s < profile.sections.length; s++) {
      var list = profile.sections[s].indicators;
      for (var i = 0; i < list.length; i++) if (list[i].code === code) return list[i];
    }
    return null;
  }

  function unique(values) {
    return values.filter(function (v, i) { return values.indexOf(v) === i; });
  }

  function compareCaveats(have, missing) {
    var caveats = [];
    function add(kind, severity, countries, years, span) {
      caveats.push({ kind: kind, severity: severity, countries: countries, years: years === undefined ? null : years, span: span === undefined ? null : span });
    }
    if (missing.length) add('missing_data', 'warning', missing);
    if (have.length < 2) return { caveats: caveats, year: null, values: {} };
    var iso = have.map(function (h) { return h.iso2; });
    var years = unique(have.map(function (h) { return h.latest.year; })).sort(function (a, b) { return a - b; });
    if (years.length > 1) {
      var span = years[years.length - 1] - years[0];
      add('different_years', span <= COMPARABLE_YEAR_GAP ? 'note' : 'warning', iso, years, span);
    }
    var old = have.filter(function (h) { return h.latest.outdated; }).map(function (h) { return h.iso2; });
    if (old.length) add('outdated', 'warning', old);
    if (unique(have.map(function (h) { return h.latest.data_type; })).length > 1) add('different_data_types', 'note', iso);
    if (unique(have.map(function (h) { return h.latest.provenance.source_name; })).length > 1) add('different_sources', 'warning', iso);
    var disputed = have.filter(function (h) {
      return h.conflicts.some(function (c) { return c.year === h.latest.year; });
    }).map(function (h) { return h.iso2; });
    if (disputed.length) add('sources_disagree', 'warning', disputed);
    var shared = have[0].series.map(function (pt) { return pt.year; }).filter(function (year) {
      return have.every(function (h) { return h.series.some(function (pt) { return pt.year === year; }); });
    });
    var common = null, values = {};
    if (shared.length) {
      common = Math.max.apply(null, shared);
      have.forEach(function (h) {
        values[h.iso2] = h.series.filter(function (pt) { return pt.year === common; })[0].value;
      });
    }
    return { caveats: caveats, year: common, values: values };
  }

  function create(loadJson) {
    var cache = {};
    function load(name) {
      if (!cache[name]) cache[name] = Promise.resolve(loadJson(name)).catch(function (err) { delete cache[name]; throw err; });
      return cache[name];
    }

    function iso2Of(code) {
      if (!/^[A-Za-z]{2,3}$/.test(code)) return Promise.reject(failure(422, 'country code'));
      var upper = code.toUpperCase();
      return load('countries').then(function (all) {
        var found = all.items.filter(function (c) { return upper.length === 2 ? c.iso2 === upper : c.iso3 === upper; })[0];
        if (!found) throw failure(404, 'country');
        return found;
      });
    }

    function compare(p) {
      if (typeof p.countries !== 'string' || p.countries.length < 2 || p.countries.length > 60) return Promise.reject(failure(422, 'countries'));
      if (typeof p.indicator !== 'string' || !/^[A-Za-z0-9._-]{1,80}$/.test(p.indicator)) return Promise.reject(failure(422, 'indicator'));
      var codes = p.countries.split(',').map(function (c) { return c.trim(); });
      if (codes.some(function (c) { return !/^[A-Za-z]{2,3}$/.test(c); })) return Promise.reject(failure(422, 'countries'));
      var found = [];
      // look the countries up one after another, so the first unknown one is the one reported, as on the server
      var lookups = codes.reduce(function (chain, code) {
        return chain.then(function () {
          return iso2Of(code).then(function (c) { if (!found.some(function (f) { return f.iso2 === c.iso2; })) found.push(c); });
        });
      }, Promise.resolve());
      return lookups.then(function () {
        if (found.length < MIN_COMPARE || found.length > MAX_COMPARE) throw failure(422, 'compare 2 to 5 different countries');
        return Promise.all(found.map(function (c) { return load('profiles/' + c.iso2); }));
      }).then(function (profiles) {
        var rows = profiles.map(function (profile) { return { profile: profile, indicator: findIndicator(profile, p.indicator) }; });
        // the region and the income group are stored as text and are shown as facts, not as measures: the server answers 422 for them
        if (!rows[0].indicator) throw failure(TEXT_FACTS.indexOf(p.indicator) !== -1 ? 422 : 404, 'indicator');
        if (rows[0].indicator.value_kind !== 'numeric') throw failure(422, 'Only numeric indicators can be compared');
        var items = rows.map(function (r) {
          var c = r.profile.country, i = r.indicator;
          return { iso2: c.iso2, iso3: c.iso3, name: c.name, available: i.available, latest: i.latest, series: i.series, conflicts: i.conflicts };
        });
        var have = items.filter(function (it) { return it.available; });
        var missing = items.filter(function (it) { return !it.available; }).map(function (it) { return it.iso2; });
        var result = compareCaveats(have, missing);
        var i0 = rows[0].indicator;
        return {
          indicator: { code: i0.code, name: i0.name, unit: i0.unit, decimals: i0.decimals, section: i0.section, category: i0.category,
                       direction: i0.direction, definition: i0.definition, countries_with_data: have.length },
          comparability_note: i0.comparability_note,
          countries: items.map(function (it) { return { iso2: it.iso2, iso3: it.iso3, name: it.name, available: it.available, latest: it.latest, series: it.series }; }),
          caveats: result.caveats, common_year: result.year, common_values: result.values,
          outdated_after_years: rows[0].profile.outdated_after_years
        };
      });
    }

    function get(path, params) {
      var p = params || {};
      var match;
      try {
        if (path === '/countries') return load('countries').then(function (all) { return countries(all, p); });
        if (path === '/organizations') return load('organizations').then(function (all) { return organizations(all, p); });
      } catch (err) { return Promise.reject(err); }
      if (path === '/organizations/filters') return load('organizations/filters');
      if (path === '/compare') return compare(p);
      if (path === '/indicators' || path === '/sources' || path === '/media/intro') return load(path.slice(1));
      // The profile file carries the country's own record: it is what /countries/{code} answers.
      if ((match = /^\/countries\/([^/]+)$/.exec(path))) return iso2Of(match[1]).then(function (c) { return load('profiles/' + c.iso2); }).then(function (profile) { return profile.country; });
      if ((match = /^\/countries\/([^/]+)\/profile$/.exec(path))) {
        return iso2Of(match[1]).then(function (c) { return load('profiles/' + c.iso2); });
      }
      if ((match = /^\/organizations\/([a-z0-9-]+)$/.exec(path))) {      // a suspended listing is not in the copy at all
        return load('organizations').then(function (all) {
          var found = all.filter(function (o) { return o.slug === match[1]; })[0];
          if (!found) throw failure(404, 'organization');
          return found;
        });
      }
      return Promise.reject(failure(404, 'not part of this copy'));
    }

    return { get: get };
  }

  // In the browser: the saved answers sit next to the pages, in api/.
  function loadFromSite(name) {
    return fetch('api/' + name + '.json', { headers: { Accept: 'application/json' } }).then(function (res) {
      if (!res.ok) throw failure(res.status, 'missing file');
      return res.json();
    });
  }

  return { create: create, loadFromSite: loadFromSite, fold: fold };
}));
