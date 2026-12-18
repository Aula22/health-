// First-visit introduction: a slowly turning globe and, when a person has reviewed and approved any,
// credited photographs of living conditions, pollution and health challenges.
// Everything here can be skipped (button or Esc), paused, stepped through by hand and replayed.
(function () {
  'use strict';

  var GA = window.GA;
  var root = document.documentElement;
  var overlay = document.getElementById('intro');
  if (!overlay || !GA) return;

  var KEY = 'ga.introSeen';
  var INTERVAL_MS = Number(GA.config && GA.config.introIntervalMs) || 7000;  // configurable so tests need not wait
  var reduced = !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);

  var $ = function (id) { return document.getElementById(id); };
  var els = {
    globe: $('intro-globe'), enter: $('intro-enter'), skip: $('intro-skip'),
    photo: $('intro-photo'), img: $('intro-img'), caption: $('intro-caption'), meta: $('intro-meta'), links: $('intro-links'),
    controls: $('intro-controls'), prev: $('intro-prev'), next: $('intro-next'), toggle: $('intro-toggle'), counter: $('intro-counter'),
    replay: $('replay-intro')
  };
  var state = { open: false, replay: false, token: 0, photos: [], index: 0, playing: false, timer: null, resume: null, globe: null, returnFocus: null, inerted: [] };

  function markSeen() {
    try { window.localStorage.setItem(KEY, '1'); return; } catch (e) { /* fall through */ }
    try { window.sessionStorage.setItem(KEY, '1'); } catch (e) { /* nothing more to try */ }
  }

  function safeUrl(value) { return typeof value === 'string' && /^https?:\/\//i.test(value) ? value : null; }
  function validPhoto(p) {
    return p && typeof p.url === 'string' && /^media\/[A-Za-z0-9._-]+$/.test(p.url) && typeof p.alt_text === 'string' && p.alt_text !== '';
  }

  function setInert(on) {
    if (on) {
      state.inerted = Array.prototype.filter.call(document.body.children, function (node) {
        return node !== overlay && node.tagName !== 'SCRIPT';
      });
      state.inerted.forEach(function (node) { node.inert = true; });
    } else {
      state.inerted.forEach(function (node) { node.inert = false; });
      state.inerted = [];
    }
  }

  function focusables() {
    return Array.prototype.filter.call(overlay.querySelectorAll('button, a[href]'), function (node) {
      return !node.disabled && node.getClientRects().length > 0;
    });
  }

  // ---- slideshow -------------------------------------------------------------------------
  function schedule() {
    window.clearTimeout(state.timer);
    if (!state.open || !state.playing || state.photos.length < 2 || document.hidden) return;
    state.timer = window.setTimeout(function () { go(1); }, INTERVAL_MS);
  }

  function updateControls() {
    var many = state.photos.length > 1;
    var spins = !!(state.globe && state.globe.canRotate);
    els.prev.hidden = !many;
    els.next.hidden = !many;
    els.counter.hidden = !many;
    els.toggle.hidden = !(many || spins);
    els.controls.hidden = els.toggle.hidden && !many;
    els.toggle.textContent = GA.t(state.playing ? 'intro.pause' : 'intro.play');
    els.photo.setAttribute('aria-live', state.playing && many ? 'off' : 'polite');
  }

  function setPlaying(on) {
    state.playing = on;
    window.clearTimeout(state.resume);
    if (state.globe) state.globe.setRotating(on);
    updateControls();
    schedule();
  }

  function addLink(parent, text, href, external) {
    var a = GA.el('a', { href: href, text: text });
    if (external) {
      a.setAttribute('target', '_blank');
      a.setAttribute('rel', 'noopener noreferrer');
      a.appendChild(GA.el('span', { class: 'visually-hidden', text: ' ' + GA.t('intro.newtab') }));
    }
    parent.appendChild(a);
    return a;
  }

  function separator(parent) { parent.appendChild(document.createTextNode(' · ')); }

  function show(index) {
    var photo = state.photos[index];
    if (!photo) return;
    state.index = index;

    els.img.classList.remove('is-loaded');
    els.img.onload = function () { els.img.classList.add('is-loaded'); };
    els.img.onerror = function () { drop(index); };
    els.img.alt = photo.alt_text;
    els.img.src = photo.url;

    els.caption.textContent = photo.caption;
    var where = [];
    if (photo.country_name) where.push(photo.country_name);
    if (photo.taken_year) where.push(GA.t('intro.year', { year: photo.taken_year }));
    els.meta.textContent = where.concat(GA.t('intro.credit', { credit: photo.credit })).join(' · ');

    els.links.textContent = '';
    var licenseUrl = safeUrl(photo.license_url);
    var licenseText = GA.t('intro.license', { license: photo.license_name });
    if (licenseUrl) addLink(els.links, licenseText, licenseUrl, true); else els.links.appendChild(document.createTextNode(licenseText));
    var sourceUrl = safeUrl(photo.source_url);
    if (sourceUrl) { separator(els.links); addLink(els.links, GA.t('intro.source'), sourceUrl, true); }
    if (photo.country_iso2 && /^[A-Z]{2}$/.test(photo.country_iso2)) {
      separator(els.links);
      var profile = addLink(els.links, GA.t('intro.country', { name: photo.country_name || photo.country_iso2 }),
        'country.html?code=' + encodeURIComponent(photo.country_iso2), false);
      profile.addEventListener('click', markSeen);
    }

    els.counter.textContent = GA.t('intro.counter', { n: index + 1, total: state.photos.length });

    // Turn the globe to the country in the photograph, then carry on spinning.
    if (state.globe) {
      var found = photo.country_iso2 ? state.globe.focusCountry(photo.country_iso2) : false;
      if (!found) state.globe.clearSelection();
      window.clearTimeout(state.resume);
      if (state.playing) state.resume = window.setTimeout(function () { if (state.globe && state.playing) state.globe.setRotating(true); }, found ? 1200 : 0);
    }

    var next = state.photos[(index + 1) % state.photos.length];
    if (next && state.photos.length > 1) { var preload = new Image(); preload.src = next.url; }
  }

  function drop(index) {
    state.photos.splice(index, 1);
    if (!state.photos.length) {
      els.photo.hidden = true;
      els.img.removeAttribute('src');
      updateControls();
      return;
    }
    show(index % state.photos.length);
    updateControls();
    schedule();
  }

  function go(step) {
    var n = state.photos.length;
    if (n < 2) return;
    show((state.index + step + n) % n);
    schedule();
  }

  function loadPhotos(token) {
    GA.apiGet('/media/intro').then(function (list) {
      if (token !== state.token || !state.open) return;
      state.photos = (Array.isArray(list) ? list : []).filter(validPhoto);
      if (!state.photos.length) return;
      els.photo.hidden = false;
      show(0);
      updateControls();
      schedule();
    }, function () { /* no photos is a normal, supported state */ });
  }

  function startGlobe(token) {
    if (!window.GAGlobe || !window.GAGlobe.webglSupported()) { els.globe.hidden = true; return; }
    window.GAGlobe.create(els.globe, { interactive: false, autoRotate: true, speed: 0.9, altitude: 2.4, focusAltitude: 2.1 }).then(function (controller) {
      if (token !== state.token || !state.open) { controller.destroy(); return; }
      state.globe = controller;
      if (!state.playing) controller.setRotating(false);
      var photo = state.photos[state.index];
      if (photo && photo.country_iso2) controller.focusCountry(photo.country_iso2);
      updateControls();
    }, function () { els.globe.hidden = true; });
  }

  // ---- open / close ----------------------------------------------------------------------
  function onKey(event) {
    if (event.key === 'Escape') { event.preventDefault(); close(); return; }
    if (event.key !== 'Tab') return;
    var items = focusables();
    if (!items.length) return;
    var first = items[0];
    var last = items[items.length - 1];
    var active = document.activeElement;
    var inside = overlay.contains(active);
    if (event.shiftKey && (active === first || !inside)) { event.preventDefault(); last.focus(); }
    else if (!event.shiftKey && (active === last || !inside)) { event.preventDefault(); first.focus(); }
  }

  function open(isReplay) {
    if (state.open) return;
    state.open = true;
    state.replay = !!isReplay;
    state.token += 1;
    state.photos = [];
    state.index = 0;
    state.playing = !reduced;
    state.returnFocus = document.activeElement;

    els.photo.hidden = true;
    els.controls.hidden = true;
    els.globe.hidden = false;
    root.classList.add('intro-open');
    setInert(true);
    document.addEventListener('keydown', onKey, true);
    document.addEventListener('visibilitychange', schedule);
    if (GA.globe) GA.globe.world.pauseAnimation();

    updateControls();
    els.enter.focus();
    startGlobe(state.token);
    loadPhotos(state.token);
  }

  function close() {
    if (!state.open) return;
    state.open = false;
    state.token += 1;
    window.clearTimeout(state.timer);
    window.clearTimeout(state.resume);
    document.removeEventListener('keydown', onKey, true);
    document.removeEventListener('visibilitychange', schedule);
    if (state.globe) { state.globe.destroy(); state.globe = null; }
    els.img.onload = null;
    els.img.onerror = null;
    els.img.removeAttribute('src');
    markSeen();

    root.classList.remove('intro-open');
    setInert(false);
    if (GA.globe) GA.globe.world.resumeAnimation();

    var target = state.replay && state.returnFocus && document.contains(state.returnFocus)
      ? state.returnFocus : document.querySelector('main h1');
    if (target) {
      var temporary = !target.hasAttribute('tabindex') && !/^(A|BUTTON|INPUT|SELECT|TEXTAREA)$/.test(target.tagName);
      if (temporary) {
        target.setAttribute('tabindex', '-1');
        target.addEventListener('blur', function () { target.removeAttribute('tabindex'); }, { once: true });
      }
      target.focus();
    }
    document.dispatchEvent(new CustomEvent('ga:intro-closed'));
  }

  els.enter.addEventListener('click', close);
  els.skip.addEventListener('click', close);
  els.prev.addEventListener('click', function () { go(-1); });
  els.next.addEventListener('click', function () { go(1); });
  els.toggle.addEventListener('click', function () { setPlaying(!state.playing); });

  window.GAIntro = {
    open: function () { open(true); }, close: close,
    isOpen: function () { return state.open; }, isPlaying: function () { return state.open && state.playing; }
  };

  GA.ready.then(function () {
    if (els.replay) {
      els.replay.hidden = false;
      els.replay.addEventListener('click', function () { open(true); });
    }
    try {
      if (root.classList.contains('intro-open')) open(false);
    } catch (error) {
      // An intro problem must never trap anyone behind the overlay.
      root.classList.remove('intro-open');
      setInert(false);
      document.dispatchEvent(new CustomEvent('ga:intro-closed'));
    }
  });
})();
