// Runs before first paint so CSS can tell whether JavaScript is available, and so the intro (home page only) appears immediately
// instead of flashing the page underneath.
//
// When the intro plays: whenever the site is opened (a new tab, a bookmark, a search result, a link from another site) and whenever
// the home page is refreshed. It stays out of the way only after it has already played in this tab and you come back to the home page
// from another page of the site (or with the Back button). The note that it has played lives in this tab only (sessionStorage), so it
// is gone when the tab is closed. An earlier version remembered it for good in local storage; that old note is removed here.
(function () {
  'use strict';
  var root = document.documentElement;
  root.classList.add('js');

  var KEY = 'ga.introSeen';
  try { window.localStorage.removeItem(KEY); } catch (e) { /* storage blocked: nothing to remove */ }

  function refreshed() {
    try {
      var entry = window.performance && window.performance.getEntriesByType('navigation')[0];
      return !!entry && entry.type === 'reload';
    } catch (e) { return false; }
  }
  function seen() {
    if (refreshed()) return false;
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
