// One discussion: the post, its reactions, the comment thread, and the tools for the person who wrote it
// and for moderators. All user text is placed with textContent; links in it are never clickable.
(function () {
  'use strict';
  var GA = window.GA;
  var F = null;
  var postId = 0;
  var viewer = null;      // the signed-in person (own account view) or null
  var canWrite = false;
  var isStaff = false;
  var counter = 0;

  function $(id) { return document.getElementById(id); }
  function uid(prefix) { counter += 1; return prefix + '-' + counter; }
  function say(message) {
    var line = $('d-action-status');
    line.textContent = '';
    window.setTimeout(function () { line.textContent = message; }, 30);
  }

  // ------------------------------------------------------------------------------ small building blocks
  function button(label, className, onClick) {
    var b = GA.el('button', { type: 'button', 'class': className || 'btn', text: label });
    if (onClick) b.addEventListener('click', onClick);
    return b;
  }

  function fieldBox(id, labelText, control, hint) {
    var box = GA.el('div', { 'class': 'field' }, [GA.el('label', { 'for': id, text: labelText }), control]);
    if (hint) box.appendChild(GA.el('p', { 'class': 'hint', text: hint }));
    box.appendChild(GA.el('p', { 'class': 'field-error', id: id + '-error', hidden: '' }));
    return box;
  }

  function textarea(id, rows, max, value) {
    var area = GA.el('textarea', { id: id, rows: String(rows), maxlength: String(max) });
    area.value = value || '';
    return area;
  }

  // A small form with the same "please read this first" step the posting page has.
  // `send(confirm)` returns a promise; `done(result)` runs on success.
  function makeForm(opts) {
    var id = uid(opts.prefix);
    var form = GA.el('form', { 'class': 'inline-form form-card', id: id, novalidate: '' });
    form.appendChild(GA.el('div', { 'class': 'alert form-alert', id: id + '-alert', role: 'alert', tabindex: '-1', hidden: '' }));
    var confirmed = false;
    var fields = opts.fields(id);
    fields.forEach(function (node) { form.appendChild(node); });

    var warning = GA.el('div', { 'class': 'alert screen-warning', role: 'alert', tabindex: '-1', hidden: '' });
    var list = GA.el('ul', { 'class': 'plain-list' });
    var anyway = button(GA.t('screen.confirm'), 'btn btn-primary');
    var back = button(GA.t('screen.edit'), 'btn');
    warning.appendChild(GA.el('p', {}, [GA.el('strong', { text: GA.t('screen.title') })]));
    warning.appendChild(list);
    warning.appendChild(GA.el('p', {}, [anyway, document.createTextNode(' '), back]));
    form.appendChild(warning);

    var submit = GA.el('button', { type: 'submit', 'class': 'btn btn-primary', text: opts.submitText });
    var row = GA.el('p', {}, [submit]);
    if (opts.onCancel) {
      row.appendChild(document.createTextNode(' '));
      row.appendChild(button(opts.cancelText || GA.t('common.cancel'), 'btn', opts.onCancel));
    }
    form.appendChild(row);

    function hideWarning() { warning.hidden = true; submit.hidden = false; confirmed = false; }
    function run() {
      F.clear(form);
      var problem = opts.check ? opts.check(id) : null;
      if (problem) { F.fieldError(problem.field, problem.message); document.getElementById(problem.field).focus(); return; }
      [submit, anyway].forEach(function (b) { F.busy(b, true); });
      opts.send(confirmed).then(function (result) {
        opts.done(result, form);
      }, function (err) {
        [submit, anyway].forEach(function (b) { F.busy(b, false); });
        if (err.code === 'needs_confirmation') {
          list.textContent = '';
          F.flagList(err.flags).forEach(function (text) { list.appendChild(GA.el('li', { text: text })); });
          confirmed = false;
          submit.hidden = true;
          warning.hidden = false;
          warning.focus();
          return;
        }
        hideWarning();
        F.handleError(form, err, opts.fieldMap);
      });
    }
    form.addEventListener('submit', function (event) { event.preventDefault(); confirmed = false; run(); });
    anyway.addEventListener('click', function () { confirmed = true; run(); });
    back.addEventListener('click', function () { hideWarning(); var first = form.querySelector('textarea, input'); if (first) first.focus(); });
    form.addEventListener('input', function () { if (!warning.hidden) hideWarning(); });
    return form;
  }

  // ---------------------------------------------------------------------------------------- reactions
  function reactionBar(kind, item, host, focusType) {
    host.textContent = '';
    var usable = viewer && canWrite && !item.is_mine && item.status === 'published';
    ['helpful', 'insightful', 'supportive'].forEach(function (type) {
      var label = GA.t('discussion.react', { reaction: GA.t('reaction.' + type), count: item.reactions[type] || 0 });
      var b = GA.el('button', { type: 'button', 'class': 'btn', 'aria-pressed': item.my_reaction === type ? 'true' : 'false', text: label });
      if (!usable) {
        b.disabled = true;
        if (!viewer) b.setAttribute('title', GA.t('discussion.reaction.signin'));
      }
      b.addEventListener('click', function () {
        var removing = item.my_reaction === type;
        var call = removing ? GA.request('DELETE', '/community/' + kind + 's/' + item.id + '/reaction')
          : GA.request('PUT', '/community/' + kind + 's/' + item.id + '/reaction', { reaction: type });
        call.then(function () {
          if (item.my_reaction) item.reactions[item.my_reaction] = Math.max(0, (item.reactions[item.my_reaction] || 0) - 1);
          if (removing) { item.my_reaction = null; } else { item.my_reaction = type; item.reactions[type] = (item.reactions[type] || 0) + 1; }
          reactionBar(kind, item, host, type);
          say(GA.t('discussion.reaction.saved'));
        }, function (err) { say(GA.errorText(err)); });
      });
      b.setAttribute('data-reaction', type);
      host.appendChild(b);
      if (focusType === type) b.focus();
    });
  }

  // ---------------------------------------------------------------------------------- report and moderate
  function reportForm(kind, item, host, after) {
    var form = makeForm({
      prefix: 'report', submitText: GA.t('discussion.report.submit'), cancelText: GA.t('discussion.report.cancel'),
      onCancel: function () { host.textContent = ''; after(); },
      fields: function (id) {
        var select = GA.el('select', { id: id + '-reason' });
        ['hate_or_harassment', 'threat_or_violence', 'misinformation', 'spam_or_fraud', 'privacy_or_doxxing', 'off_topic', 'other'].forEach(function (r) {
          select.appendChild(F.option(r, GA.t('reason.' + r)));
        });
        return [fieldBox(id + '-reason', GA.t('discussion.report.reason'), select),
          fieldBox(id + '-details', GA.t('discussion.report.details'), textarea(id + '-details', 3, 500, ''))];
      },
      send: function () {
        var id = form.id;
        return GA.request('POST', '/community/' + kind + 's/' + item.id + '/reports',
          { reason: $(id + '-reason').value, details: $(id + '-details').value.trim() || null });
      },
      done: function () { host.textContent = ''; say(GA.t('discussion.report.sent')); after(); },
      fieldMap: {}
    });
    host.textContent = '';
    form.insertBefore(GA.el('h3', { text: GA.t('discussion.report.title') }), form.firstChild);
    host.appendChild(form);
    $(form.id + '-reason').focus();
  }

  function moderateForm(kind, item, host, reload) {
    var actions = item.status === 'held' ? ['approve', 'hide', 'remove'] : item.status === 'published' ? ['hide', 'remove'] : ['restore'];
    if (item.status === 'deleted_by_author') { return null; }
    var form = makeForm({
      prefix: 'mod', submitText: GA.t('discussion.mod.submit'), onCancel: host ? function () { host.textContent = ''; } : null,
      fields: function (id) {
        var select = GA.el('select', { id: id + '-action' });
        actions.forEach(function (a) { select.appendChild(F.option(a, GA.t('action.' + a))); });
        return [fieldBox(id + '-action', GA.t('mod.person.action'), select),
          fieldBox(id + '-reason', GA.t('discussion.mod.reason'), textarea(id + '-reason', 3, 500, ''))];
      },
      check: function (id) { return $(id + '-reason').value.trim().length < 5 ? { field: id + '-reason', message: GA.t('err.reason_required') } : null; },
      send: function () {
        var id = form.id;
        return GA.request('POST', '/moderation/content/' + kind + '/' + item.id + '/action', { action: $(id + '-action').value, reason: $(id + '-reason').value.trim() });
      },
      done: function () { say(GA.t('discussion.mod.done')); reload(); },
      fieldMap: { reason_required: null }
    });
    return form;
  }

  // ---------------------------------------------------------------------------------------- the post
  var current = null;

  function renderPost(post) {
    current = post;
    $('d-title').textContent = post.title || GA.t('discussion.title.loading');
    if (post.title) document.title = post.title + ' – ' + GA.t('site.name');
    var meta = $('d-meta');
    meta.textContent = '';
    meta.appendChild(GA.el('span', { 'class': 'badge', text: GA.t('cat.' + post.category) }));
    if (post.country) meta.appendChild(GA.el('span', { 'class': 'badge', text: GA.t('discussion.country', { name: post.country.name }) }));
    if (post.is_mine) meta.appendChild(GA.el('span', { 'class': 'badge', text: GA.t('discussion.badge.mine') }));
    meta.appendChild(document.createTextNode(' ' + GA.t('community.by', { name: F.authorName(post.author) }) + ' · ' + GA.t('discussion.posted', { date: GA.formatDate(post.created_at) })));
    if (post.edited_at) meta.appendChild(document.createTextNode(' · ' + GA.t('discussion.edited', { date: GA.formatDate(post.edited_at) })));

    var status = $('d-status');
    if (post.status !== 'published') {
      status.textContent = GA.t('discussion.status.banner', { status: GA.t('modstatus.' + post.status) });
      status.hidden = false;
    } else {
      status.hidden = true;
    }
    $('d-body').textContent = post.content != null ? post.content
      : GA.t(post.status === 'deleted_by_author' ? 'discussion.post.deleted' : 'discussion.post.unavailable');
    reactionBar('post', post, $('d-reactions'));
    $('d-reactions').hidden = post.status !== 'published';

    var actions = $('d-actions');
    var forms = $('d-forms');
    actions.textContent = '';
    forms.textContent = '';
    if (post.is_mine && (post.status === 'published' || post.status === 'held')) {
      actions.appendChild(button(GA.t('common.edit'), 'btn', function () { editPostForm(post); }));
      actions.appendChild(button(GA.t('discussion.delete'), 'btn btn-danger', function () { deleteConfirm('post', post, forms); }));
    } else if (post.is_mine && post.status === 'hidden') {
      actions.appendChild(GA.el('a', { 'class': 'btn', href: 'account.html', text: GA.t('nav.account.short') }));
    }
    if (viewer && canWrite && !post.is_mine && post.status === 'published') {
      actions.appendChild(button(GA.t('common.report'), 'btn', function () { reportForm('post', post, forms, function () { renderPost(current); }); }));
    }

    var staffBox = $('d-mod');
    var staffForm = isStaff && !post.is_mine ? moderateForm('post', post, null, load) : null;
    staffBox.hidden = !staffForm;
    if (staffForm) {
      $('d-mod-flags').textContent = (post.screen_flags && post.screen_flags.length) ? GA.t('discussion.mod.flags', { flags: F.flagList(post.screen_flags).join(' ') }) : '';
      $('d-mod-form').textContent = '';
      $('d-mod-form').appendChild(staffForm);
    }
  }

  function editPostForm(post) {
    var forms = $('d-forms');
    var form = makeForm({
      prefix: 'edit-post', submitText: GA.t('discussion.edit.save'), cancelText: GA.t('discussion.edit.cancel'),
      onCancel: function () { forms.textContent = ''; $('d-actions').querySelector('button').focus(); },
      fields: function (id) {
        var title = GA.el('input', { id: id + '-title', type: 'text', maxlength: '150', autocomplete: 'off' });
        title.value = post.title;
        return [fieldBox(id + '-title', GA.t('post.new.field.title'), title),
          fieldBox(id + '-content', GA.t('post.new.field.content'), textarea(id + '-content', 8, 10000, post.content))];
      },
      check: function (id) {
        if (!$(id + '-title').value.trim()) return { field: id + '-title', message: GA.t('err.required') };
        if (!$(id + '-content').value.trim()) return { field: id + '-content', message: GA.t('err.required') };
        return null;
      },
      send: function (confirm) {
        return GA.request('PUT', '/community/posts/' + post.id, { title: $(form.id + '-title').value, content: $(form.id + '-content').value, confirm: confirm });
      },
      done: function (data) { say(GA.t('common.done')); load(); },
      fieldMap: { title_invalid: null, content_invalid: null }
    });
    forms.textContent = '';
    forms.appendChild(form);
    $(form.id + '-title').focus();
  }

  // Deleting asks a second time, inline, so no browser pop-up is involved.
  function deleteConfirm(kind, item, host) {
    host.textContent = '';
    var box = GA.el('div', { 'class': 'alert', role: 'alert', tabindex: '-1' });
    box.appendChild(GA.el('p', { text: GA.t('discussion.delete.confirm') }));
    var yes = button(GA.t('discussion.delete.yes'), 'btn btn-danger', function () {
      F.busy(yes, true);
      GA.request('DELETE', '/community/' + kind + 's/' + item.id).then(
        function () { say(GA.t('discussion.deleted')); load(); },
        function (err) { F.busy(yes, false); say(GA.errorText(err)); }
      );
    });
    box.appendChild(yes);
    box.appendChild(document.createTextNode(' '));
    box.appendChild(button(GA.t('common.cancel'), 'btn', function () { host.textContent = ''; }));
    host.appendChild(box);
    box.focus();
  }

  // -------------------------------------------------------------------------------------------- comments
  function commentNode(c, depth, byParent) {
    var node = GA.el('div', { 'class': 'comment', id: 'c-' + c.id, 'data-depth': String(depth), tabindex: '-1' });
    var shown = c.content != null;
    var meta = GA.el('p', { 'class': 'post-meta' });
    if (shown) {
      meta.appendChild(document.createTextNode(F.authorName(c.author) + (c.is_mine ? ' ' + GA.t('discussion.comment.mine') : '') + ' · ' + GA.formatDate(c.created_at)));
      if (c.edited_at) meta.appendChild(document.createTextNode(' · ' + GA.t('discussion.edited', { date: GA.formatDate(c.edited_at) })));
    }
    if (c.status !== 'published') meta.appendChild(GA.el('span', { 'class': 'badge ' + (c.status === 'held' ? 'badge-warn' : ''), text: GA.t('modstatus.' + c.status) }));
    node.appendChild(meta);

    if (!shown) {
      node.appendChild(GA.el('p', { 'class': 'comment-body comment-gone', text: GA.t(c.status === 'deleted_by_author' ? 'discussion.comments.deleted' : 'discussion.comments.hidden') }));
    } else {
      node.appendChild(GA.el('p', { 'class': 'comment-body', text: c.content }));
      if (c.status === 'published') {
        var bar = GA.el('div', { 'class': 'reactions', role: 'group', 'aria-label': GA.t('discussion.reactions') });
        reactionBar('comment', c, bar);
        node.appendChild(bar);
      }
    }

    var tools = GA.el('div', { 'class': 'post-actions' });
    var forms = GA.el('div', {});
    if (shown && c.is_mine && (c.status === 'published' || c.status === 'held')) {
      tools.appendChild(button(GA.t('common.edit'), 'btn', function () { editCommentForm(c, forms); }));
      tools.appendChild(button(GA.t('discussion.delete'), 'btn btn-danger', function () { deleteConfirm('comment', c, forms); }));
    }
    if (c.status === 'published' && viewer && canWrite && depth < 3 && current.status === 'published') {
      tools.appendChild(button(GA.t('common.reply'), 'btn', function () { replyForm(c, forms); }));
    }
    if (c.status === 'published' && viewer && canWrite && !c.is_mine) {
      tools.appendChild(button(GA.t('common.report'), 'btn', function () { reportForm('comment', c, forms, function () { /* nothing else to refresh */ }); }));
    }
    if (isStaff && !c.is_mine && c.status !== 'deleted_by_author') {
      tools.appendChild(button(GA.t('discussion.moderate'), 'btn', function () {
        forms.textContent = '';
        var f = moderateForm('comment', c, forms, load);
        if (f) { forms.appendChild(f); f.querySelector('select').focus(); }
      }));
    }
    node.appendChild(tools);
    node.appendChild(forms);
    (byParent[c.id] || []).forEach(function (child) { node.appendChild(commentNode(child, depth + 1, byParent)); });
    return node;
  }

  function renderComments(comments) {
    var host = $('d-comments');
    host.textContent = '';
    if (!comments.length) { host.appendChild(GA.el('p', { text: GA.t('discussion.comments.none') })); return; }
    var byParent = {};
    comments.forEach(function (c) { var key = c.parent_id || 0; (byParent[key] = byParent[key] || []).push(c); });
    (byParent[0] || []).forEach(function (c) { host.appendChild(commentNode(c, 1, byParent)); });
  }

  function newCommentBox() {
    var host = $('d-comment-box');
    host.textContent = '';
    if (current.status !== 'published') return;
    if (!viewer) {
      host.appendChild(GA.el('p', {}, [document.createTextNode(GA.t('discussion.comment.signin') + ' '),
        GA.el('a', { href: 'login.html?next=discussion.html%3Fid%3D' + postId, text: GA.t('common.signin_link') })]));
      return;
    }
    if (viewer.status !== 'active') { host.appendChild(GA.el('p', { text: GA.t('discussion.comment.restricted') })); return; }
    if (viewer.needs_verification) { host.appendChild(GA.el('p', { text: GA.t('discussion.comment.verify') })); return; }
    host.appendChild(GA.el('h3', { text: GA.t('discussion.comment.add') }));
    var form = makeForm({
      prefix: 'new-comment', submitText: GA.t('discussion.comment.submit'),
      fields: function (id) { return [fieldBox(id + '-text', GA.t('discussion.comment.label'), textarea(id + '-text', 4, 3000, ''))]; },
      check: function (id) { return $(id + '-text').value.trim().length < 2 ? { field: id + '-text', message: GA.t('err.comment_invalid') } : null; },
      send: function (confirm) { return GA.request('POST', '/community/posts/' + postId + '/comments', { content: $(form.id + '-text').value, confirm: confirm }); },
      done: function (data) { say(data.comment.status === 'held' ? GA.t('screen.held') : GA.t('discussion.comment.posted')); load('c-' + data.comment.id); },
      fieldMap: { comment_invalid: null }
    });
    host.appendChild(form);
  }

  function replyForm(c, host) {
    host.textContent = '';
    var form = makeForm({
      prefix: 'reply', submitText: GA.t('discussion.comment.submit'), onCancel: function () { host.textContent = ''; },
      fields: function (id) { return [fieldBox(id + '-text', GA.t('discussion.comment.reply_to', { name: F.authorName(c.author) }), textarea(id + '-text', 3, 3000, ''))]; },
      check: function (id) { return $(id + '-text').value.trim().length < 2 ? { field: id + '-text', message: GA.t('err.comment_invalid') } : null; },
      send: function (confirm) { return GA.request('POST', '/community/posts/' + postId + '/comments', { content: $(form.id + '-text').value, parent_id: c.id, confirm: confirm }); },
      done: function (data) { say(data.comment.status === 'held' ? GA.t('screen.held') : GA.t('discussion.comment.posted')); load('c-' + data.comment.id); },
      fieldMap: { comment_invalid: null }
    });
    host.appendChild(form);
    $(form.id + '-text').focus();
  }

  function editCommentForm(c, host) {
    host.textContent = '';
    var form = makeForm({
      prefix: 'edit-comment', submitText: GA.t('discussion.edit.save'), cancelText: GA.t('discussion.edit.cancel'), onCancel: function () { host.textContent = ''; },
      fields: function (id) { return [fieldBox(id + '-text', GA.t('discussion.comment.label'), textarea(id + '-text', 4, 3000, c.content))]; },
      check: function (id) { return $(id + '-text').value.trim().length < 2 ? { field: id + '-text', message: GA.t('err.comment_invalid') } : null; },
      send: function (confirm) { return GA.request('PUT', '/community/comments/' + c.id, { content: $(form.id + '-text').value, confirm: confirm }); },
      done: function () { say(GA.t('common.done')); load('c-' + c.id); },
      fieldMap: { comment_invalid: null }
    });
    host.appendChild(form);
    $(form.id + '-text').focus();
  }

  // ----------------------------------------------------------------------------------------------- loading
  function load(focusId) {
    return GA.request('GET', '/community/posts/' + postId).then(function (data) {
      $('d-error').textContent = '';
      $('d-content').hidden = false;
      renderPost(data.post);
      renderComments(data.comments);
      newCommentBox();
      if (focusId && $(focusId)) $(focusId).focus();
    }, function (err) {
      $('d-content').hidden = true;
      $('d-title').textContent = GA.t('discussion.title.loading');
      if (err.status === 404) $('d-error').appendChild(GA.el('p', { 'class': 'alert', role: 'alert', text: GA.t('discussion.missing') }));
      else GA.showError($('d-error'), err.code === 'network' ? GA.t('community.unavailable') : GA.errorText(err), function () { load(); });
    });
  }

  GA.ready.then(function () {
    F = GA.forms;
    var raw = new URLSearchParams(window.location.search).get('id') || '';
    postId = /^[0-9]{1,10}$/.test(raw) ? parseInt(raw, 10) : 0;
    if (!postId) { $('d-error').appendChild(GA.el('p', { 'class': 'alert', role: 'alert', text: GA.t('discussion.missing') })); return; }
    GA.getSession().then(function (state) {
      viewer = state.user;
      canWrite = !!(viewer && viewer.can_write);
      isStaff = !!(viewer && viewer.status === 'active' && (viewer.role === 'moderator' || viewer.role === 'admin'));
      load();
    });
  });
})();
