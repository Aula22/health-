// Home page: the interactive globe plus the country finder that works without it.
(function () {
  'use strict';
  var GA = window.GA;
  var container = document.getElementById('globe');
  if (!container || !window.GAGlobe) return;

  var note = document.getElementById('globe-note');
  var controlsBox = document.querySelector('.globe-controls');
  var finder = document.getElementById('globe-finder');
  var select = document.getElementById('globe-country');
  var finderStatus = document.getElementById('finder-status');
  var pauseButton = controlsBox.querySelector('[data-globe="pause"]');
  var controller = null;
  var starting = false;

  function openProfile(iso2) {
    window.location.href = 'country.html?code=' + encodeURIComponent(iso2);
  }

  function selectedName() {
    var option = select.options[select.selectedIndex];
    return option ? option.textContent : '';
  }

  function syncPauseLabel() {
    if (!controller) return;
    pauseButton.textContent = GA.t(controller.isRotating() ? 'globe.pause' : 'globe.resume');
  }

  function showNote(text) { note.textContent = text || ''; }

  function showFallback(key) {
    container.hidden = true;
    showNote(GA.t(key));
    note.classList.add('is-fallback');
  }

  function startGlobe() {
    if (controller || starting) return;
    starting = true;
    showNote(GA.t('home.globe.loading'));
    window.GAGlobe.create(container, {
      interactive: true,
      autoRotate: true,
      onSelect: function (country) {
        showNote(GA.t('globe.country.open', { name: country.name }));
        openProfile(country.iso2);
      },
      onUserInteract: syncPauseLabel
    }).then(function (created) {
      controller = created;
      GA.globe = created;           // used by tests and later phases
      showNote('');
      controlsBox.hidden = false;
      if (!created.canRotate) pauseButton.hidden = true;
      syncPauseLabel();
      if (select.value) created.focusCountry(select.value);
    }, function (error) {
      starting = false;
      showFallback(error && error.message === 'webgl' ? 'home.globe.fallback' : 'home.globe.loaderror');
    });
  }

  function wireControls() {
    controlsBox.addEventListener('click', function (event) {
      var button = event.target.closest('button[data-globe]');
      if (!button || !controller) return;
      var action = button.getAttribute('data-globe');
      if (action === 'left') controller.rotate(-25, 0);
      else if (action === 'right') controller.rotate(25, 0);
      else if (action === 'up') controller.rotate(0, 20);
      else if (action === 'down') controller.rotate(0, -20);
      else if (action === 'zoomin') controller.zoom(0.7);
      else if (action === 'zoomout') controller.zoom(1 / 0.7);
      else if (action === 'pause') { controller.setRotating(!controller.isRotating()); syncPauseLabel(); }
    });
  }

  function wireFinder() {
    select.addEventListener('change', function () {
      var iso2 = select.value;
      if (!iso2) {
        finderStatus.textContent = '';
        if (controller) controller.clearSelection();
        return;
      }
      var name = selectedName();
      if (controller && !controller.focusCountry(iso2)) {
        finderStatus.textContent = GA.t('globe.finder.nopolygon', { name: name });
      } else if (controller) {
        finderStatus.textContent = GA.t('globe.finder.selected', { name: name });
      } else {
        finderStatus.textContent = '';
      }
    });
    finder.addEventListener('submit', function (event) {
      event.preventDefault();
      if (!select.value) {
        finderStatus.textContent = GA.t('globe.finder.choose');
        select.focus();
        return;
      }
      finderStatus.textContent = GA.t('globe.country.open', { name: selectedName() });
      openProfile(select.value);
    });
  }

  function loadCountryOptions() {
    GA.apiGet('/countries', { limit: 300 }).then(function (data) {
      var fragment = document.createDocumentFragment();
      data.items.forEach(function (country) {
        fragment.appendChild(GA.el('option', { value: country.iso2, text: country.name }));
      });
      select.appendChild(fragment);
    }, function () {
      finderStatus.textContent = GA.t('globe.finder.loaderror');
    });
  }

  function addLoadButton() {
    var button = GA.el('button', { type: 'button', class: 'btn', text: GA.t('home.globe.load') });
    button.addEventListener('click', function () { button.remove(); startGlobe(); });
    note.textContent = GA.t('home.globe.datasaver') + ' ';
    note.appendChild(button);
  }

  GA.ready.then(function () {
    finder.hidden = false;
    wireControls();
    wireFinder();
    loadCountryOptions();

    function beginGlobe() {
      if (!window.GAGlobe.webglSupported()) { showFallback('home.globe.fallback'); return; }
      if (window.GAGlobe.saveDataOn()) { addLoadButton(); return; }
      if ('IntersectionObserver' in window) {
        var observer = new IntersectionObserver(function (entries) {
          if (entries[0].isIntersecting) { observer.disconnect(); startGlobe(); }
        });
        observer.observe(container);
      } else {
        startGlobe();
      }
    }

    // Only one 3D scene at a time: wait for the first-visit intro (which has its own globe) to finish.
    if (document.documentElement.classList.contains('intro-open')) {
      document.addEventListener('ga:intro-closed', beginGlobe, { once: true });
    } else {
      beginGlobe();
    }
  });
})();
