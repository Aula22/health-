(function () {
  'use strict';
  var GA = window.GA;
  var input = document.getElementById('country-search');
  var statusLine = document.getElementById('country-status');
  var groups = document.getElementById('country-groups');
  if (!input || !statusLine || !groups) return;

  var requestId = 0;
  var timer = null;

  function letterOf(name) {
    var first = name.normalize('NFD').replace(/[\u0300-\u036f]/g, '').charAt(0).toUpperCase();
    return /[A-Z]/.test(first) ? first : '#';
  }

  function render(data, query) {
    groups.textContent = '';
    if (data.total === 0) {
      statusLine.textContent = GA.t('explore.count.none', { query: query });
      return;
    }
    if (!query) {
      statusLine.textContent = GA.t('explore.count.all', { count: data.total });
    } else if (data.total === 1) {
      statusLine.textContent = GA.t('explore.count.query.one', { query: query });
    } else {
      statusLine.textContent = GA.t('explore.count.query', { count: data.total, query: query });
    }

    var order = [];
    var byLetter = {};
    data.items.forEach(function (country) {
      var letter = letterOf(country.name);
      if (!byLetter[letter]) { byLetter[letter] = []; order.push(letter); }
      byLetter[letter].push(country);
    });

    if (!query && order.length > 1) {
      var jump = GA.el('ul', { class: 'letter-jump' });
      order.forEach(function (letter) {
        jump.appendChild(GA.el('li', {}, [GA.el('a', { href: '#letter-' + letter, text: letter })]));
      });
      groups.appendChild(GA.el('nav', { 'aria-label': GA.t('explore.jump') }, [jump]));
    }

    order.forEach(function (letter) {
      var list = GA.el('ul', { class: 'country-list' });
      byLetter[letter].forEach(function (country) {
        list.appendChild(GA.el('li', {}, [
          GA.el('a', { href: 'country.html?code=' + encodeURIComponent(country.iso2), text: country.name })
        ]));
      });
      groups.appendChild(GA.el('section', { 'aria-labelledby': 'letter-' + letter }, [
        GA.el('h2', { id: 'letter-' + letter, text: letter }),
        list
      ]));
    });
  }

  function load(query) {
    var id = ++requestId;
    statusLine.textContent = GA.t('explore.loading');
    GA.apiGet('/countries', { q: query, limit: 300 }).then(
      function (data) { if (id === requestId) render(data, query); },
      function () {
        if (id !== requestId) return;
        statusLine.textContent = '';
        GA.showError(groups, GA.t('error.generic'), function () { load(query); });
      }
    );
  }

  function syncUrl(query) {
    var url = new URL(window.location.href);
    if (query) url.searchParams.set('q', query); else url.searchParams.delete('q');
    window.history.replaceState(null, '', url.toString());
  }

  input.addEventListener('input', function () {
    clearTimeout(timer);
    timer = setTimeout(function () {
      var query = input.value.trim();
      syncUrl(query);
      load(query);
    }, 200);
  });

  GA.ready.then(function () {
    var initial = (new URLSearchParams(window.location.search).get('q') || '').trim();
    input.value = initial;
    load(initial);
  });
})();
