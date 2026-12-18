(function () {
  'use strict';
  var GA = window.GA;
  var heading = document.getElementById('country-name');
  var content = document.getElementById('country-content');
  var errorBox = document.getElementById('country-error');
  if (!heading || !content || !errorBox) return;

  function setField(id, value) {
    var target = document.getElementById(id);
    target.textContent = '';
    if (value) {
      target.textContent = value;
    } else {
      target.appendChild(GA.el('span', { class: 'missing', text: GA.t('country.unavailable') }));
    }
  }

  function fail(message, retry) {
    content.hidden = true;
    GA.showError(errorBox, message, retry);
  }

  function load() {
    var code = (new URLSearchParams(window.location.search).get('code') || '').trim();
    errorBox.textContent = '';
    if (!/^[A-Za-z]{2,3}$/.test(code)) {
      fail(GA.t('error.invalidcode'));
      return;
    }
    GA.apiGet('/countries/' + encodeURIComponent(code)).then(
      function (country) {
        heading.textContent = country.name;
        document.title = country.name + ' – ' + GA.t('site.name');
        setField('fact-official', country.official_name);
        setField('fact-iso2', country.iso2);
        setField('fact-iso3', country.iso3);
        setField('fact-region', country.region);
        setField('fact-status', GA.t('country.status.' + country.profile_status));
        content.hidden = false;
      },
      function (err) {
        if (err && err.status === 404) fail(GA.t('error.notfound', { code: code }));
        else fail(GA.t('error.generic'), load);
      }
    );
  }

  GA.ready.then(load);
})();
