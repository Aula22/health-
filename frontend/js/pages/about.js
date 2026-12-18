(function () {
  'use strict';
  var GA = window.GA;
  var container = document.getElementById('source-list');
  if (!container) return;

  function load() {
    GA.apiGet('/sources').then(
      function (sources) {
        var list = GA.el('ul', { class: 'source-list' });
        sources.forEach(function (source) {
          list.appendChild(GA.el('li', {}, [
            GA.el('h3', {}, [GA.el('a', { href: source.homepage_url, rel: 'noopener', text: source.name })]),
            GA.el('p', { text: source.publisher + ' – ' + GA.t('source.type.' + source.source_type) })
          ]));
        });
        container.textContent = '';
        container.appendChild(list);
      },
      function () { GA.showError(container, GA.t('error.generic'), load); }
    );
  }

  GA.ready.then(load);
})();
