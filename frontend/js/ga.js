// Core helpers shared by every page: translations, API access, mobile menu.
(function () {
  'use strict';

  var config = Object.assign({ apiBase: '/api', locale: 'en', timeoutMs: 8000 }, window.GA_CONFIG || {});
  var strings = {};

  // t('explore.count.all', {count: 5}) -> translated text. Falls back to the key.
  function t(key, vars) {
    var text = Object.prototype.hasOwnProperty.call(strings, key) ? strings[key] : key;
    if (vars) {
      Object.keys(vars).forEach(function (name) {
        text = text.split('{' + name + '}').join(String(vars[name]));
      });
    }
    return text;
  }

  function loadStrings() {
    return fetch('locales/' + config.locale + '.json')
      .then(function (res) {
        if (!res.ok) throw new Error('locale unavailable');
        return res.json();
      })
      .then(function (json) { strings = json; })
      .catch(function () { /* pages already contain their English text */ });
  }

  // Pages ship with English text; this swaps in another locale when one is loaded.
  function applyTranslations() {
    document.querySelectorAll('[data-i18n]').forEach(function (el) {
      var key = el.getAttribute('data-i18n');
      if (Object.prototype.hasOwnProperty.call(strings, key)) el.textContent = strings[key];
    });
    ['aria-label', 'placeholder'].forEach(function (attr) {
      document.querySelectorAll('[data-i18n-' + attr + ']').forEach(function (el) {
        var key = el.getAttribute('data-i18n-' + attr);
        if (Object.prototype.hasOwnProperty.call(strings, key)) el.setAttribute(attr, strings[key]);
      });
    });
  }

  function apiGet(path, params) {
    var url = config.apiBase + path;
    if (params) {
      var query = new URLSearchParams();
      Object.keys(params).forEach(function (name) {
        if (params[name] !== '' && params[name] != null) query.set(name, params[name]);
      });
      var qs = query.toString();
      if (qs) url += '?' + qs;
    }
    var controller = new AbortController();
    var timer = setTimeout(function () { controller.abort(); }, config.timeoutMs);
    return fetch(url, { headers: { Accept: 'application/json' }, signal: controller.signal }).then(
      function (res) {
        clearTimeout(timer);
        if (!res.ok) {
          var err = new Error('HTTP ' + res.status);
          err.status = res.status;
          throw err;
        }
        return res.json();
      },
      function (err) { clearTimeout(timer); throw err; }
    );
  }

  // JSON POST, used only for anonymous listing reports. Errors carry the HTTP status.
  function apiPost(path, body) {
    var controller = new AbortController();
    var timer = setTimeout(function () { controller.abort(); }, config.timeoutMs);
    return fetch(config.apiBase + path, {
      method: 'POST',
      headers: { Accept: 'application/json', 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
      signal: controller.signal
    }).then(
      function (res) {
        clearTimeout(timer);
        if (!res.ok) {
          var err = new Error('HTTP ' + res.status);
          err.status = res.status;
          throw err;
        }
        return res.json();
      },
      function (err) { clearTimeout(timer); throw err; }
    );
  }

  // 1234.5 -> "1,234.5" in the page's locale, always with exactly `decimals` decimals.
  function formatNumber(value, decimals) {
    var d = Math.max(0, Math.min(6, decimals | 0));
    try {
      return new Intl.NumberFormat(config.locale, { minimumFractionDigits: d, maximumFractionDigits: d }).format(value);
    } catch (e) {
      return String(value);
    }
  }

  // "12.5" + "% of population" -> "12.5% of population"; "33.3" + "per 1,000 live births" -> "33.3 per 1,000 live births".
  function formatValue(value, unit, decimals) {
    var number = formatNumber(value, decimals);
    if (!unit) return number;
    return unit.charAt(0) === '%' ? number + unit : number + ' ' + unit;
  }

  // Links that come from stored data are only ever followed when they are plain http(s).
  function safeUrl(url) {
    return typeof url === 'string' && /^https?:\/\/[^\s]+$/i.test(url) ? url : null;
  }

  function el(tag, attrs, children) {
    var node = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (name) {
      if (name === 'text') node.textContent = attrs[name];
      else node.setAttribute(name, attrs[name]);
    });
    (children || []).forEach(function (child) { node.appendChild(child); });
    return node;
  }

  // Shows a message with a retry button in a role="alert" container.
  function showError(container, message, onRetry) {
    container.textContent = '';
    var box = el('div', { class: 'alert', role: 'alert' }, [el('p', { text: message })]);
    if (onRetry) {
      var button = el('button', { type: 'button', class: 'btn', text: t('error.retry') });
      button.addEventListener('click', onRetry);
      box.appendChild(button);
    }
    container.appendChild(box);
  }

  // A wide table inside a scrollable, keyboard-focusable region. The visible title sits above the
  // scrolling area (so it never scrolls out of view); the table keeps the same text as its caption.
  function scrollTable(table, title) {
    var caption = table.querySelector('caption');
    if (caption) caption.className = 'visually-hidden';
    return el('div', { 'class': 'table-block' }, [
      el('p', { 'class': 'table-title', 'aria-hidden': 'true', text: title }),
      el('div', { 'class': 'table-scroll', role: 'region', tabindex: '0', 'aria-label': title }, [table])
    ]);
  }

  function initNav() {
    var button = document.querySelector('.nav-toggle');
    var nav = document.getElementById('primary-nav');
    if (!button || !nav) return;
    function setOpen(open) {
      nav.setAttribute('data-open', open ? 'true' : 'false');
      button.setAttribute('aria-expanded', open ? 'true' : 'false');
    }
    button.addEventListener('click', function () {
      setOpen(button.getAttribute('aria-expanded') !== 'true');
    });
    document.addEventListener('keydown', function (event) {
      if (event.key === 'Escape' && button.getAttribute('aria-expanded') === 'true') {
        setOpen(false);
        button.focus();
      }
    });
  }

  var ready = loadStrings().then(function () {
    applyTranslations();
    initNav();
  });

  window.GA = {
    config: config, t: t, apiGet: apiGet, apiPost: apiPost, el: el, showError: showError, ready: ready,
    formatNumber: formatNumber, formatValue: formatValue, safeUrl: safeUrl, scrollTable: scrollTable
  };
})();
