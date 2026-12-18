// The administrator dashboard. The server only answers administrators; this page just shows what it is given.
(function () {
  'use strict';
  var GA = window.GA;
  var F = null;
  var counter = 0;

  function $(id) { return document.getElementById(id); }
  function uid(prefix) { counter += 1; return prefix + '-' + counter; }
  function say(message) {
    var line = $('admin-status');
    line.textContent = '';
    window.setTimeout(function () { line.textContent = message; }, 30);
  }
  function enumText(value) { return GA.t('admin.enum.' + value); }
  function errorMessage(err) { return GA.errorText(err) + (err && err.detailText ? ' ' + err.detailText : ''); }

  function field(id, labelText, control, hint) {
    var box = GA.el('div', { 'class': 'field' }, [GA.el('label', { 'for': id, text: labelText }), control]);
    if (hint) box.appendChild(GA.el('p', { 'class': 'hint', text: hint }));
    box.appendChild(GA.el('p', { 'class': 'field-error', id: id + '-error', hidden: '' }));
    return box;
  }
  function select(id, values, label) {
    var node = GA.el('select', { id: id });
    values.forEach(function (v) { node.appendChild(F.option(v[0], v[1])); });
    return node;
  }
  function input(id, type, max) { return GA.el('input', { id: id, type: type, maxlength: String(max || 200), autocomplete: 'off' }); }
  function area(id, max) { return GA.el('textarea', { id: id, rows: '3', maxlength: String(max || 1000) }); }

  function formShell(prefix) {
    var id = uid(prefix);
    var form = GA.el('form', { 'class': 'inline-form form-card', id: id, novalidate: '' });
    form.appendChild(GA.el('div', { 'class': 'alert form-alert', id: id + '-alert', role: 'alert', tabindex: '-1', hidden: '' }));
    return form;
  }

  // Sends a form's values; shows the server's reason (including a charity rule's own wording) when refused.
  function submitting(form, run, doneText, after) {
    form.addEventListener('submit', function (event) {
      event.preventDefault();
      F.clear(form);
      var button = form.querySelector('button[type="submit"]');
      F.busy(button, true);
      run().then(function () { F.busy(button, false); say(doneText); if (after) after(); }, function (err) {
        F.busy(button, false);
        var box = $(form.id + '-alert');
        box.textContent = errorMessage(err);
        box.hidden = false;
        box.focus();
      });
    });
  }

  function table(title, headers, rows) {
    var head = GA.el('tr', {}, headers.map(function (h) { return GA.el('th', { scope: 'col', text: h }); }));
    var body = GA.el('tbody', {}, rows.map(function (row) {
      return GA.el('tr', {}, row.map(function (cell) { return typeof cell === 'object' && cell && cell.nodeType ? GA.el('td', {}, [cell]) : GA.el('td', { text: cell == null ? '' : String(cell) }); }));
    }));
    var node = GA.el('table', { 'class': 'data-table' }, [GA.el('caption', { text: title }), GA.el('thead', {}, [head]), body]);
    return GA.scrollTable(node, title);
  }

  function failed(host, retry) {
    return function (err) { GA.showError(host, errorMessage(err) || GA.t('admin.error'), retry); };
  }

  // ---------------------------------------------------------------------------------------------- overview
  function counters(title, entries) {
    var wrap = GA.el('div', {}, [GA.el('h3', { text: title })]);
    var grid = GA.el('div', { 'class': 'kv-grid' });
    entries.forEach(function (e) {
      grid.appendChild(GA.el('div', { 'class': 'kv' }, [GA.el('span', { 'class': 'kv-n', text: String(e[1]) }), GA.el('span', { 'class': 'kv-l', text: e[0] })]));
    });
    wrap.appendChild(grid);
    return wrap;
  }

  function loadOverview() {
    var host = $('adm-overview-body');
    return GA.request('GET', '/admin/overview').then(function (o) {
      host.textContent = '';
      host.appendChild(counters(GA.t('admin.overview.users'), [
        [GA.t('admin.overview.users.total'), o.users.total], [GA.t('admin.overview.users.moderators'), o.users.moderators],
        [GA.t('admin.overview.users.admins'), o.users.admins], [GA.t('admin.overview.users.restricted'), o.users.suspended_or_banned]]));
      host.appendChild(counters(GA.t('admin.overview.community'), [
        [GA.t('admin.overview.community.posts'), o.community.posts_published], [GA.t('admin.overview.community.held'), o.community.held_for_review],
        [GA.t('admin.overview.community.reports'), o.community.open_reports], [GA.t('admin.overview.community.appeals'), o.community.open_appeals]]));
      host.appendChild(counters(GA.t('admin.overview.directory'), [
        [GA.t('admin.overview.directory.orgs'), o.directory.organizations], [GA.t('admin.overview.directory.verified'), o.directory.verified],
        [GA.t('admin.overview.directory.reports'), o.directory.open_listing_reports]]));
      host.appendChild(counters(GA.t('admin.overview.other'), [
        [GA.t('admin.overview.privacy'), o.privacy_requests_open], [GA.t('admin.overview.statistics'), o.statistics_loaded]]));
    }, failed(host, loadOverview));
  }

  // ------------------------------------------------------------------------------------------------ users
  var usersShown = 50;

  function loadUsers() {
    var host = $('adm-users-body');
    if (!$('adm-users-filter')) buildUserFilter(host);
    var list = $('adm-users-list');
    return GA.request('GET', '/admin/users', null, {
      q: $('au-q').value.trim(), role: $('au-role').value, status: $('au-status').value, limit: usersShown
    }).then(function (data) {
      list.textContent = '';
      if (!data.items.length) { list.appendChild(GA.el('p', { text: GA.t('admin.users.none') })); return; }
      var rows = data.items.map(function (u) {
        var view = GA.el('button', { type: 'button', 'class': 'btn', text: GA.t('admin.users.view'), 'aria-label': GA.t('admin.users.view') + ': ' + u.display_name });
        view.addEventListener('click', function () { showUser(u.user_id); });
        return [u.user_id, u.display_name, u.email, GA.t('role.' + u.role), GA.t('userstatus.' + u.status), GA.formatDate(u.created_at), view];
      });
      list.appendChild(table(GA.t('admin.users.title'), [GA.t('admin.users.col.id'), GA.t('admin.users.col.name'), GA.t('admin.users.col.email'),
        GA.t('admin.users.col.role'), GA.t('admin.users.col.status'), GA.t('admin.users.col.joined'), ''], rows));
      list.appendChild(GA.el('p', { 'class': 'hint', text: GA.t('admin.users.count', { shown: data.items.length, total: data.total }) }));
      if (data.total > data.items.length) {
        var more = GA.el('button', { type: 'button', 'class': 'btn', text: GA.t('admin.users.more') });
        more.addEventListener('click', function () { usersShown += 50; loadUsers(); });
        list.appendChild(more);
      }
    }, failed(list, loadUsers));
  }

  function buildUserFilter(host) {
    host.textContent = '';
    var form = GA.el('form', { 'class': 'admin-row', id: 'adm-users-filter', novalidate: '' });
    form.appendChild(field('au-q', GA.t('admin.users.search'), input('au-q', 'search', 40)));
    form.appendChild(field('au-role', GA.t('admin.users.role'), select('au-role', [['', GA.t('admin.users.role.any')]].concat(['user', 'moderator', 'admin'].map(function (r) { return [r, GA.t('role.' + r)]; })))));
    form.appendChild(field('au-status', GA.t('admin.users.status'), select('au-status', [['', GA.t('admin.users.status.any')]].concat(['active', 'suspended', 'banned', 'deleted'].map(function (r) { return [r, GA.t('userstatus.' + r)]; })))));
    form.appendChild(GA.el('button', { type: 'submit', 'class': 'btn btn-primary', text: GA.t('admin.users.find') }));
    form.addEventListener('submit', function (event) { event.preventDefault(); usersShown = 50; loadUsers(); });
    host.appendChild(form);
    host.appendChild(GA.el('div', { id: 'adm-users-list' }));
    host.appendChild(GA.el('div', { id: 'adm-users-detail', tabindex: '-1' }));
  }

  function showUser(userId) {
    var box = $('adm-users-detail');
    GA.request('GET', '/admin/users/' + userId).then(function (u) {
      box.textContent = '';
      box.appendChild(GA.el('h3', { text: GA.t('admin.users.detail', { id: u.user_id, name: u.display_name }) }));
      box.appendChild(GA.el('p', { text: GA.t('admin.users.detail.email', { email: u.email }) }));
      box.appendChild(GA.el('p', { text: GA.t('admin.users.detail.counts', { posts: u.posts, comments: u.comments }) }));
      box.appendChild(GA.el('p', { 'class': 'hint', text: GA.t('admin.users.detail.logged') }));
      box.appendChild(GA.el('h4', { text: GA.t('admin.users.detail.actions') }));
      if (!u.actions.length) box.appendChild(GA.el('p', { text: GA.t('admin.users.detail.none') }));
      else {
        var list = GA.el('ul', { 'class': 'plain-list' });
        u.actions.forEach(function (a) { list.appendChild(GA.el('li', { text: GA.formatDate(a.created_at) + ' — ' + GA.t('action.' + a.action) + ': ' + a.reason })); });
        box.appendChild(list);
      }
      var form = formShell('role');
      form.appendChild(field(form.id + '-role', GA.t('admin.users.role.new'), select(form.id + '-role', ['user', 'moderator', 'admin'].map(function (r) { return [r, GA.t('role.' + r)]; }))));
      form.appendChild(field(form.id + '-reason', GA.t('admin.users.role.reason'), area(form.id + '-reason', 500)));
      form.appendChild(GA.el('button', { type: 'submit', 'class': 'btn btn-primary', text: GA.t('admin.users.role.submit') }));
      submitting(form, function () {
        var reason = $(form.id + '-reason').value.trim();
        if (reason.length < 5) return Promise.reject({ code: 'reason_required' });
        return GA.request('POST', '/admin/users/' + userId + '/role', { role: $(form.id + '-role').value, reason: reason });
      }, GA.t('admin.users.role.done'), function () { loadUsers(); loadOverview(); showUser(userId); });
      box.appendChild(form);
      box.focus();
      loadAudit(); // looking at a full address is itself recorded, so the log is refreshed
    }, function (err) { say(errorMessage(err)); });
  }

  // ---------------------------------------------------------------------------------------- organizations
  function loadOrgs() {
    var host = $('adm-orgs-body');
    return GA.request('GET', '/admin/organizations').then(function (data) {
      host.textContent = '';
      if (!data.items.length) { host.appendChild(GA.el('p', { text: GA.t('admin.orgs.none') })); return; }
      host.appendChild(table(GA.t('admin.orgs.title'), [GA.t('admin.orgs.col.name'), GA.t('admin.orgs.col.status'), GA.t('admin.orgs.col.reviewed'), GA.t('admin.orgs.col.missing')],
        data.items.map(function (o) {
          return [o.name, enumText(o.status === 'unreviewed' ? 'under_review' : o.status),
            (o.last_reviewed ? GA.formatDate(o.last_reviewed) : GA.t('admin.orgs.never')) + (o.review_overdue ? ' (' + GA.t('admin.orgs.overdue') + ')' : ''),
            (o.missing_for_verification || []).join('; ')];
        })));
      var slugs = data.items.map(function (o) { return [o.slug, o.name]; });

      var check = formShell('check');
      check.appendChild(GA.el('h3', { text: GA.t('admin.orgs.check.title') }));
      check.appendChild(field(check.id + '-slug', GA.t('admin.orgs.check.slug'), select(check.id + '-slug', slugs)));
      check.appendChild(field(check.id + '-type', GA.t('admin.orgs.check.type'), select(check.id + '-type',
        ['legal_identity', 'official_website', 'published_mission', 'documented_activities', 'country_relationship', 'financial_transparency', 'donation_destination', 'independent_audit'].map(function (c) { return [c, enumText(c)]; }))));
      check.appendChild(field(check.id + '-outcome', GA.t('admin.orgs.check.outcome'), select(check.id + '-outcome', ['passed', 'failed', 'not_applicable', 'unclear'].map(function (c) { return [c, enumText(c)]; }))));
      check.appendChild(field(check.id + '-evidence', GA.t('admin.orgs.check.evidence'), input(check.id + '-evidence', 'url', 500)));
      check.appendChild(field(check.id + '-note', GA.t('admin.orgs.check.note'), area(check.id + '-note', 1000)));
      check.appendChild(GA.el('button', { type: 'submit', 'class': 'btn btn-primary', text: GA.t('admin.orgs.check.submit') }));
      submitting(check, function () {
        return GA.request('POST', '/admin/organizations/' + $(check.id + '-slug').value + '/checks', {
          check_type: $(check.id + '-type').value, outcome: $(check.id + '-outcome').value,
          evidence_url: $(check.id + '-evidence').value.trim() || null, note: $(check.id + '-note').value.trim() || null });
      }, GA.t('admin.orgs.check.done'), loadOrgs);
      host.appendChild(check);

      var status = formShell('orgstatus');
      status.appendChild(GA.el('h3', { text: GA.t('admin.orgs.status.title') }));
      status.appendChild(field(status.id + '-slug', GA.t('admin.orgs.check.slug'), select(status.id + '-slug', slugs)));
      status.appendChild(field(status.id + '-status', GA.t('admin.orgs.status.new'), select(status.id + '-status',
        ['website_identified', 'under_review', 'verified', 'suspended'].map(function (c) { return [c, enumText(c)]; }))));
      status.appendChild(field(status.id + '-note', GA.t('admin.orgs.status.note'), area(status.id + '-note', 1000)));
      status.appendChild(GA.el('button', { type: 'submit', 'class': 'btn btn-primary', text: GA.t('admin.orgs.status.submit') }));
      submitting(status, function () {
        return GA.request('POST', '/admin/organizations/' + $(status.id + '-slug').value + '/status', {
          status: $(status.id + '-status').value, note: $(status.id + '-note').value.trim() || null });
      }, GA.t('admin.orgs.status.done'), function () { loadOrgs(); loadOverview(); loadReview(); });
      host.appendChild(status);
    }, failed(host, loadOrgs));
  }

  // ------------------------------------------------------------------------------------- listing reports
  function loadReports() {
    var host = $('adm-reports-body');
    return GA.request('GET', '/admin/listing-reports').then(function (data) {
      host.textContent = '';
      if (!data.items.length) { host.appendChild(GA.el('p', { text: GA.t('admin.reports.none') })); return; }
      data.items.forEach(function (r) {
        var box = GA.el('div', { 'class': 'mod-item' });
        box.appendChild(GA.el('h3', { text: GA.t('admin.reports.line', { type: enumText(r.type), message: r.message || '' }) }));
        box.appendChild(GA.el('p', { 'class': 'post-meta', text: GA.t('admin.reports.status') + ': ' + enumText(r.status) + ' · ' + GA.formatDate(r.created_at) }));
        if (r.resolution_note) box.appendChild(GA.el('p', { text: r.resolution_note }));
        if (r.status === 'new' || r.status === 'in_review') {
          var form = formShell('lr');
          form.appendChild(field(form.id + '-status', GA.t('admin.privacy.mark'), select(form.id + '-status', ['in_review', 'resolved', 'dismissed'].map(function (c) { return [c, enumText(c)]; }))));
          form.appendChild(field(form.id + '-note', GA.t('admin.reports.note'), area(form.id + '-note', 1000)));
          form.appendChild(GA.el('button', { type: 'submit', 'class': 'btn btn-primary', text: GA.t('admin.privacy.submit') }));
          submitting(form, function () {
            return GA.request('POST', '/admin/listing-reports/' + r.report_id, { status: $(form.id + '-status').value, note: $(form.id + '-note').value.trim() || null });
          }, GA.t('admin.reports.done'), function () { loadReports(); loadOverview(); loadReview(); });
          box.appendChild(form);
        }
        host.appendChild(box);
      });
    }, failed(host, loadReports));
  }

  // -------------------------------------------------------------------------------------- privacy requests
  function loadPrivacy() {
    var host = $('adm-privacy-body');
    return GA.request('GET', '/admin/privacy-requests').then(function (data) {
      host.textContent = '';
      if (!data.items.length) { host.appendChild(GA.el('p', { text: GA.t('admin.privacy.none') })); return; }
      data.items.forEach(function (r) {
        var box = GA.el('div', { 'class': 'mod-item' });
        box.appendChild(GA.el('h3', { text: GA.t('privacy.request.kind.' + r.kind) + ' · ' + enumText(r.status) }));
        box.appendChild(GA.el('p', { 'class': 'post-meta', text: GA.formatDate(r.created_at) }));
        box.appendChild(GA.el('p', { text: GA.t('admin.privacy.contact', { contact: r.contact }) }));
        box.appendChild(GA.el('p', { 'class': 'comment-body', text: r.details }));
        if (r.status === 'new' || r.status === 'in_progress') {
          var form = formShell('pr');
          form.appendChild(field(form.id + '-status', GA.t('admin.privacy.mark'), select(form.id + '-status', [
            ['in_progress', GA.t('admin.privacy.in_progress')], ['done', GA.t('admin.privacy.done')], ['declined', GA.t('admin.privacy.declined')]])));
          form.appendChild(GA.el('button', { type: 'submit', 'class': 'btn btn-primary', text: GA.t('admin.privacy.submit') }));
          submitting(form, function () { return GA.request('POST', '/admin/privacy-requests/' + r.request_id, { status: $(form.id + '-status').value }); },
            GA.t('admin.privacy.updated'), function () { loadPrivacy(); loadOverview(); loadAudit(); });
          box.appendChild(form);
        }
        host.appendChild(box);
      });
    }, failed(host, loadPrivacy));
  }

  // ------------------------------------------------------------------------------------------------ audit
  function loadAudit() {
    var host = $('adm-audit-body');
    return GA.request('GET', '/admin/audit').then(function (data) {
      host.textContent = '';
      if (!data.audit.length) { host.appendChild(GA.el('p', { text: GA.t('admin.audit.none') })); return; }
      host.appendChild(table(GA.t('admin.audit.title'), [GA.t('admin.audit.col.when'), GA.t('admin.audit.col.who'), GA.t('admin.audit.col.what'), GA.t('admin.audit.col.detail')],
        data.audit.map(function (a) { return [GA.formatDate(a.created_at), a.actor, a.action + ' ' + a.target_type + ' #' + a.target_id, a.detail || '']; })));
    }, failed(host, loadAudit));
  }

  // ------------------------------------------------------------------------------------------ data review
  function reviewList(title, lines) {
    var box = GA.el('div', {}, [GA.el('h3', { text: title })]);
    if (!lines.length) { box.appendChild(GA.el('p', { text: GA.t('admin.review.empty') })); return box; }
    box.appendChild(GA.el('p', { 'class': 'hint', text: GA.t('admin.review.count', { count: lines.length }) }));
    var list = GA.el('ul', { 'class': 'plain-list' });
    lines.forEach(function (line) { list.appendChild(GA.el('li', { text: line })); });
    box.appendChild(list);
    return box;
  }

  function loadReview() {
    var host = $('adm-review-body');
    return GA.request('GET', '/admin/data-review').then(function (r) {
      host.textContent = '';
      host.appendChild(reviewList(GA.t('admin.review.outdated'), r.outdated_statistics.map(function (x) { return GA.t('admin.review.line.outdated', { country: x.country, indicator: x.indicator, year: x.latest_year }); })));
      host.appendChild(reviewList(GA.t('admin.review.conflicts'), r.conflicting_figures.map(function (x) {
        return GA.t('admin.review.line.conflict', { country: x.country_id, indicator: x.indicator_id, year: x.year, low: x.lowest, high: x.highest }); })));
      host.appendChild(reviewList(GA.t('admin.review.nolicense'), r.approved_sources_without_license_summary.map(function (x) { return x.name; })));
      host.appendChild(reviewList(GA.t('admin.review.unapproved'), r.statistics_from_unapproved_sources ? [String(r.statistics_from_unapproved_sources)] : []));
      host.appendChild(reviewList(GA.t('admin.review.overdue'), r.organizations_review_overdue.map(function (x) { return GA.t('admin.review.line.org', { name: x.name, status: enumText(x.status) }); })));
      host.appendChild(reviewList(GA.t('admin.review.unreviewed'), r.organizations_unreviewed.map(function (x) { return x.name; })));
      host.appendChild(reviewList(GA.t('admin.review.suspended'), r.suspended_organizations.map(function (x) { return x.name + (x.reason ? ': ' + x.reason : ''); })));
      host.appendChild(reviewList(GA.t('admin.review.reports'), Object.keys(r.open_listing_reports).map(function (t) { return enumText(t) + ': ' + r.open_listing_reports[t]; })));
      host.appendChild(GA.el('p', { 'class': 'hint', text: GA.t('admin.review.note') }));
    }, failed(host, loadReview));
  }

  // ----------------------------------------------------------------------------------------------- health
  function loadHealth() {
    var host = $('adm-health-body');
    return GA.request('GET', '/admin/health').then(function (h) {
      host.textContent = '';
      var yesNo = function (v) { return GA.t(v ? 'admin.health.yes' : 'admin.health.no'); };
      var list = GA.el('dl', { 'class': 'kv-grid' });
      [[GA.t('admin.health.database'), h.database], [GA.t('admin.health.dialect'), h.dialect], [GA.t('admin.health.environment'), h.environment],
        [GA.t('admin.health.email'), yesNo(h.email_sending_configured)], [GA.t('admin.health.cookies'), yesNo(h.secure_cookies)],
        [GA.t('admin.health.time'), h.server_time_utc]].forEach(function (pair) {
        list.appendChild(GA.el('div', { 'class': 'kv' }, [GA.el('dt', { 'class': 'kv-l', text: pair[0] }), GA.el('dd', { 'class': 'kv-n', text: pair[1] })]));
      });
      host.appendChild(list);
    }, failed(host, loadHealth));
  }

  GA.ready.then(function () {
    F = GA.forms;
    GA.getSession().then(function (state) {
      var denied = $('admin-denied');
      if (!state.user) {
        denied.textContent = GA.t('admin.needsignin') + ' ';
        denied.appendChild(GA.el('a', { href: 'login.html?next=admin.html', text: GA.t('common.signin_link') }));
        denied.hidden = false;
        return;
      }
      if (state.user.role !== 'admin' || state.user.status !== 'active') { denied.textContent = GA.t('admin.denied'); denied.hidden = false; return; }
      $('admin-content').hidden = false;
      loadOverview(); loadUsers(); loadOrgs(); loadReports(); loadPrivacy(); loadAudit(); loadReview(); loadHealth();
    });
  });
})();
