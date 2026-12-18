// Sign in, create an account, reset a password, confirm an address. Passwords are only ever sent to this
// site's own API over the page's own connection; nothing is stored in the browser.
(function () {
  'use strict';
  var GA = window.GA;
  var F = null;

  function $(id) { return document.getElementById(id); }

  function requireFields(form, ids) {
    var ok = true;
    ids.forEach(function (id) {
      var input = $(id);
      var empty = input.type === 'checkbox' ? !input.checked : !input.value.trim();
      if (empty) {
        if (ok) input.focus();
        F.fieldError(id, GA.t('err.required'));
        ok = false;
      }
    });
    return ok;
  }

  // The secret in an emailed link sits after the # so it is never sent to a server. Take it, then remove it from the address bar.
  function takeToken() {
    var match = /(?:^#|&)token=([A-Za-z0-9_-]{10,100})/.exec(window.location.hash);
    if (match && window.history && window.history.replaceState) {
      window.history.replaceState(null, '', window.location.pathname + window.location.search);
    }
    return match ? match[1] : null;
  }

  // ------------------------------------------------------------------------------------------ sign in
  function initLogin(form) {
    GA.getSession().then(function (state) { if (state.user) $('login-already').hidden = false; });
    form.addEventListener('submit', function (event) {
      event.preventDefault();
      F.clear(form);
      if (!requireFields(form, ['login-email', 'login-password'])) return;
      var button = form.querySelector('button[type="submit"]');
      F.busy(button, true);
      GA.request('POST', '/auth/login', { email: $('login-email').value.trim(), password: $('login-password').value }).then(
        function (state) {
          GA.setSession(state);
          var next = new URLSearchParams(window.location.search).get('next');
          window.location.href = GA.safeNext(next, 'community.html');
        },
        function (err) { F.busy(button, false); F.handleError(form, err); }
      );
    });
  }

  // ----------------------------------------------------------------------------------------- register
  var REGISTER_FIELDS = {
    email_invalid: 'reg-email', email_taken: 'reg-email',
    display_name_invalid: 'reg-name', display_name_taken: 'reg-name', display_name_reserved: 'reg-name',
    password_too_short: 'reg-password', password_too_long: 'reg-password', password_common: 'reg-password', password_personal: 'reg-password',
    terms_not_accepted: 'reg-terms'
  };

  function initRegister(form) {
    F.richText($('reg-terms-label'), GA.t('auth.register.terms'), {
      terms: GA.el('a', { href: 'terms.html', text: GA.t('auth.register.terms.terms') }),
      guidelines: GA.el('a', { href: 'guidelines.html', text: GA.t('auth.register.terms.guidelines') }),
      privacy: GA.el('a', { href: 'privacy.html', text: GA.t('auth.register.terms.privacy') })
    });
    form.addEventListener('submit', function (event) {
      event.preventDefault();
      F.clear(form);
      if (!requireFields(form, ['reg-email', 'reg-name', 'reg-password', 'reg-terms'])) return;
      var button = form.querySelector('button[type="submit"]');
      F.busy(button, true);
      var email = $('reg-email').value.trim();
      GA.request('POST', '/auth/register', {
        email: email, display_name: $('reg-name').value, password: $('reg-password').value, accept_terms: $('reg-terms').checked
      }).then(
        function (state) {
          GA.setSession(state);
          form.hidden = true;
          $('register-have').hidden = true;
          $('register-done-text').textContent = state.email_enabled
            ? GA.t('auth.register.verify', { email: email }) : GA.t('auth.register.nomail');
          var done = $('register-done');
          done.hidden = false;
          done.querySelector('h2').setAttribute('tabindex', '-1');
          done.querySelector('h2').focus();
        },
        function (err) { F.busy(button, false); F.handleError(form, err, REGISTER_FIELDS); }
      );
    });
  }

  // ------------------------------------------------------------------------------------------- forgot
  function initForgot(form) {
    form.addEventListener('submit', function (event) {
      event.preventDefault();
      F.clear(form);
      if (!requireFields(form, ['forgot-email'])) return;
      var button = form.querySelector('button[type="submit"]');
      F.busy(button, true);
      GA.request('POST', '/auth/forgot-password', { email: $('forgot-email').value.trim() }).then(
        function () {
          F.busy(button, false);
          form.hidden = true;
          $('forgot-sent').hidden = false;
        },
        function (err) { F.busy(button, false); F.handleError(form, err); }
      );
    });
  }

  // -------------------------------------------------------------------------------------------- reset
  function initReset(form) {
    var token = takeToken();
    if (!token) { $('reset-missing').hidden = false; return; }
    form.hidden = false;
    form.addEventListener('submit', function (event) {
      event.preventDefault();
      F.clear(form);
      if (!requireFields(form, ['reset-password'])) return;
      var button = form.querySelector('button[type="submit"]');
      F.busy(button, true);
      GA.request('POST', '/auth/reset-password', { token: token, password: $('reset-password').value }).then(
        function () {
          GA.setSession({ user: null, csrf_token: null, email_enabled: false });
          form.hidden = true;
          $('reset-done').hidden = false;
        },
        function (err) {
          F.busy(button, false);
          F.handleError(form, err, { password_too_short: 'reset-password', password_too_long: 'reset-password', password_common: 'reset-password', password_personal: 'reset-password' });
        }
      );
    });
  }

  // ------------------------------------------------------------------------------------------- verify
  function initVerify(status) {
    var token = takeToken();
    if (!token) { status.textContent = GA.t('auth.verify.missing'); return; }
    GA.request('POST', '/auth/verify-email', { token: token }).then(
      function () {
        status.textContent = GA.t('auth.verify.done');
        $('verify-next').hidden = false;
        GA.getSession(true).then(function (state) { GA.setSession(state); });
      },
      function (err) { status.textContent = GA.errorText(err); status.setAttribute('role', 'alert'); }
    );
  }

  GA.ready.then(function () {
    F = GA.forms;
    if ($('login-form')) initLogin($('login-form'));
    if ($('register-form')) initRegister($('register-form'));
    if ($('forgot-form')) initForgot($('forgot-form'));
    if ($('reset-form')) initReset($('reset-form'));
    if ($('verify-status')) initVerify($('verify-status'));
  });
})();
