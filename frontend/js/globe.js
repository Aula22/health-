// Interactive globe. Loads the vendored globe.gl bundle and the Natural Earth boundaries on demand.
// window.GAGlobe.create(container, options) -> Promise<controller>; rejects with Error('webgl') when
// the device cannot draw a 3D globe, so callers can show the non-globe alternatives.
(function () {
  'use strict';

  var SCRIPT_URL = 'vendor/globe.gl.min.js';
  var DATA_URL = 'data/countries-110m.geo.json';
  var COLORS = {
    land: '#E5F0E8', hover: '#438D91', selected: '#2B6A6E', unmapped: '#D5DEDC',
    border: '#F8FBFA', sides: 'rgba(43,106,110,0.25)', ocean: '#8FBCD6', atmosphere: '#B9D8E8'
  };
  var MIN_ALTITUDE = 0.6;
  var MAX_ALTITUDE = 4.5;

  var scriptPromise = null;
  var dataPromise = null;

  function webglSupported() {
    try {
      var canvas = document.createElement('canvas');
      return !!(window.WebGLRenderingContext && (canvas.getContext('webgl2') || canvas.getContext('webgl')));
    } catch (e) { return false; }
  }

  function reducedMotion() {
    return !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  }

  function saveDataOn() {
    var connection = navigator.connection;
    // Data saver on, or a connection the browser reports as 2G: the 3D library is only downloaded when the person asks for it.
    return !!(connection && (connection.saveData || /(^|-)2g$/.test(connection.effectiveType || '')));
  }

  function loadScript() {
    if (!scriptPromise) {
      scriptPromise = new Promise(function (resolve, reject) {
        if (window.Globe) { resolve(); return; }
        var tag = document.createElement('script');
        tag.src = SCRIPT_URL;
        tag.onload = resolve;
        tag.onerror = function () { scriptPromise = null; reject(new Error('script')); };
        document.head.appendChild(tag);
      });
    }
    return scriptPromise;
  }

  function loadData() {
    if (!dataPromise) {
      dataPromise = fetch(DATA_URL).then(function (res) {
        if (!res.ok) throw new Error('data');
        return res.json();
      }).catch(function (err) { dataPromise = null; throw err; });
    }
    return dataPromise;
  }

  function escapeHtml(text) {
    return String(text).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  function clamp(value, low, high) { return Math.min(high, Math.max(low, value)); }

  function create(container, options) {
    var settings = Object.assign({ interactive: true, autoRotate: true, speed: 0.6, altitude: 1.8, focusAltitude: 1.6, maxAltitude: MAX_ALTITUDE, onSelect: null, onUserInteract: null }, options || {});
    if (!webglSupported()) return Promise.reject(new Error('webgl'));

    return Promise.all([loadScript(), loadData()]).then(function (loaded) {
      var features = loaded[1].features;
      var byIso = {};
      features.forEach(function (f) { if (f.properties.iso2) byIso[f.properties.iso2] = f; });
      var reduced = reducedMotion();
      var hovered = null;
      var selected = null;
      var rotating = settings.autoRotate && !reduced;

      function colorFor(feature) {
        var iso = feature.properties.iso2;
        if (!iso) return COLORS.unmapped;
        if (iso === selected) return COLORS.selected;
        if (feature === hovered) return COLORS.hover;
        return COLORS.land;
      }
      function altitudeFor(feature) {
        var iso = feature.properties.iso2;
        return (iso && (iso === selected || feature === hovered)) ? 0.03 : 0.006;
      }
      function refresh() {
        world.polygonCapColor(colorFor).polygonAltitude(altitudeFor);
      }

      var world = window.Globe({ animateIn: false, rendererConfig: { antialias: true, alpha: true, powerPreference: 'low-power' } })(container)
        .backgroundColor('rgba(0,0,0,0)')
        .width(container.clientWidth || 480)
        .height(container.clientHeight || 480)
        .showAtmosphere(true)
        .atmosphereColor(COLORS.atmosphere)
        .atmosphereAltitude(0.2)
        .polygonsData(features)
        .polygonCapColor(colorFor)
        .polygonSideColor(function () { return COLORS.sides; })
        .polygonStrokeColor(function () { return COLORS.border; })
        .polygonAltitude(altitudeFor)
        .polygonsTransitionDuration(reduced ? 0 : 150)
        .polygonLabel(function (f) {
          return f.properties.iso2 ? '<div class="globe-tip">' + escapeHtml(f.properties.name) + '</div>' : '';
        })
        .pointOfView({ lat: 12, lng: 20, altitude: settings.altitude }, 0);

      world.globeMaterial().color.set(COLORS.ocean);
      var renderer = world.renderer();
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));

      var controls = world.controls();
      controls.autoRotate = rotating;
      controls.autoRotateSpeed = settings.speed;
      controls.minDistance = 100 * (1 + MIN_ALTITUDE);
      controls.maxDistance = 100 * (1 + settings.maxAltitude);
      controls.enableZoom = settings.interactive;
      controls.enableRotate = settings.interactive;
      controls.enablePan = false;

      if (settings.interactive) {
        world
          .onPolygonHover(function (feature) {
            hovered = feature && feature.properties.iso2 ? feature : null;
            container.classList.toggle('is-over-country', !!hovered);
            refresh();
          })
          .onPolygonClick(function (feature) {
            if (feature && feature.properties.iso2 && settings.onSelect) settings.onSelect(feature.properties);
          });
        var interacted = function () {
          if (rotating) {
            rotating = false;
            controls.autoRotate = false;
          }
          if (settings.onUserInteract) settings.onUserInteract();
        };
        container.addEventListener('pointerdown', interacted);
        container.addEventListener('wheel', interacted, { passive: true });
      } else {
        world.enablePointerInteraction(false);
      }

      // Draw only while visible.
      var visible = true;
      function syncAnimation() {
        if (visible && !document.hidden) world.resumeAnimation(); else world.pauseAnimation();
      }
      var observer = null;
      if ('IntersectionObserver' in window) {
        observer = new IntersectionObserver(function (entries) { visible = entries[0].isIntersecting; syncAnimation(); });
        observer.observe(container);
      }
      document.addEventListener('visibilitychange', syncAnimation);

      var resizer = null;
      if ('ResizeObserver' in window) {
        resizer = new ResizeObserver(function () {
          world.width(container.clientWidth).height(container.clientHeight);
        });
        resizer.observe(container);
      }

      return {
        world: world,
        hasCountry: function (iso2) { return !!byIso[iso2]; },
        focusCountry: function (iso2) {
          var feature = byIso[iso2];
          if (!feature) return false;
          selected = iso2;
          refresh();
          rotating = false;
          controls.autoRotate = false;
          world.pointOfView({ lat: feature.properties.lat, lng: feature.properties.lng, altitude: settings.focusAltitude }, reduced ? 0 : 900);
          return true;
        },
        clearSelection: function () { selected = null; refresh(); },
        // Where a country's label point sits ({lat, lng}); photo pins are placed here, so they mark a country, not an exact spot.
        countryPoint: function (iso2) {
          var feature = byIso[iso2];
          return feature ? { lat: feature.properties.lat, lng: feature.properties.lng } : null;
        },
        // Colour a country without moving the camera (used by the intro, which flies the camera itself).
        highlight: function (iso2) { selected = iso2 && byIso[iso2] ? iso2 : null; refresh(); },
        // Jump the camera; the intro calls this every frame.
        setView: function (lat, lng, altitude) { world.pointOfView({ lat: lat, lng: lng, altitude: altitude }, 0); },
        // Small HTML pins attached to places on the globe: items are {lat, lng, el}. Hidden on the far side.
        setPins: function (items) {
          world.htmlElementsData(items).htmlLat('lat').htmlLng('lng').htmlAltitude(0.02)
            .htmlElement(function (item) { return item.el; });
        },
        getSelected: function () { return selected; },
        rotate: function (dLng, dLat) {
          var pov = world.pointOfView();
          world.pointOfView({ lat: clamp(pov.lat + dLat, -80, 80), lng: pov.lng + dLng, altitude: pov.altitude }, reduced ? 0 : 400);
        },
        zoom: function (factor) {
          var pov = world.pointOfView();
          world.pointOfView({ lat: pov.lat, lng: pov.lng, altitude: clamp(pov.altitude * factor, MIN_ALTITUDE, MAX_ALTITUDE) }, reduced ? 0 : 300);
        },
        setRotating: function (on) { rotating = !!on && !reduced; controls.autoRotate = rotating; },
        isRotating: function () { return rotating; },
        canRotate: !reduced,
        screenPoint: function (iso2) {
          var feature = byIso[iso2];
          return feature ? world.getScreenCoords(feature.properties.lat, feature.properties.lng, 0.01) : null;
        },
        destroy: function () {
          if (observer) observer.disconnect();
          if (resizer) resizer.disconnect();
          document.removeEventListener('visibilitychange', syncAnimation);
          world.pauseAnimation();
          if (world._destructor) world._destructor();
          container.textContent = '';
        }
      };
    });
  }

  window.GAGlobe = { create: create, webglSupported: webglSupported, saveDataOn: saveDataOn, reducedMotion: reducedMotion };
})();
