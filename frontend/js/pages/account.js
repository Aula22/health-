// The account page: what the site holds about you, and every way to change, export or delete it.
(function () {
  'use strict';
  var GA = window.GA;
  var F = null;
  var state = null;

  function $(id) { return document.getElementById(id); }

  function fill(user) {
    $('acc-name').textContent = user.display_name;
    $('acc-email').textContent = user.email;
    var badge = $('acc-email-state');
    badge.textContent = GA.t(user.email_verified ? 'account.email.verified' : 'account.email.unverified');
    badge.className = 'badge ' + (user.email_verified ? 'badge-good' : 'badge-warn');
    $('acc-role').textContent = GA.t('role.' + user.role);
    $('acc-status').textContent = GA.t('userstatus.' + user.status);
    $('acc-joined').textContent = GA.formatDate(user.created_at);
    var restricted = !!user.restricted_until;
    $('acc-until-label').hidden = !restricted;
    $('acc-until').hidden = !restricted;
    if (restricted) $('acc-until').textContent = GA.formatDate(user.restricted_until);
    $('acc-resend-row').hidden = !(state.email_enabled && !user.email_verified);
    var staff = user.role === 'moderator' || user.role === 'admin';
    $('acc-staff').hidden = !staff;
    $('acc-staff-mod').hidden = !staff;
    $('acc-staff-admin').hidden = user.role !== 'admin';
  }

  function refresh(next) {
    state = next;
    GA.setSession(next);
    if (next.user) fill(next.user);
  }

  function required(ids) {
    var ok = true;
    ids.forEach(function (id) {
      if (!$(id).value.trim()) {
        if (ok) $(id).focus();
        F.fieldError(id, GA.t('err.required'));
        ok = false;
      }
    });
    return ok;
  }

  function wire(formId, fields, fieldMap, send, done) {
    var form = $(formId);
    form.addEventListener('submit', function (event) {
      event.preventDefault();
      F.clear(form);
      if (!required(fields)) return;
      var button = form.querySelector('button[type="submit"]');
      F.busy(button, true);
      send().then(function (result) {
        F.busy(button, false);
        done(result, form);
      }, function (err) {
        F.busy(button, false);
        F.handleError(form, err, fieldMap);
      });
    });
  }

  function say(message) {
    var line = $('account-status');
    line.textContent = '';
    window.setTimeout(function () { line.textContent = message; }, 30);
  }

  // ------------------------------------------------------------------------------------ notices, appeals
  function renderNotices() {
    var box = $('acc-notices');
    GA.request('GET', '/account/notices').then(function (data) {
      box.textContent = '';
      if (!data.items.length) { box.appendChild(GA.el('p', { text: GA.t('account.notices.none') })); return; }
      data.items.forEach(function (notice) {
        var item = GA.el('div', { 'class': 'mod-item' });
        item.appendChild(GA.el('h3', { text: GA.t('notice.' + notice.action) }));
        item.appendChild(GA.el('p', { 'class': 'post-meta', text: GA.formatDate(notice.created_at) }));
        item.appendChild(GA.el('p', { text: GA.t('account.notices.reason', { reason: notice.reason }) }));
        if (notice.appealed) {
          item.appendChild(GA.el('p', { 'class': 'badge', text: GA.t('account.notices.appealed') }));
        } else if (notice.can_appeal) {
          item.appendChild(appealForm(notice));
        }
        box.appendChild(item);
      });
    }, function (err) { box.textContent = ''; box.appendChild(GA.el('p', { 'class': 'field-error', text: GA.errorText(err) })); });
  }

  function appealForm(notice) {
    var id = 'appeal-' + notice.action_id;
    var details = GA.el('details', {});
    details.appendChild(GA.el('summary', { text: GA.t('account.notices.appeal') }));
    var form = GA.el('form', { 'class': 'form-card', id: id, novalidate: '' });
    form.appendChild(GA.el('div', { 'class': 'alert form-alert', id: id + '-alert', role: 'alert', tabindex: '-1', hidden: '' }));
    var field = GA.el('div', { 'class': 'field' }, [
      GA.el('label', { 'for': id + '-message', text: GA.t('account.notices.message') }),
      GA.el('textarea', { id: id + '-message', rows: '4', maxlength: '1000' }),
      GA.el('p', { 'class': 'field-error', id: id + '-message-error', hidden: '' })
    ]);
    form.appendChild(field);
    var button = GA.el('button', { type: 'submit', 'class': 'btn btn-primary', text: GA.t('account.notices.send') });
    form.appendChild(button);
    form.addEventListener('submit', function (event) {
      event.preventDefault();
      F.clear(form);
      var message = $(id + '-message').value.trim();
      if (message.length < 10) { F.fieldError(id + '-message', GA.t('err.request_invalid')); $(id + '-message').focus(); return; }
      F.busy(button, true);
      GA.request('POST', '/account/appeals', { action_id: notice.action_id, message: message }).then(
        function () { say(GA.t('account.notices.sent')); renderNotices(); },
        function (err) { F.busy(button, false); F.handleError(form, err); }
      );
    });
    details.appendChild(form);
    return details;
  }

  // ---------------------------------------------------------------------------------------------- setup
  function init(next) {
    state = next;
    if (!next.user) { $('account-needsignin').hidden = false; return; }
    $('account-content').hidden = false;
    $('acc-export').setAttribute('href', GA.config.apiBase + '/account/export');
    fill(next.user);
    renderNotices();

    wire('name-form', ['name-new'], { display_name_invalid: 'name-new', display_name_taken: 'name-new', display_name_reserved: 'name-new', no_change: 'name-new' },
      function () { return GA.request('POST', '/account/display-name', { display_name: $('name-new').value }); },
      function (result, form) { refresh(result); form.reset(); say(GA.t('account.name.done')); });

    wire('password-form', ['pw-current', 'pw-new'], {
      wrong_password: 'pw-current', password_too_short: 'pw-new', password_too_long: 'pw-new', password_common: 'pw-new', password_personal: 'pw-new'
    }, function () {
      return GA.request('POST', '/account/password', { current_password: $('pw-current').value, new_password: $('pw-new').value });
    }, function (result, form) { form.reset(); say(GA.t('account.password.done')); });

    wire('email-form', ['em-new', 'em-password'], { email_invalid: 'em-new', email_taken: 'em-new', no_change: 'em-new', wrong_password: 'em-password' },
      function () { return GA.request('POST', '/account/email', { new_email: $('em-new').value.trim(), password: $('em-password').value }); },
      function (result, form) { refresh(result); form.reset(); say(GA.t('account.email.done')); });

    $('acc-resend').addEventListener('click', function () {
      GA.request('POST', '/auth/resend-verification', {}).then(
        function () { $('acc-resend-status').textContent = GA.t('account.resend.done'); },
        function (err) { $('acc-resend-status').textContent = GA.errorText(err); }
      );
    });

    function leave() {
      GA.setSession({ user: null, csrf_token: null, email_enabled: state.email_enabled });
      $('account-content').hidden = true;
      $('account-needsignin').hidden = false;
      say(GA.t('account.signedout'));
    }
    $('acc-signout').addEventListener('click', function () {
      GA.request('POST', '/auth/logout', {}).then(leave, function (err) { say(GA.errorText(err)); });
    });
    $('acc-signout-all').addEventListener('click', function () {
      GA.request('POST', '/account/sign-out-everywhere', {}).then(leave, function (err) { say(GA.errorText(err)); });
    });

    // Deleting needs the password and a second, explicit step (inline, not a browser pop-up).
    var form = $('delete-form');
    var confirmBox = null;
    form.addEventListener('submit', function (event) {
      event.preventDefault();
      F.clear(form);
      if (!required(['del-password'])) return;
      if (confirmBox) { confirmBox.remove(); }
      confirmBox = GA.el('div', { 'class': 'alert', role: 'alert', tabindex: '-1' });
      confirmBox.appendChild(GA.el('p', { text: GA.t('account.delete.confirm') }));
      var yes = GA.el('button', { type: 'button', 'class': 'btn btn-danger', text: GA.t('account.delete.yes') });
      var no = GA.el('button', { type: 'button', 'class': 'btn', text: GA.t('account.delete.no') });
      confirmBox.appendChild(yes);
      confirmBox.appendChild(document.createTextNode(' '));
      confirmBox.appendChild(no);
      form.appendChild(confirmBox);
      confirmBox.focus();
      no.addEventListener('click', function () { confirmBox.remove(); confirmBox = null; $('del-password').focus(); });
      yes.addEventListener('click', function () {
        F.busy(yes, true);
        GA.request('POST', '/account/delete', { password: $('del-password').value, delete_content: $('del-content').checked }).then(
          function () {
            GA.setSession({ user: null, csrf_token: null, email_enabled: state.email_enabled });
            $('account-content').hidden = true;
            say(GA.t('account.delete.done'));
          },
          function (err) { F.busy(yes, false); confirmBox.remove(); confirmBox = null; F.handleError(form, err, { wrong_password: 'del-password' }); }
        );
      });
    });
  }

  GA.ready.then(function () {
    F = GA.forms;
    GA.getSession().then(init);
  });
})();
