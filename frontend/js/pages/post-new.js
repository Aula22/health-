// Start a discussion. The server checks every rule again; this page only explains and helps.
(function () {
  'use strict';
  var GA = window.GA;
  var F = null;
  var confirmed = false;

  function $(id) { return document.getElementById(id); }

  var FIELDS = {
    title_invalid: 'pn-title', content_invalid: 'pn-content', category_invalid: 'pn-category', country_invalid: 'pn-country'
  };

  function blocked(messageKey, link) {
    var box = $('new-blocked');
    box.textContent = GA.t(messageKey) + ' ';
    if (link) box.appendChild(GA.el('a', { href: link.href, text: GA.t(link.key) }));
    box.hidden = false;
    $('post-form').hidden = true;
  }

  function hideWarning() {
    $('pn-screen').hidden = true;
    $('pn-submit').hidden = false;
    confirmed = false;
  }

  function showWarning(flags) {
    var list = $('pn-screen-list');
    list.textContent = '';
    F.flagList(flags).forEach(function (text) { list.appendChild(GA.el('li', { text: text })); });
    $('pn-submit').hidden = true;
    $('pn-screen').hidden = false;
    $('pn-screen').focus();
  }

  function send(form) {
    F.clear(form);
    var fields = ['pn-title', 'pn-content'];
    for (var i = 0; i < fields.length; i++) {
      if (!$(fields[i]).value.trim()) { F.fieldError(fields[i], GA.t('err.required')); $(fields[i]).focus(); return; }
    }
    var buttons = [$('pn-submit'), $('pn-confirm')];
    buttons.forEach(function (button) { F.busy(button, true); });
    GA.request('POST', '/community/posts', {
      title: $('pn-title').value, content: $('pn-content').value, category: $('pn-category').value,
      country: $('pn-country').value || null, confirm: confirmed
    }).then(
      function (data) {
        buttons.forEach(function (button) { F.busy(button, false); });
        if (data.post.status === 'held') {
          // Held for a moderator: say so plainly instead of sending the person to a page they cannot share.
          form.hidden = true;
          var held = $('new-held');
          held.textContent = GA.t('screen.held') + ' ';
          held.appendChild(GA.el('a', { href: 'discussion.html?id=' + data.post.id, text: GA.t('community.read') }));
          held.hidden = false;
          held.setAttribute('tabindex', '-1');
          held.focus();
        } else {
          window.location.href = 'discussion.html?id=' + data.post.id;
        }
      },
      function (err) {
        buttons.forEach(function (button) { F.busy(button, false); });
        if (err.code === 'needs_confirmation') { confirmed = false; showWarning(err.flags); return; }
        hideWarning();
        F.handleError(form, err, FIELDS);
      }
    );
  }

  GA.ready.then(function () {
    F = GA.forms;
    var form = $('post-form');

    GA.request('GET', '/community/categories').then(function (data) {
      data.categories.forEach(function (name) { $('pn-category').appendChild(F.option(name, GA.t('cat.' + name))); });
    }, function () { /* the server rejects a missing category with a clear message */ });
    F.fillCountries($('pn-country'));

    GA.getSession().then(function (state) {
      var user = state.user;
      if (state.unavailable) { blocked('community.unavailable'); return; }
      if (!user) { blocked('post.new.needsignin', { href: 'login.html?next=discussion-new.html', key: 'common.signin_link' }); return; }
      if (user.status !== 'active') { blocked('post.new.restricted', { href: 'account.html', key: 'nav.account.short' }); return; }
      if (user.needs_verification) { blocked('post.new.needsverify', { href: 'account.html', key: 'nav.account.short' }); return; }
    });

    form.addEventListener('submit', function (event) { event.preventDefault(); confirmed = false; send(form); });
    $('pn-confirm').addEventListener('click', function () { confirmed = true; send(form); });
    $('pn-edit').addEventListener('click', function () { hideWarning(); $('pn-content').focus(); });
    ['pn-title', 'pn-content', 'pn-category', 'pn-country'].forEach(function (id) {
      $(id).addEventListener('input', function () { if (!$('pn-screen').hidden) hideWarning(); });
    });
  });
})();
