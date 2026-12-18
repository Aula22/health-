// The review queue for moderators and administrators. The server decides who may act; this page only shows the tools.
(function () {
  'use strict';
  var GA = window.GA;
  var F = null;
  var me = null;
  var counter = 0;

  function $(id) { return document.getElementById(id); }
  function uid(prefix) { counter += 1; return prefix + '-' + counter; }
  function say(message) {
    var line = $('mod-status');
    line.textContent = '';
    window.setTimeout(function () { line.textContent = message; }, 30);
  }

  function field(id, labelText, control, hint) {
    var box = GA.el('div', { 'class': 'field' }, [GA.el('label', { 'for': id, text: labelText }), control]);
    if (hint) box.appendChild(GA.el('p', { 'class': 'hint', text: hint }));
    box.appendChild(GA.el('p', { 'class': 'field-error', id: id + '-error', hidden: '' }));
    return box;
  }

  function area(id) { return GA.el('textarea', { id: id, rows: '3', maxlength: '500' }); }

  // One small form: choose, give a reason, send. `send(values)` returns a promise.
  function actionForm(opts) {
    var id = uid(opts.prefix);
    var form = GA.el('form', { 'class': 'inline-form form-card', id: id, novalidate: '' });
    form.appendChild(GA.el('div', { 'class': 'alert form-alert', id: id + '-alert', role: 'alert', tabindex: '-1', hidden: '' }));
    var select = null;
    if (opts.choices) {
      select = GA.el('select', { id: id + '-choice' });
      opts.choices.forEach(function (c) { select.appendChild(F.option(c[0], c[1])); });
      form.appendChild(field(id + '-choice', opts.choiceLabel, select));
    }
    var days = null;
    if (opts.withDays) {
      days = GA.el('input', { id: id + '-days', type: 'number', min: '1', max: '365', inputmode: 'numeric' });
      form.appendChild(field(id + '-days', GA.t('mod.person.days'), days, GA.t('mod.person.days.hint')));
    }
    form.appendChild(field(id + '-reason', opts.reasonLabel, area(id + '-reason')));
    var submit = GA.el('button', { type: 'submit', 'class': 'btn btn-primary', text: opts.submitText });
    form.appendChild(GA.el('p', {}, [submit]));
    form.addEventListener('submit', function (event) {
      event.preventDefault();
      F.clear(form);
      var reason = $(id + '-reason').value.trim();
      if (reason.length < 5) { F.fieldError(id + '-reason', GA.t('err.reason_required')); $(id + '-reason').focus(); return; }
      if (days && select && select.value === 'suspend' && !days.value) { F.fieldError(id + '-days', GA.t('err.required')); days.focus(); return; }
      F.busy(submit, true);
      opts.send({ choice: select ? select.value : null, reason: reason, days: days && days.value ? parseInt(days.value, 10) : null }).then(
        function () { say(opts.doneText); refresh(); },
        function (err) { F.busy(submit, false); F.handleError(form, err); }
      );
    });
    return form;
  }

  // ------------------------------------------------------------------------------- one piece of content
  function contentBlock(kind, id, post, item, extraLines) {
    var box = GA.el('div', { 'class': 'mod-item' });
    var head = GA.el('h3', { text: kind === 'post' ? (item.title || GA.t('mod.content.post')) : GA.t('mod.content.comment') });
    box.appendChild(head);
    var meta = GA.el('p', { 'class': 'post-meta' });
    meta.appendChild(GA.el('span', { 'class': 'badge', text: GA.t(kind === 'post' ? 'mod.content.post' : 'mod.content.comment') }));
    meta.appendChild(document.createTextNode(' ' + GA.t('mod.content.by', { name: F.authorName(item.author) }) + ' · ' + GA.formatDate(item.created_at) + ' · ' + GA.t('modstatus.' + item.status)));
    box.appendChild(meta);
    box.appendChild(GA.el('p', { 'class': 'comment-body', text: item.content == null ? '' : item.content }));
    (extraLines || []).forEach(function (line) { box.appendChild(GA.el('p', { text: line })); });
    box.appendChild(GA.el('p', {}, [GA.el('a', { href: 'discussion.html?id=' + post, text: GA.t('mod.content.open') })]));

    var choices = item.status === 'held' ? ['approve', 'hide', 'remove'] : item.status === 'published' ? ['hide', 'remove'] : ['restore'];
    var d1 = GA.el('details', {});
    d1.appendChild(GA.el('summary', { text: GA.t('discussion.mod.title') }));
    d1.appendChild(actionForm({
      prefix: 'mc', choices: choices.map(function (a) { return [a, GA.t('action.' + a)]; }), choiceLabel: GA.t('mod.person.action'),
      reasonLabel: GA.t('discussion.mod.reason'), submitText: GA.t('discussion.mod.submit'), doneText: GA.t('discussion.mod.done'),
      send: function (v) { return GA.request('POST', '/moderation/content/' + kind + '/' + id + '/action', { action: v.choice, reason: v.reason }); }
    }));
    box.appendChild(d1);

    if (item.author_id) {
      var staffAuthor = item.author && item.author.role;
      var d2 = GA.el('details', {});
      d2.appendChild(GA.el('summary', { text: GA.t('mod.person.title') }));
      var actions = [['warn', GA.t('mod.person.warn')], ['suspend', GA.t('mod.person.suspend')], ['unsuspend', GA.t('mod.person.unsuspend')]];
      if (me.role === 'admin') actions.push(['ban', GA.t('mod.person.ban')], ['unban', GA.t('mod.person.unban')]);
      if (staffAuthor && me.role !== 'admin') {
        d2.appendChild(GA.el('p', { text: GA.errorText({ code: 'cannot_act_on_staff' }) }));
      } else {
        d2.appendChild(actionForm({
          prefix: 'mp', choices: actions, choiceLabel: GA.t('mod.person.action'), withDays: true,
          reasonLabel: GA.t('mod.person.reason'), submitText: GA.t('mod.person.submit'), doneText: GA.t('mod.person.done'),
          send: function (v) { return GA.request('POST', '/moderation/users/' + item.author_id + '/sanction', { action: v.choice, reason: v.reason, days: v.choice === 'suspend' ? v.days : null }); }
        }));
      }
      box.appendChild(d2);
    }
    return box;
  }

  function renderHeld(items) {
    var host = $('mod-held');
    host.textContent = '';
    if (!items.length) { host.appendChild(GA.el('p', { text: GA.t('mod.held.none') })); return; }
    items.forEach(function (row) {
      var flags = row.content.screen_flags || [];
      var why = flags.length ? GA.t('mod.held.why', { flags: F.flagList(flags).join(' ') }) : GA.t('mod.held.why.none');
      host.appendChild(contentBlock(row.content_type, row.content_id, row.post_id, row.content, [why]));
    });
  }

  function renderReported(items) {
    var host = $('mod-reported');
    host.textContent = '';
    if (!items.length) { host.appendChild(GA.el('p', { text: GA.t('mod.reported.none') })); return; }
    items.forEach(function (row) {
      var lines = [row.reports.length === 1 ? GA.t('mod.reported.one') : GA.t('mod.reported.count', { count: row.reports.length })];
      row.reports.forEach(function (r) {
        lines.push(GA.t('mod.report.line', { reason: GA.t('reason.' + r.reason), date: GA.formatDate(r.created_at) }) + (r.details ? ': ' + r.details : ''));
      });
      var block = contentBlock(row.content_type, row.content_id, row.post_id, row.content, lines);
      var d = GA.el('details', {});
      d.appendChild(GA.el('summary', { text: GA.t('mod.report.dismiss') }));
      d.appendChild(actionForm({
        prefix: 'mr', reasonLabel: GA.t('mod.report.note'), submitText: GA.t('mod.report.dismiss'), doneText: GA.t('mod.reported.resolved'),
        send: function (v) {
          // Close each open report one by one; the content itself is left as it is.
          return row.reports.reduce(function (chain, r) {
            return chain.then(function () { return GA.request('POST', '/moderation/reports/' + r.report_id + '/resolve', { outcome: 'dismissed', note: v.reason }); });
          }, Promise.resolve());
        }
      }));
      block.appendChild(d);
      host.appendChild(block);
    });
  }

  function renderAppeals(items) {
    var host = $('mod-appeals');
    host.textContent = '';
    if (!items.length) { host.appendChild(GA.el('p', { text: GA.t('mod.appeals.none') })); return; }
    items.forEach(function (a) {
      var box = GA.el('div', { 'class': 'mod-item' });
      box.appendChild(GA.el('h3', { text: GA.t('mod.appeals.about', { name: a.user ? a.user.display_name : GA.t('common.deleted_user'), action: GA.t('action.' + a.action.action) }) }));
      box.appendChild(GA.el('p', { 'class': 'post-meta', text: GA.formatDate(a.created_at) }));
      box.appendChild(GA.el('p', { 'class': 'comment-body', text: a.message }));
      box.appendChild(GA.el('p', { text: GA.t('mod.appeals.reason', { reason: a.action.reason }) }));
      if (a.decided_by_you && me.role !== 'admin') {
        box.appendChild(GA.el('p', { 'class': 'alert alert-info', text: GA.t('mod.appeals.own') }));
      } else {
        var d = GA.el('details', {});
        d.appendChild(GA.el('summary', { text: GA.t('mod.appeals.decide') }));
        d.appendChild(actionForm({
          prefix: 'ma', choices: [['upheld', GA.t('mod.appeals.upheld')], ['overturned', GA.t('mod.appeals.overturned')]], choiceLabel: GA.t('mod.person.action'),
          reasonLabel: GA.t('mod.appeals.note'), submitText: GA.t('mod.appeals.submit'), doneText: GA.t('discussion.mod.done'),
          send: function (v) { return GA.request('POST', '/moderation/appeals/' + a.appeal_id + '/decide', { decision: v.choice, note: v.reason }); }
        }));
        box.appendChild(d);
      }
      host.appendChild(box);
    });
  }

  function renderTrail(items) {
    var host = $('mod-trail');
    host.textContent = '';
    if (!items.length) { host.appendChild(GA.el('p', { text: GA.t('mod.trail.none') })); return; }
    var list = GA.el('ul', { 'class': 'plain-list' });
    items.forEach(function (r) {
      var who = r.moderator === 'automatic' ? GA.t('mod.trail.automatic') : r.moderator;
      list.appendChild(GA.el('li', { text: GA.t('mod.trail.line', {
        when: GA.formatDate(r.created_at), who: who, action: GA.t('action.' + r.action), target: GA.t('mod.trail.target.' + r.target_type, { id: r.target_id })
      }) + ' — ' + r.reason }));
    });
    host.appendChild(list);
  }

  function refresh() {
    return Promise.all([
      GA.request('GET', '/moderation/queue'), GA.request('GET', '/moderation/appeals'), GA.request('GET', '/moderation/actions')
    ]).then(function (all) {
      renderHeld(all[0].held);
      renderReported(all[0].reported);
      renderAppeals(all[1].items);
      renderTrail(all[2].items);
    }, function (err) { say(GA.errorText(err)); });
  }

  GA.ready.then(function () {
    F = GA.forms;
    GA.getSession().then(function (state) {
      var denied = $('mod-denied');
      if (!state.user) {
        denied.textContent = GA.t('mod.needsignin') + ' ';
        denied.appendChild(GA.el('a', { href: 'login.html?next=moderation.html', text: GA.t('common.signin_link') }));
        denied.hidden = false;
        return;
      }
      if (state.user.role === 'user' || state.user.status !== 'active') { denied.textContent = GA.t('mod.denied'); denied.hidden = false; return; }
      me = state.user;
      $('mod-content').hidden = false;
      refresh();
    });
  });
})();
