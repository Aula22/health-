// Small helpers for forms: field errors that screen readers announce, busy buttons and rich text with links.
// Everything is built with textContent; nothing here ever uses innerHTML.
(function () {
  'use strict';
  var GA = window.GA;

  function byId(id) { return document.getElementById(id); }

  function describe(input, errorId) {
    var ids = (input.getAttribute('aria-describedby') || '').split(/\s+/).filter(Boolean);
    if (ids.indexOf(errorId) === -1) ids.push(errorId);
    input.setAttribute('aria-describedby', ids.join(' '));
  }

  function fieldError(inputId, message) {
    var input = byId(inputId);
    var error = byId(inputId + '-error');
    if (!error) return;
    error.textContent = message;
    error.hidden = false;
    if (input) {
      input.setAttribute('aria-invalid', 'true');
      describe(input, error.id);
    }
  }

  function clear(form) {
    Array.prototype.forEach.call(form.querySelectorAll('.field-error'), function (node) { node.hidden = true; node.textContent = ''; });
    Array.prototype.forEach.call(form.querySelectorAll('[aria-invalid]'), function (node) { node.removeAttribute('aria-invalid'); });
    var box = byId(form.id + '-alert');
    if (box) { box.hidden = true; box.textContent = ''; }
  }

  function showAlert(form, message) {
    var box = byId(form.id + '-alert');
    if (!box) return;
    box.textContent = message;
    box.hidden = false;
    box.focus();
  }

  // Shows an API error next to the field the server code belongs to, or in the form's alert box.
  function handleError(form, err, fieldMap) {
    var message = GA.errorText(err);
    if (err && err.code === 'too_many_requests' && err.retryAfter) message += ' ' + GA.t('err.retry_after', { seconds: err.retryAfter });
    var target = fieldMap && err ? fieldMap[err.code] : null;
    if (target && byId(target)) {
      fieldError(target, message);
      byId(target).focus();
    } else {
      showAlert(form, message);
    }
  }

  function busy(button, on) {
    if (!button) return;
    button.disabled = !!on;
    if (on) button.setAttribute('aria-busy', 'true'); else button.removeAttribute('aria-busy');
  }

  // "I accept the {terms} and the {privacy}" -> text with real links where the placeholders are.
  function richText(container, template, nodes) {
    container.textContent = '';
    template.split(/(\{[a-z_]+\})/).forEach(function (part) {
      var match = /^\{([a-z_]+)\}$/.exec(part);
      if (match && nodes[match[1]]) container.appendChild(nodes[match[1]]);
      else if (part) container.appendChild(document.createTextNode(part));
    });
  }

  function option(value, label) {
    return GA.el('option', { value: value, text: label });
  }

  // Fills a <select> with the countries the site knows (the same list the country pages use).
  function fillCountries(select) {
    return GA.apiGet('/countries', { limit: 300 }).then(function (data) {
      data.items.forEach(function (country) { select.appendChild(option(country.iso2, country.name)); });
    }, function () { /* the select simply keeps its first option */ });
  }

  // Who wrote it: a display name, or "Deleted user"; staff accounts carry their role.
  function authorName(author) {
    var name = author && author.name ? author.name : GA.t('discussion.author.deleted');
    return author && author.role ? name + ' (' + GA.t('role.' + author.role) + ')' : name;
  }

  function flagList(flags) {
    return (flags || []).map(function (flag) { return GA.t('screen.' + flag); });
  }

  window.GA.forms = {
    fillCountries: fillCountries, authorName: authorName, flagList: flagList,
    byId: byId, fieldError: fieldError, clear: clear, showAlert: showAlert, handleError: handleError, busy: busy,
    richText: richText, option: option
  };
})();
