// The discussion list: anyone can read; filters live in the address so a search can be shared.
(function () {
  'use strict';
  var GA = window.GA;
  var PAGE = 20;
  var F = null;
  var offset = 0;
  var requestId = 0;

  function $(id) { return document.getElementById(id); }

  function readAddress() {
    var params = new URLSearchParams(window.location.search);
    var page = parseInt(params.get('page') || '1', 10);
    return {
      category: params.get('category') || '', country: (params.get('country') || '').toUpperCase(),
      q: params.get('q') || '', page: page > 0 && page < 5000 ? page : 1
    };
  }

  function writeAddress(state) {
    var params = new URLSearchParams();
    if (state.category) params.set('category', state.category);
    if (state.country) params.set('country', state.country);
    if (state.q) params.set('q', state.q);
    if (state.page > 1) params.set('page', String(state.page));
    var qs = params.toString();
    if (window.history && window.history.replaceState) {
      window.history.replaceState(null, '', window.location.pathname + (qs ? '?' + qs : ''));
    }
  }

  function card(post) {
    var title = GA.el('h3', {}, [GA.el('a', { href: 'discussion.html?id=' + post.id, text: post.title })]);
    var meta = GA.el('p', { 'class': 'post-meta' });
    meta.appendChild(GA.el('span', { 'class': 'badge', text: GA.t('cat.' + post.category) }));
    if (post.country) meta.appendChild(GA.el('span', { 'class': 'badge', text: post.country.name }));
    meta.appendChild(document.createTextNode(' ' + GA.t('community.by', { name: F.authorName(post.author) }) + ' · ' + GA.formatDate(post.created_at) + ' · '));
    meta.appendChild(document.createTextNode(post.comment_count === 1 ? GA.t('community.comments.one') : GA.t('community.comments', { count: post.comment_count })));
    var li = GA.el('article', { 'class': 'card post-card' }, [title, meta, GA.el('p', { 'class': 'post-excerpt', text: post.excerpt || '' })]);
    li.appendChild(GA.el('a', { href: 'discussion.html?id=' + post.id, 'class': 'btn', text: GA.t('community.read') }));
    return li;
  }

  function load() {
    var state = { category: $('cf-category').value, country: $('cf-country').value, q: $('cf-q').value.trim(), page: offset / PAGE + 1 };
    writeAddress(state);
    var mine = ++requestId;
    $('community-status').textContent = GA.t('common.loading');
    $('community-error').textContent = '';
    GA.request('GET', '/community/posts', null, { category: state.category, country: state.country, q: state.q, limit: PAGE, offset: offset }).then(
      function (data) {
        if (mine !== requestId) return;
        var list = $('community-list');
        list.textContent = '';
        data.items.forEach(function (post) { list.appendChild(card(post)); });
        var filtered = !!(state.category || state.country || state.q);
        if (!data.total) {
          $('community-status').textContent = GA.t(filtered ? 'community.empty.filtered' : 'community.empty');
        } else {
          $('community-status').textContent = GA.t('community.count', { from: offset + 1, to: Math.min(offset + PAGE, data.total), total: data.total });
        }
        $('community-pager').hidden = data.total <= PAGE;
        $('pager-prev').disabled = offset === 0;
        $('pager-next').disabled = offset + PAGE >= data.total;
      },
      function (err) {
        if (mine !== requestId) return;
        $('community-list').textContent = '';
        $('community-status').textContent = '';
        GA.showError($('community-error'), err.code === 'network' ? GA.t('community.unavailable') : GA.errorText(err), load);
      }
    );
  }

  GA.ready.then(function () {
    F = GA.forms;
    F.richText($('community-rules'), GA.t('community.rules'), {
      guidelines: GA.el('a', { href: 'guidelines.html', text: GA.t('community.rules.link') })
    });
    var start = readAddress();
    offset = (start.page - 1) * PAGE;
    $('cf-q').value = start.q;

    GA.getSession().then(function (state) {
      if (!state.user) {
        var link = $('community-start');
        link.textContent = GA.t('community.signin_to_post');
        link.setAttribute('href', 'login.html?next=discussion-new.html');
      }
    });

    var categories = GA.request('GET', '/community/categories').then(function (data) {
      data.categories.forEach(function (name) { $('cf-category').appendChild(F.option(name, GA.t('cat.' + name))); });
      $('cf-category').value = start.category;
    }, function () { /* the list below reports the outage */ });
    var countries = F.fillCountries($('cf-country')).then(function () { $('cf-country').value = start.country; });

    Promise.all([categories, countries]).then(load);

    $('community-filter').addEventListener('submit', function (event) { event.preventDefault(); offset = 0; load(); });
    $('cf-clear').addEventListener('click', function () {
      $('cf-category').value = ''; $('cf-country').value = ''; $('cf-q').value = ''; offset = 0; load();
    });
    ['cf-category', 'cf-country'].forEach(function (id) { $(id).addEventListener('change', function () { offset = 0; load(); }); });
    $('pager-prev').addEventListener('click', function () { offset = Math.max(0, offset - PAGE); load(); window.scrollTo(0, 0); });
    $('pager-next').addEventListener('click', function () { offset += PAGE; load(); window.scrollTo(0, 0); });
  });
})();
