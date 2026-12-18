// Runs before first paint so CSS can tell whether JavaScript is available, and so the first-visit
// intro (home page only) appears immediately instead of flashing the page underneath.
(function () {
  'use strict';
  var root = document.documentElement;
  root.classList.add('js');

  var KEY = 'ga.introSeen';
  function seen() {
    try { if (window.localStorage.getItem(KEY)) return true; } catch (e) { /* storage blocked */ }
    try { return !!window.sessionStorage.getItem(KEY); } catch (e) { return false; }
  }
  var connection = navigator.connection;
  // Data saver switched on, or a connection the browser reports as 2G: no automatic intro (it stays available from the home page).
  var saveData = !!(connection && (connection.saveData || /(^|-)2g$/.test(connection.effectiveType || '')));
  var onHome = /(^|\/)(index\.html)?$/.test(window.location.pathname);

  if (onHome && !saveData && !seen()) {
    root.classList.add('intro-open');
    // If the intro script never starts, do not leave an overlay nobody can close.
    window.setTimeout(function () {
      if (!window.GAIntro) {
        root.classList.remove('intro-open');
        document.dispatchEvent(new CustomEvent('ga:intro-closed'));
      }
    }, 8000);
  }
})();
