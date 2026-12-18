// Ways to Help: the charity directory. Everything shown comes from /api/organizations; text is inserted
// with textContent and links only when they are https (httpsUrl, built on GA.safeUrl). Donation links are always followed
// by the name of the site they open, and the site itself never handles money.
(function () {
  'use strict';

  var form = document.getElementById('directory-filter');
  var fCountry = document.getElementById('f-country');
  var fIssue = document.getElementById('f-issue');
  var fStatus = document.getElementById('f-status');
  var fQ = document.getElementById('f-q');
  var list = document.getElementById('directory-list');
  var statusLine = document.getElementById('directory-status');
  var errorBox = document.getElementById('directory-error');
  var requestId = 0;
  var reportCounter = 0;

  function text(tag, cls, value) {
    var node = GA.el(tag, cls ? { 'class': cls } : {});
    node.textContent = value;
    return node;
  }

  // Charity links must be https, even if the page is ever fed an http address (the server accepts none).
  function httpsUrl(url) {
    var safe = GA.safeUrl(url);
    return safe && /^https:/i.test(safe) ? safe : null;
  }

  function hostOf(url) {
    try { return new URL(url).hostname; } catch (e) { return ''; }
  }

  function link(url, label) {
    var safe = httpsUrl(url);
    if (!safe) return text('span', '', label);
    return GA.el('a', { href: safe, rel: 'noopener noreferrer', text: label });
  }

  function label(prefix, code) {
    var key = prefix + '.' + code;
    var found = GA.t(key);
    return found === key ? code : found;
  }

  function dateText(value) {
    return value; // ISO dates (2026-12-18) are shown as stored: unambiguous in every locale
  }

  // ---- filters --------------------------------------------------------------------------------
  function fillSelect(select, options) {
    var first = select.options[0];
    select.textContent = '';
    select.appendChild(first);
    options.forEach(function (o) { select.appendChild(GA.el('option', { value: o.value, text: o.text })); });
  }

  function populateFilters(meta) {
    fillSelect(fCountry, meta.countries.map(function (c) { return { value: c.iso2, text: c.name + ' (' + c.count + ')' }; }));
    fillSelect(fIssue, meta.issues.map(function (i) { return { value: i.code, text: label('help.issue', i.code) + ' (' + i.count + ')' }; }));
    fillSelect(fStatus, meta.statuses.map(function (s) { return { value: s.code, text: label('help.status', s.code) + ' (' + s.count + ')' }; }));
  }

  function currentFilters() {
    return { country: fCountry.value, issue: fIssue.value, status: fStatus.value, q: fQ.value.trim() };
  }

  // Returns the name of a real topic that no listing covers yet (from a link on the Global Issues page), so the page can say so
  // instead of silently showing everything.
  function applyUrlToForm() {
    var params = new URLSearchParams(window.location.search);
    var unlistedTopic = '';
    [['country', fCountry], ['issue', fIssue], ['status', fStatus]].forEach(function (pair) {
      var value = params.get(pair[0]) || '';
      var known = Array.prototype.some.call(pair[1].options, function (o) { return o.value === value; });
      pair[1].value = known ? value : '';  // a value no listing has is ignored, never sent on
      if (pair[0] === 'issue' && value && !known && /^[a-z_]+$/.test(value) && GA.t('help.issue.' + value) !== 'help.issue.' + value) {
        unlistedTopic = GA.t('help.issue.' + value);
      }
    });
    fQ.value = (params.get('q') || '').slice(0, 80);
    return unlistedTopic;
  }

  function writeUrl(filters) {
    var query = new URLSearchParams();
    Object.keys(filters).forEach(function (k) { if (filters[k]) query.set(k, filters[k]); });
    var qs = query.toString();
    try { window.history.replaceState(null, '', window.location.pathname + (qs ? '?' + qs : '') + window.location.hash); } catch (e) { /* ignore */ }
  }

  // ---- cards ----------------------------------------------------------------------------------
  function statusBadge(status) {
    return text('span', 'badge badge-org badge-org-' + status, label('help.status', status));
  }

  function donationBlock(program) {
    var box = GA.el('div', { 'class': 'donation' });
    var safe = httpsUrl(program.donation_url);
    if (!safe) {
      box.appendChild(text('p', 'hint', GA.t('help.card.nodonate')));
      return box;
    }
    var button = GA.el('a', { 'class': 'btn btn-primary', href: safe, rel: 'noopener noreferrer', text: GA.t('help.card.donate') });
    box.appendChild(button);
    box.appendChild(text('p', 'hint', GA.t('help.card.donate.host', { host: hostOf(safe) })));
    box.appendChild(text('p', '', label('help.donation', program.donation_type)));
    if (program.donation_note) box.appendChild(text('p', 'hint', program.donation_note));
    return box;
  }

  function programBlock(program) {
    var box = GA.el('div', { 'class': 'program' });
    box.appendChild(text('h4', '', program.name));
    var meta = GA.el('p', { 'class': 'stat-badges' });
    meta.appendChild(text('span', 'badge', label('help.issue', program.issue_category)));
    meta.appendChild(text('span', 'badge', label('help.mode', program.operating_mode)));
    box.appendChild(meta);
    box.appendChild(text('p', '', GA.t('help.card.countries') + ': ' + program.countries.map(function (c) { return c.name; }).join(', ')));
    box.appendChild(text('p', '', program.description));
    box.appendChild(GA.el('p', {}, [link(program.source_url, GA.t('help.card.program.page', { date: dateText(program.source_checked_on) }))]));
    box.appendChild(donationBlock(program));
    return box;
  }

  function checksBlock(org) {
    var details = GA.el('details', { 'class': 'org-details' });
    details.appendChild(text('summary', '', GA.t('help.card.checks')));
    if (!org.checks.length) {
      details.appendChild(text('p', '', GA.t('help.card.checks.none')));
      return details;
    }
    var ul = GA.el('ul', { 'class': 'checks' });
    org.checks.forEach(function (c) {
      var item = GA.el('li');
      item.appendChild(text('strong', '', label('help.check', c.check_type)));
      item.appendChild(document.createTextNode(': ' + label('help.outcome', c.outcome) + ', ' + dateText(c.reviewed_on)));
      if (c.evidence_url) {
        item.appendChild(document.createTextNode(' ('));
        item.appendChild(link(c.evidence_url, GA.t('help.card.checks.evidence')));
        item.appendChild(document.createTextNode(')'));
      }
      ul.appendChild(item);
    });
    details.appendChild(ul);
    return details;
  }

  // On the public website (no server) a listing cannot be reported through a form; the page points to the project's public issue page,
  // whose address the build writes into <meta name="ga-issues-url">. Without that address nothing is shown.
  function correctionLink() {
    var meta = document.querySelector('meta[name="ga-issues-url"]');
    var href = meta ? GA.safeUrl(meta.getAttribute('content')) : null;
    var wrap = GA.el('p', { 'class': 'hint correction' });
    if (href) wrap.appendChild(GA.el('a', { href: href, rel: 'noopener noreferrer', text: GA.t('help.fix.link') }));
    return wrap;
  }

  function reportForm(org) {
    reportCounter += 1;
    var n = reportCounter;
    var details = GA.el('details', { 'class': 'org-details report' });
    details.appendChild(text('summary', '', GA.t('help.report.open')));
    var form = GA.el('form', { 'class': 'report-form', novalidate: '' });
    form.appendChild(text('p', 'hint', GA.t('help.report.intro')));

    var typeId = 'rt-' + n, progId = 'rp-' + n, msgId = 'rm-' + n;
    var type = GA.el('select', { id: typeId });
    ['broken_link', 'outdated_information', 'suspected_fraud', 'other'].forEach(function (code) {
      type.appendChild(GA.el('option', { value: code, text: label('help.reporttype', code) }));
    });
    form.appendChild(GA.el('div', { 'class': 'field' }, [GA.el('label', { 'for': typeId, text: GA.t('help.report.type') }), type]));

    var program = GA.el('select', { id: progId });
    program.appendChild(GA.el('option', { value: '', text: GA.t('help.report.program.all') }));
    org.programs.forEach(function (p) { program.appendChild(GA.el('option', { value: String(p.id), text: p.name })); });
    form.appendChild(GA.el('div', { 'class': 'field' }, [GA.el('label', { 'for': progId, text: GA.t('help.report.program') }), program]));

    var message = GA.el('textarea', { id: msgId, rows: '4', maxlength: '1000', required: '' });
    form.appendChild(GA.el('div', { 'class': 'field' }, [GA.el('label', { 'for': msgId, text: GA.t('help.report.message') }), message]));

    // Bot trap: people never see it (off screen, hidden from assistive technology, skipped by Tab).
    var trap = GA.el('input', { type: 'text', name: 'website', tabindex: '-1', autocomplete: 'off' });
    form.appendChild(GA.el('div', { 'class': 'trap', 'aria-hidden': 'true' }, [GA.el('label', { text: GA.t('help.report.trap') }), trap]));

    var send = GA.el('button', { type: 'submit', 'class': 'btn', text: GA.t('help.report.send') });
    var result = GA.el('p', { 'class': 'status-line', role: 'status' });
    form.appendChild(send);
    form.appendChild(result);

    form.addEventListener('submit', function (event) {
      event.preventDefault();
      var value = message.value.trim();
      if (value.length < 10) { result.textContent = GA.t('help.report.short'); message.focus(); return; }
      send.disabled = true;
      send.textContent = GA.t('help.report.sending');
      result.textContent = '';
      var body = { report_type: type.value, message: value };
      if (program.value) body.program_id = parseInt(program.value, 10);
      if (trap.value) body.website = trap.value;
      GA.apiPost('/organizations/' + encodeURIComponent(org.slug) + '/reports', body).then(
        function () {
          result.textContent = GA.t('help.report.thanks');
          message.value = '';
          send.textContent = GA.t('help.report.send');
          send.disabled = false;
        },
        function (err) {
          var status = err && err.status;
          result.textContent = err && err.code === 'static_copy' ? GA.t('err.static_copy') : status === 429 ? GA.t('help.report.toomany') : (status === 422 || status === 413) ? GA.t('help.report.invalid') : GA.t('help.report.failed');
          send.textContent = GA.t('help.report.send');
          send.disabled = false;
        }
      );
    });
    details.appendChild(form);
    return details;
  }

  function card(org) {
    var id = 'org-' + org.slug;
    var article = GA.el('article', { 'class': 'card org', id: id, 'aria-labelledby': id + '-h' });
    article.appendChild(GA.el('h3', { id: id + '-h', text: org.name }));
    var badges = GA.el('p', { 'class': 'stat-badges' });
    badges.appendChild(statusBadge(org.status));
    badges.appendChild(text('span', 'badge', label('help.orgtype', org.org_type)));
    if (org.review_overdue && org.last_reviewed) badges.appendChild(text('span', 'badge badge-old', GA.t('help.card.overdue')));
    article.appendChild(badges);
    article.appendChild(text('p', 'hint', org.last_reviewed ? GA.t('help.card.reviewed', { date: dateText(org.last_reviewed) }) : GA.t('help.card.never_reviewed')));
    if (org.independent_audit_documented) article.appendChild(text('p', 'notice', GA.t('help.card.audit')));

    article.appendChild(GA.el('p', {}, [text('strong', '', GA.t('help.card.website') + ': '), link(org.official_website, hostOf(org.official_website))]));
    article.appendChild(text('p', '', org.mission));
    article.appendChild(GA.el('p', { 'class': 'hint' }, [document.createTextNode(GA.t('help.card.mission.source') + ': '), link(org.mission_source_url, hostOf(org.mission_source_url))]));
    if (org.registration_note) {
      var registration = GA.el('p', { 'class': 'hint' }, [document.createTextNode(GA.t('help.card.registration') + ': ' + org.registration_note + ' ')]);
      if (org.registration_url) registration.appendChild(link(org.registration_url, hostOf(org.registration_url)));
      article.appendChild(registration);
    }
    if (org.transparency_url) {
      var transparency = GA.el('p', { 'class': 'hint' }, [link(org.transparency_url, GA.t('help.card.transparency'))]);
      if (org.transparency_note) transparency.appendChild(document.createTextNode(' – ' + org.transparency_note));
      article.appendChild(transparency);
    }

    var matching = org.programs.filter(function (p) { return p.matches_filter; });
    var others = org.programs.filter(function (p) { return !p.matches_filter; });
    article.appendChild(text('h4', 'org-subhead', GA.t('help.card.programs')));
    matching.forEach(function (p) { article.appendChild(programBlock(p)); });
    if (others.length) {
      var more = GA.el('details', { 'class': 'org-details' });
      more.appendChild(text('summary', '', GA.t('help.card.otherprograms', { count: others.length })));
      others.forEach(function (p) { more.appendChild(programBlock(p)); });
      article.appendChild(more);
    }
    article.appendChild(checksBlock(org));
    article.appendChild(window.GAStatic ? correctionLink() : reportForm(org));
    return article;
  }

  // ---- loading --------------------------------------------------------------------------------
  function countText(n) {
    return n === 1 ? GA.t('help.count.one') : GA.t('help.count.other', { count: n });
  }

  function load(options) {
    var filters = currentFilters();
    writeUrl(filters);
    var mine = ++requestId;
    errorBox.textContent = '';
    statusLine.textContent = '';
    GA.apiGet('/organizations', filters).then(function (data) {
      if (mine !== requestId) return;
      list.textContent = '';
      data.items.forEach(function (org) { list.appendChild(card(org)); });
      var anyFilter = !!(filters.country || filters.issue || filters.status || filters.q);
      var summary = data.total === 0 ? (anyFilter ? GA.t('help.count.none') : GA.t('help.empty')) : countText(data.total);
      var note = options && options.unlistedTopic ? GA.t('help.unlisted.topic', { topic: options.unlistedTopic }) + ' ' : '';
      statusLine.textContent = note + summary;
      if (options && options.scrollToHash) scrollToHash();
    }, function () {
      if (mine !== requestId) return;
      list.textContent = '';
      GA.showError(errorBox, GA.t('help.error'), function () { load(options); });
    });
  }

  function scrollToHash() {
    var id = window.location.hash.slice(1);
    var target = id && /^org-[a-z0-9-]+$/.test(id) ? document.getElementById(id) : null;
    if (target) target.scrollIntoView();
  }

  form.addEventListener('submit', function (event) { event.preventDefault(); load(); });
  [fCountry, fIssue, fStatus].forEach(function (select) { select.addEventListener('change', function () { load(); }); });
  document.getElementById('f-clear').addEventListener('click', function () {
    fCountry.value = ''; fIssue.value = ''; fStatus.value = ''; fQ.value = '';
    load();
    fCountry.focus();
  });

  GA.ready.then(function () {
    GA.apiGet('/organizations/filters').then(function (meta) {
      populateFilters(meta);
      var unlistedTopic = applyUrlToForm();
      load({ scrollToHash: true, unlistedTopic: unlistedTopic });
    }, function () {
      GA.showError(errorBox, GA.t('help.error'), function () { window.location.reload(); });
    });
  });
})();
