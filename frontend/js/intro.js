// The introduction, in two short parts (about 25 seconds in all). It plays whenever the site is opened or the home page is refreshed
// (boot.js decides), and it can always be skipped.
//   1. A photo reel: a few credited photographs, one after another, each with its credit and license on screen.
//   2. A tour of the globe: one full 360-degree turn that rests on a few more photographs, pinned on their countries.
// Only photographs that a person has reviewed and approved are used. When the turn is complete the overlay
// fades and the normal home page is underneath. The intro can be skipped (button or Esc) or paused at any time,
// and it can be replayed from the home page. With reduced motion, the photographs are shown as a still gallery
// instead; without WebGL, the reel plays and the globe is left out.
(function () {
  'use strict';

  var GA = window.GA;
  var root = document.documentElement;
  var overlay = document.getElementById('intro');
  if (!overlay || !GA) return;

  var KEY = 'ga.introSeen';
  var TIME_SCALE = Math.max(1, Number(GA.config && GA.config.introTimeScale) || 1);  // tests run the tour faster
  var REEL_MAX = 4;            // photographs in the reel
  var REEL_MIN = 2;            // fewer than this is not a reel: those photographs go on the globe instead
  var SLIDE_S = 3.75;          // seconds each reel photograph is on screen (4 x 3.75 = a 15 second reel)
  var SLIDE_FADE_S = 0.7;      // seconds a photograph takes to fade in over the one before it
  var TOUR_MAX = 3;            // photographs the globe rests on
  var STILL_MAX = 6;           // photographs in the still gallery (reduced motion)
  var DWELL_S = 1.8;           // seconds the globe rests on each photograph
  var DRIFT_DEG = 2;           // slow creep east while resting, so the picture never looks frozen
  var SPIN_DPS = 80;           // average degrees per second while turning between photographs
  var EMPTY_SPIN_S = 5;        // the turn when there are no photographs to show
  var FADE_MS = 500;
  var PRELOAD_PARALLEL = 3;    // photographs downloaded at the same time (they are large, so a few at a time arrive sooner than all at once)
  var PRELOAD_SOFT_MS = 5000;  // after this long, start with what has arrived if that is enough for a reel and a tour
  var PRELOAD_HARD_MS = 15000; // after this long, start with whatever has arrived
  var reduced = !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);

  var $ = function (id) { return document.getElementById(id); };
  var els = {
    globe: $('intro-globe'), reel: $('intro-reel'), cards: $('intro-cards'), skip: $('intro-skip'), toggle: $('intro-toggle'),
    cont: $('intro-continue'), live: $('intro-live'), progress: $('intro-progress'), replay: $('replay-intro')
  };
  var openCount = 0;
  var state;

  function freshState() {
    return {
      open: false, replay: false, token: 0, mode: 'closed', playing: true, t: 0, last: null, raf: 0, ending: null,
      plan: null, photos: [], order: [], cards: [], pins: [], active: -1, globe: null, altitudes: null, returnFocus: null, inerted: [],
      reel: null, reelT: 0, reelActive: -1
    };
  }
  state = freshState();

  // The note that the intro has played lives in this tab only, so opening the site again later plays it again (see boot.js).
  function markSeen() {
    try { window.sessionStorage.setItem(KEY, '1'); } catch (e) { /* storage blocked: it simply plays again next time */ }
  }

  function safeUrl(value) { return typeof value === 'string' && /^https?:\/\//i.test(value) ? value : null; }
  function validPhoto(p) {
    return !!p && typeof p.url === 'string' && /^media\/[A-Za-z0-9._-]+$/.test(p.url) && typeof p.alt_text === 'string' && p.alt_text !== '';
  }
  function clamp(v, lo, hi) { return Math.min(hi, Math.max(lo, v)); }
  function lerp(a, b, u) { return a + (b - a) * u; }
  function norm360(x) { return ((x % 360) + 360) % 360; }
  function ease(u) { return u * u * (3 - 2 * u); }

  // ---- the camera path ----------------------------------------------------------------------
  // stops: [{lat, lng}] in any order. The path starts inside the widest empty stretch of longitude and turns east,
  // resting at each stop in turn, and ends exactly 360 degrees from where it began.
  function buildPlan(stops) {
    var k = 1 / TIME_SCALE;
    var segments = [];
    var t = 0;
    var items = stops.map(function (s, i) { return { i: i, lat: clamp(s.lat, -35, 35), lng: norm360(s.lng) }; });
    items.sort(function (a, b) { return a.lng - b.lng; });
    var n = items.length;
    var start;
    var order = [];

    function leg(kind, dur, lng0, lng1, lat0, lat1, z0, z1, arc, stopIndex, position) {
      segments.push({ kind: kind, t0: t, t1: t + dur, lng0: lng0, lng1: lng1, lat0: lat0, lat1: lat1, z0: z0, z1: z1, arc: arc, stop: stopIndex, position: position });
      t += dur;
    }
    function turnTime(degrees) { return Math.max(0.7, degrees / SPIN_DPS) * k; }

    if (!n) {
      start = 20;
      leg('move', EMPTY_SPIN_S * k, start, start + 360, 12, 12, 0, 0, 0, -1, -1);
      return { segments: segments, duration: t, start: start, end: start + 360, order: order };
    }

    // The widest gap between neighbouring stops, going round the whole circle (the gaps add up to 360).
    var widest = -1;
    var first = 0;
    items.forEach(function (item, j) {
      var gap = j < n - 1 ? items[j + 1].lng - item.lng : 360 - (items[n - 1].lng - items[0].lng);
      if (gap > widest) { widest = gap; first = (j + 1) % n; }
    });
    var ring = items.slice(first).concat(items.slice(0, first));
    var base = ring[0].lng;
    ring.forEach(function (item) { item.unwrapped = item.lng < base ? item.lng + 360 : item.lng; });

    start = base - Math.min(90, widest / 2);
    var end = start + 360;
    var pos = start;
    var lat = ring[0].lat;

    ring.forEach(function (item, j) {
      order.push(item.i);
      var target = Math.max(pos, item.unwrapped);
      var distance = target - pos;
      if (distance > 0.5) {
        leg('move', turnTime(distance), pos, target, lat, item.lat, j === 0 ? 0 : 1, 1, distance > 30 ? 1 : 0, -1, -1);
        pos = target;
        lat = item.lat;
      }
      leg('dwell', DWELL_S * k, pos, pos + DRIFT_DEG, lat, item.lat, 1, 1, 0, item.i, j);
      pos += DRIFT_DEG;
      lat = item.lat;
    });
    leg('move', turnTime(end - pos), pos, end, lat, ring[0].lat, 1, 0, 0, -1, -1);
    return { segments: segments, duration: t, start: start, end: end, order: order };
  }

  function segmentAt(plan, t) {
    var segs = plan.segments;
    for (var i = 0; i < segs.length; i += 1) if (t < segs[i].t1) return segs[i];
    return segs[segs.length - 1];
  }

  function poseAt(plan, t) {
    var seg = segmentAt(plan, clamp(t, 0, plan.duration));
    var u = seg.t1 > seg.t0 ? clamp((t - seg.t0) / (seg.t1 - seg.t0), 0, 1) : 1;
    var e = seg.kind === 'move' ? ease(u) : u;
    var zoom = lerp(seg.z0, seg.z1, e) - seg.arc * 0.6 * Math.sin(Math.PI * u);
    return { lng: lerp(seg.lng0, seg.lng1, e), lat: lerp(seg.lat0, seg.lat1, e), zoom: clamp(zoom, 0, 1), seg: seg };
  }

  // Camera heights that keep the globe inside the part of its box that is not covered (the camera's field of view is 50 degrees).
  // On a narrow screen the photo card sits under the globe and the globe slides up while a card shows, so it must fit above it.
  function computeAltitudes() {
    var w = els.globe.clientWidth;
    var h = els.globe.clientHeight;
    if (!w || !h) return { spin: 2.3, dwell: 1.8 };
    var narrow = !!(window.matchMedia && window.matchMedia('(max-width: 55.99rem)').matches);
    var dwellBox = narrow ? Math.max(120, h - els.cards.offsetHeight) : h;
    function altitudeFor(fraction, box) {
      var theta = Math.atan(fraction * Math.tan(25 * Math.PI / 180) * Math.min(w, box) / h);
      return 1 / Math.sin(theta) - 1;
    }
    return { spin: altitudeFor(0.72, h), dwell: altitudeFor(0.84, dwellBox) };
  }

  // ---- page plumbing -------------------------------------------------------------------------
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
      return !node.disabled && node.getClientRects().length > 0 && window.getComputedStyle(node).visibility !== 'hidden';
    });
  }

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

  // ---- photograph cards and pins -------------------------------------------------------------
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

  // The words under a photograph: caption, where and when, credit, license, and links to the original and the country profile.
  // The reel and the globe's cards share this, so a photograph is credited the same way wherever it appears.
  function buildCaption(photo) {
    var where = [];
    if (photo.country_name) where.push(photo.country_name);
    if (photo.taken_year) where.push(GA.t('intro.year', { year: photo.taken_year }));
    var meta = GA.el('p', { class: 'intro-meta', text: where.concat(GA.t('intro.credit', { credit: photo.credit })).join(' · ') });
    var links = GA.el('p', { class: 'intro-links' });
    var licenseUrl = safeUrl(photo.license_url);
    var licenseText = GA.t('intro.license', { license: photo.license_name });
    if (licenseUrl) addLink(links, licenseText, licenseUrl, true); else links.appendChild(document.createTextNode(licenseText));
    var sourceUrl = safeUrl(photo.source_url);
    if (sourceUrl) { separator(links); addLink(links, GA.t('intro.source'), sourceUrl, true); }
    if (photo.country_iso2 && /^[A-Z]{2}$/.test(photo.country_iso2)) {
      separator(links);
      var profile = addLink(links, GA.t('intro.country', { name: photo.country_name || photo.country_iso2 }),
        'country.html?code=' + encodeURIComponent(photo.country_iso2), false);
      profile.addEventListener('click', markSeen);
    }
    return GA.el('figcaption', {}, [GA.el('p', { class: 'intro-caption', text: photo.caption }), meta, links]);
  }

  function buildCard(photo) {
    var img = GA.el('img', { alt: photo.alt_text, src: photo.url, decoding: 'async' });
    var frame = GA.el('div', { class: 'intro-frame' }, [img]);
    return GA.el('figure', { class: 'intro-card' }, [frame, buildCaption(photo)]);
  }

  function buildSlide(photo) {
    var img = GA.el('img', { alt: photo.alt_text, src: photo.url, decoding: 'async' });
    var caption = buildCaption(photo);
    return { el: GA.el('figure', { class: 'reel-slide' }, [img, caption]), img: img, caption: caption };
  }

  function buildPin(photo) {
    var dot = GA.el('div', { class: 'intro-pin-dot' }, [GA.el('img', { alt: '', src: photo.url, decoding: 'async' })]);
    return GA.el('div', { class: 'intro-pin', 'aria-hidden': 'true' }, [dot]);
  }

  // One pin per country (the picture of whichever photo from it is showing), placed at the country's label point.
  function placePins(photos, controller) {
    var byCountry = {};
    var items = [];
    photos.forEach(function (photo, i) {
      var iso = photo.country_iso2;
      if (!byCountry[iso]) {
        var point = controller.countryPoint(iso);
        var pin = buildPin(photo);
        byCountry[iso] = { iso: iso, el: pin, lat: point.lat, lng: point.lng, photos: [] };
        items.push(byCountry[iso]);
      }
      byCountry[iso].photos.push(i);
    });
    state.pins = items;
    controller.setPins(items);
  }

  function activate(index) {
    if (index === state.active) return;
    var previous = state.active;
    state.active = index;
    if (previous >= 0 && state.cards[previous]) state.cards[previous].classList.remove('is-active');
    state.pins.forEach(function (pin) { pin.el.classList.remove('is-active'); });
    overlay.classList.toggle('has-card', index >= 0);
    if (index < 0) {
      if (state.globe) state.globe.highlight(null);
      return;
    }
    var photo = state.photos[index];
    state.cards[index].classList.add('is-active');
    if (state.globe) state.globe.highlight(photo.country_iso2);
    state.pins.forEach(function (pin) {
      if (pin.iso !== photo.country_iso2) return;
      pin.el.classList.add('is-active');
      pin.el.querySelector('img').src = photo.url;
    });
    els.live.textContent = GA.t('intro.announce', {
      n: state.order.indexOf(index) + 1, total: state.photos.length,
      country: photo.country_name || '', caption: photo.caption
    });
  }

  // ---- loading -------------------------------------------------------------------------------
  // One photograph per country in turn, so a capped selection still covers as many places as it can.
  function pickVariety(list, max) {
    var queues = [];
    var index = {};
    list.forEach(function (photo) {
      var key = photo.country_iso2 || '';
      if (!(key in index)) { index[key] = queues.length; queues.push([]); }
      queues[index[key]].push(photo);
    });
    var picked = [];
    while (picked.length < max && queues.some(function (q) { return q.length; })) {
      queues.forEach(function (q) { if (q.length && picked.length < max) picked.push(q.shift()); });
    }
    return picked;
  }

  // Photographs are large (many are around half a megabyte, a few a megabyte), so on a slower connection they cannot all arrive within
  // a few seconds. They are fetched a few at a time, in the order the intro needs them (reel and globe alternating, so both get their
  // first photographs early). The intro starts when everything has arrived, or, once PRELOAD_SOFT_MS has passed, as soon as there is
  // enough for a reel (two photographs) and a tour (two), or at PRELOAD_HARD_MS with whatever there is. A photograph that has not
  // arrived by then is left out of this run (never shown half-loaded); it keeps downloading, so the next run finds it ready.
  // sets: { reel: [photo], tour: [photo], still: [photo] }. Resolves with the same shape, holding only the photographs that arrived.
  function preload(sets) {
    var all = [];
    var longest = Math.max(sets.reel.length, sets.tour.length, sets.still.length);
    for (var n = 0; n < longest; n += 1) {
      [sets.reel[n], sets.tour[n], sets.still[n]].forEach(function (p) { if (p && all.indexOf(p) < 0) all.push(p); });
    }
    var status = all.map(function () { return 0; });   // 0: not arrived yet, 1: arrived, -1: could not be loaded
    function stateOf(p) { return status[all.indexOf(p)]; }
    function enough(group, wanted) {
      var possible = group.filter(function (p) { return stateOf(p) >= 0; }).length;
      var got = group.filter(function (p) { return stateOf(p) === 1; }).length;
      return got >= Math.min(wanted, possible);
    }
    return new Promise(function (resolve) {
      var next = 0;
      var running = 0;
      var done = false;
      var soft = false;
      var softTimer = 0;
      var hardTimer = 0;
      function finish() {
        if (done) return;
        done = true;
        window.clearTimeout(softTimer);
        window.clearTimeout(hardTimer);
        function arrived(group) { return group.filter(function (p) { return stateOf(p) === 1; }); }
        resolve({ reel: arrived(sets.reel), tour: arrived(sets.tour), still: arrived(sets.still) });
      }
      function check() {
        if (done) return;
        if (status.every(function (s) { return s !== 0; })) { finish(); return; }
        if (soft && enough(sets.reel, REEL_MIN) && enough(sets.tour, 2) && enough(sets.still, 2)) finish();
      }
      function pump() {
        while (!done && running < PRELOAD_PARALLEL && next < all.length) {
          (function (i) {
            running += 1;
            var image = new Image();
            function settle(ok) { status[i] = ok ? 1 : -1; running -= 1; pump(); check(); }
            image.onload = function () { settle(true); };
            image.onerror = function () { settle(false); };
            image.src = all[i].url;
          })(next);
          next += 1;
        }
      }
      softTimer = window.setTimeout(function () { soft = true; check(); }, PRELOAD_SOFT_MS / TIME_SCALE);   // (tests shorten the waits, like the tour)
      hardTimer = window.setTimeout(finish, PRELOAD_HARD_MS / TIME_SCALE);
      if (!all.length) { finish(); return; }
      pump();
    });
  }

  // A different mix each visit, so a long list of photographs is not always represented by the same few.
  // (Tests set window.GA_INTRO_RANDOM so that the mix is predictable.)
  function random() { return typeof window.GA_INTRO_RANDOM === 'function' ? window.GA_INTRO_RANDOM() : Math.random(); }
  function shuffled(list) {
    var a = list.slice();
    for (var i = a.length - 1; i > 0; i -= 1) {
      var j = Math.floor(random() * (i + 1));
      var x = a[i]; a[i] = a[j]; a[j] = x;
    }
    return a;
  }

  // Which photographs go where. The reel and the globe get different photographs when there are enough of them,
  // so the whole intro shows as many places as it can; with only a few photographs they are simply shared.
  function chooseSets(valid) {
    var all = shuffled(valid);
    if (reduced) return { reel: [], tour: [], still: pickVariety(all, STILL_MAX) };
    var reel = pickVariety(all, REEL_MAX);
    var rest = all.filter(function (p) { return reel.indexOf(p) < 0; });
    var places = {};
    rest.forEach(function (p) { places[p.country_iso2 || ''] = true; });
    // The globe takes the photographs the reel left over, unless those are all from one place (then it is not much of a tour).
    return { reel: reel, tour: pickVariety(Object.keys(places).length >= 2 ? rest : all, TOUR_MAX), still: [] };
  }

  function loadPhotos() {
    return GA.apiGet('/media/intro').then(function (list) {
      var seen = {};
      var valid = (Array.isArray(list) ? list : []).filter(function (p) {
        if (!validPhoto(p) || seen[p.url]) return false;
        seen[p.url] = true;
        return true;
      });
      return preload(chooseSets(valid));
    }).catch(function () { return { reel: [], tour: [], still: [] }; });  // no photographs is a normal, supported state
  }

  function startGlobe() {
    if (reduced || !window.GAGlobe || !window.GAGlobe.webglSupported()) return Promise.resolve(null);
    // Each run gets its own holder, so a late-finishing globe from an earlier run can never wipe this one.
    var holder = document.createElement('div');
    holder.className = 'intro-globe-holder';
    els.globe.textContent = '';
    els.globe.appendChild(holder);
    return window.GAGlobe.create(holder, { interactive: false, autoRotate: false, altitude: 2.3, maxAltitude: 8 })
      .then(function (controller) { return controller; }, function () { return null; });
  }

  // ---- the timeline: the reel, then the tour ---------------------------------------------------
  function updateToggle() {
    els.toggle.textContent = GA.t(state.playing ? 'intro.pause' : 'intro.play');
  }

  function setPlaying(on) {
    state.playing = !!on;
    updateToggle();
  }

  function playing() { return state.mode === 'reel' || state.mode === 'tour'; }

  // How far through the whole intro (reel and tour together) we are, 0 to 1.
  function progressNow() {
    var reelLength = state.reel ? state.reel.duration : 0;
    var tourLength = state.plan ? state.plan.duration : 0;
    if (!(reelLength + tourLength)) return 0;
    var done = state.mode === 'reel' ? state.reelT : reelLength + state.t;
    return clamp(done / (reelLength + tourLength), 0, 1);
  }

  function showProgress() { els.progress.style.width = (progressNow() * 100).toFixed(1) + '%'; }

  function apply(t) {
    var pose = poseAt(state.plan, t);
    var altitude = lerp(state.altitudes.spin, state.altitudes.dwell, pose.zoom);
    state.globe.setView(pose.lat, ((pose.lng + 180) % 360 + 360) % 360 - 180, altitude);
    activate(pose.seg.kind === 'dwell' ? pose.seg.stop : -1);
    showProgress();
  }

  function schedule() {
    if (!state.raf && state.open) state.raf = window.requestAnimationFrame(tick);
  }

  function tick(now) {
    state.raf = 0;
    if (!state.open || !playing()) return;
    var step = state.last !== null && state.playing && !document.hidden ? Math.min(0.1, (now - state.last) / 1000) : 0;
    state.last = now;
    if (state.mode === 'reel') {
      state.reelT += step;
      if (state.reelT >= state.reel.duration) leaveReel(); else applyReel(state.reelT);
    } else {
      state.t += step;
      if (state.t >= state.plan.duration) { state.t = state.plan.duration; apply(state.t); finishIntro(); return; }
      apply(state.t);
    }
    schedule();
  }

  function finishIntro() {
    if (!playing()) return;
    state.mode = 'ending';
    overlay.classList.add('is-ending');
    var token = state.token;
    state.ending = window.setTimeout(function () { if (token === state.token) close(); }, reduced ? 0 : FADE_MS);
  }

  // ---- the reel -------------------------------------------------------------------------------
  // Each photograph fades in over the one before it and drifts slowly (a still picture kept alive), and its caption,
  // credit and license sit on it in real text. Everything is a function of the reel's clock, so pausing freezes it.
  function startReel(photos) {
    var k = 1 / TIME_SCALE;
    var slides = photos.map(buildSlide);
    slides.forEach(function (slide) { els.reel.appendChild(slide.el); });
    state.reel = { photos: photos, slides: slides, slide: SLIDE_S * k, fade: SLIDE_FADE_S * k, duration: SLIDE_S * k * photos.length };
    state.mode = 'reel';
    state.reelT = 0;
    state.reelActive = -1;
    state.last = null;
    overlay.classList.add('is-reeling');
    els.toggle.hidden = false;
    updateToggle();
    applyReel(0);
    schedule();
  }

  function applyReel(t) {
    var reel = state.reel;
    var current = clamp(Math.floor(t / reel.slide), 0, reel.slides.length - 1);
    reel.slides.forEach(function (slide, i) {
      var local = t - i * reel.slide;                                            // seconds since this photograph began
      var shown = i === 0 || local > 0;
      var drift = clamp(local / (reel.slide + reel.fade), 0, 1);                 // keeps drifting while the next one fades in
      var enter = clamp((local - reel.fade * 0.3) / reel.fade, 0, 1);            // caption in, once the picture is mostly there
      var leave = i === reel.slides.length - 1 ? 1 : clamp(((i + 1) * reel.slide - t) / (reel.fade * 0.6), 0, 1);
      slide.el.style.opacity = shown ? String(i === 0 ? 1 : clamp(local / reel.fade, 0, 1)) : '0';
      slide.img.style.transform = 'scale(' + (1.04 + 0.07 * drift).toFixed(4) + ') translateX(' + ((i % 2 ? -1 : 1) * (1 - 2 * drift)).toFixed(3) + '%)';
      slide.caption.style.opacity = String(Math.min(enter, leave));
      slide.el.classList.toggle('is-current', i === current);
      if (i === current) slide.el.removeAttribute('aria-hidden'); else slide.el.setAttribute('aria-hidden', 'true');  // one photograph at a time for a screen reader
    });
    if (current !== state.reelActive) {
      state.reelActive = current;
      var photo = reel.photos[current];
      els.live.textContent = GA.t('intro.announce', {
        n: current + 1, total: reel.photos.length, country: photo.country_name || '', caption: photo.caption
      });
    }
    showProgress();
  }

  // The reel is over: on to the globe, or, with no globe, out of the intro.
  function leaveReel() {
    state.reelT = state.reel.duration;
    applyReel(state.reelT);
    if (state.plan) playTour(); else finishIntro();
  }

  // ---- the tour -------------------------------------------------------------------------------
  // The tour is made ready first (so the globe is already at its starting view behind the reel) and played when the reel ends.
  function prepareTour(photos, controller) {
    var placeable = photos.filter(function (p) { return p.country_iso2 && controller.hasCountry(p.country_iso2); });
    var stops = placeable.map(function (p) { return controller.countryPoint(p.country_iso2); });
    state.globe = controller;
    state.plan = buildPlan(stops);
    state.order = state.plan.order;
    state.photos = placeable;
    state.altitudes = computeAltitudes();
    state.cards = placeable.map(buildCard);
    state.cards.forEach(function (card) { els.cards.appendChild(card); });
    if (placeable.length) placePins(placeable, controller);
    state.t = 0;
    state.active = -1;
    apply(0);
  }

  function playTour() {
    state.mode = 'tour';
    state.t = 0;
    state.last = null;
    overlay.classList.remove('is-reeling');  // the reel fades out over the globe
    els.live.textContent = '';               // the tour announces its own photographs
    overlay.classList.add('is-touring');
    els.toggle.hidden = false;
    updateToggle();
    apply(0);
    schedule();
  }

  // Reduced motion: the same photographs, standing still, and the person decides when to go on.
  function startStatic(photos) {
    state.mode = 'static';
    state.photos = photos;
    state.order = photos.map(function (p, i) { return i; });
    state.cards = photos.map(buildCard);
    state.cards.forEach(function (card) { els.cards.appendChild(card); });
    overlay.classList.add('is-static');
    els.cont.hidden = false;
    els.cont.focus();
  }

  function begin(token, sets, controller) {
    if (token !== state.token || !state.open) { if (controller) controller.destroy(); return; }
    overlay.classList.remove('is-loading');
    els.live.textContent = '';
    var reelPhotos = sets.reel.length >= REEL_MIN ? sets.reel : [];
    if (controller) {
      // With a single photograph (too few for a reel) the globe gets it, as it always has.
      prepareTour(sets.tour.length ? sets.tour : sets.reel, controller);
      if (reelPhotos.length) startReel(reelPhotos); else playTour();
      return;
    }
    if (reelPhotos.length) { startReel(reelPhotos); return; }       // no 3D: the reel is the whole intro
    var still = sets.still.length ? sets.still : sets.reel.concat(sets.tour);
    if (still.length) { startStatic(still); return; }
    close(!reduced);  // nothing to show: leave quietly, and try again next visit unless motion was switched off on purpose
  }

  function onResize() { if (state.mode === 'tour' || state.mode === 'reel') state.altitudes = computeAltitudes(); }

  // ---- open / close --------------------------------------------------------------------------
  function open(isReplay) {
    if (state.open) return;
    state = freshState();
    state.open = true;
    state.replay = !!isReplay;
    openCount += 1;
    state.token = openCount;
    state.mode = 'loading';
    state.returnFocus = document.activeElement;

    els.cards.textContent = '';
    els.reel.textContent = '';
    els.live.textContent = GA.t('intro.loading');
    els.progress.style.width = '0%';
    els.toggle.hidden = true;
    els.cont.hidden = true;
    overlay.classList.remove('is-static', 'is-ending', 'is-touring', 'is-reeling', 'has-card');
    overlay.classList.add('is-loading');   // "Loading the photographs..." until there is something to show
    root.classList.add('intro-open');
    setInert(true);
    document.addEventListener('keydown', onKey, true);
    window.addEventListener('resize', onResize);
    if (GA.globe) GA.globe.world.pauseAnimation();
    els.skip.focus();

    var token = state.token;
    Promise.all([loadPhotos(), startGlobe()]).then(function (results) {
      begin(token, results[0], results[1]);
    });
  }

  function close(dontRemember) {
    if (!state.open) return;
    var replay = state.replay;
    var returnFocus = state.returnFocus;
    window.cancelAnimationFrame(state.raf);
    window.clearTimeout(state.ending);
    if (state.globe) { state.globe.destroy(); }
    setInert(false);  // before the state is reset: it remembers which parts of the page were made inert
    state = freshState();
    state.token = -1;  // anything still loading for the run that just ended is now stale
    document.removeEventListener('keydown', onKey, true);
    window.removeEventListener('resize', onResize);
    els.cards.textContent = '';
    els.reel.textContent = '';
    els.globe.textContent = '';
    els.live.textContent = '';
    overlay.classList.remove('is-static', 'is-ending', 'is-touring', 'is-reeling', 'is-loading', 'has-card');
    if (dontRemember !== true) markSeen();

    root.classList.remove('intro-open');
    if (GA.globe) GA.globe.world.resumeAnimation();

    var target = replay && returnFocus && document.contains(returnFocus) ? returnFocus : document.querySelector('main h1');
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

  els.skip.addEventListener('click', function () { close(); });
  els.cont.addEventListener('click', function () { close(); });
  els.toggle.addEventListener('click', function () { setPlaying(!state.playing); });
  // Someone reading a photograph's links should not have them vanish: focusing inside a card pauses the tour.
  function pauseForReading() { if (playing() && state.playing) setPlaying(false); }
  els.cards.addEventListener('focusin', pauseForReading);
  els.reel.addEventListener('focusin', pauseForReading);

  window.GAIntro = {
    open: function () { open(true); },
    close: function () { close(); },
    isOpen: function () { return state.open; },
    isPlaying: function () { return state.open && playing() && state.playing; },
    // For tests: what the tour is doing right now, and the camera path as plain data.
    status: function () {
      var pov = state.globe ? state.globe.world.pointOfView() : null;
      return {
        mode: state.mode, playing: state.playing, t: state.t, active: state.active,
        duration: state.plan ? state.plan.duration : 0,
        progress: state.plan ? state.t / state.plan.duration : 0,
        photos: state.photos ? state.photos.length : 0, pov: pov, order: state.order.slice(), pins: state.pins.length,
        reel: state.reel ? { photos: state.reel.photos.length, duration: state.reel.duration, t: state.reelT, current: state.reelActive } : null,
        dwells: state.plan ? state.plan.segments.filter(function (s) { return s.kind === 'dwell'; })
          .map(function (s) { return { t0: s.t0, t1: s.t1, stop: s.stop }; }) : []
      };
    },
    _plan: function (stops) { return buildPlan(stops); },
    _seek: function (t) { if (state.mode === 'tour') { state.t = clamp(t, 0, state.plan.duration); apply(state.t); } },
    _skipReel: function () { if (state.mode === 'reel') leaveReel(); },
    _seekReel: function (t) { if (state.mode === 'reel') { state.reelT = clamp(t, 0, state.reel.duration); applyReel(state.reelT); } }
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
