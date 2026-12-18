// The "ask about your data" form. It needs no account; a hidden field catches simple bots.
(function () {
  'use strict';
  var GA = window.GA;

  function $(id) { return document.getElementById(id); }

  GA.ready.then(function () {
    var F = GA.forms;
    var form = $('privacy-form');
    ['delete_data', 'access_data', 'correct_data', 'other'].forEach(function (kind) {
      $('pr-kind').appendChild(F.option(kind, GA.t('privacy.request.kind.' + kind)));
    });
    form.addEventListener('submit', function (event) {
      event.preventDefault();
      F.clear(form);
      var ids = ['pr-contact', 'pr-details'];
      for (var i = 0; i < ids.length; i++) {
        if (!$(ids[i]).value.trim()) { F.fieldError(ids[i], GA.t('err.required')); $(ids[i]).focus(); return; }
      }
      if ($('pr-details').value.trim().length < 10) { F.fieldError('pr-details', GA.t('err.request_invalid')); $('pr-details').focus(); return; }
      var button = form.querySelector('button[type="submit"]');
      F.busy(button, true);
      GA.request('POST', '/privacy-requests', {
        kind: $('pr-kind').value, contact: $('pr-contact').value.trim(), details: $('pr-details').value.trim(), website: $('pr-website').value
      }).then(function () {
        form.hidden = true;
        var done = $('privacy-done');
        done.hidden = false;
        done.setAttribute('tabindex', '-1');
        done.focus();
      }, function (err) { F.busy(button, false); F.handleError(form, err, { request_invalid: 'pr-details' }); });
    });
  });
})();
