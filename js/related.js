/* The Yarn Nest - automatic "Related Articles" block.
   Reads the cards on blog.html, picks the 3 most similar articles by title and shows them
   under the current article. New posts are picked up automatically; nothing to edit per page. */
(function () {
  'use strict';
  var SKIP = ['', 'index', 'blog', 'about', 'contact', 'download', 'privacy', '404'];
  var cur = location.pathname.replace(/\.html$/, '').replace(/\/+$/, '').split('/').pop().toLowerCase();
  if (SKIP.indexOf(cur) !== -1 || document.querySelector('.yn-related')) return;

  var STOP = ['the','and','for','with','your','how','what','best','guide','easy','beginner','beginners','ideas','simple','from','that','this','you','are','can','into'];
  function words(s) {
    return (s.toLowerCase().match(/[a-z]{3,}/g) || []).filter(function (w) { return STOP.indexOf(w) === -1; });
  }
  function slug(href) {
    try { return new URL(href, location.href).pathname.replace(/\.html$/, '').replace(/\/+$/, '').split('/').pop().toLowerCase(); }
    catch (e) { return ''; }
  }
  function load(urls, i) {
    if (i >= urls.length) return Promise.reject();
    return fetch(urls[i]).then(function (r) { if (!r.ok) throw 0; return r.text(); })
      .catch(function () { return load(urls, i + 1); });
  }

  function run(html) {
    var doc = new DOMParser().parseFromString(html, 'text/html');
    var cards = doc.querySelectorAll('.blog-card');
    var h1 = document.querySelector('h1');
    var mine = words((h1 ? h1.textContent : document.title) + ' ' + cur.replace(/-/g, ' '));
    var items = [];
    cards.forEach(function (c, idx) {
      var a = c.querySelector('h3 a, a');
      if (!a) return;
      var href = a.getAttribute('href');
      if (!href || slug(href) === cur) return;
      var title = a.textContent.replace(/\s+/g, ' ').trim();
      var img = c.querySelector('img');
      var score = 0, tw = words(title);
      tw.forEach(function (w) { if (mine.indexOf(w) !== -1) score++; });
      items.push({ href: new URL(href, new URL('/', location.href)).href, title: title, img: img ? img.getAttribute('src') : '', score: score, idx: idx });
    });
    if (!items.length) return;
    items.sort(function (a, b) { return b.score - a.score || b.idx - a.idx; });
    var top = items.slice(0, 3);

    var box = document.createElement('section');
    box.className = 'yn-related';
    box.setAttribute('aria-label', 'Related articles');
    var h = document.createElement('h2'); h.textContent = 'You May Also Like'; box.appendChild(h);
    var grid = document.createElement('div'); grid.className = 'yn-related-grid';
    top.forEach(function (it) {
      var a = document.createElement('a'); a.className = 'yn-related-card'; a.href = it.href;
      if (it.img) {
        var im = document.createElement('img'); im.loading = 'lazy'; im.alt = '';
        im.src = new URL(it.img, new URL('/', location.href)).href; a.appendChild(im);
      }
      var s = document.createElement('span'); s.textContent = it.title; a.appendChild(s);
      grid.appendChild(a);
    });
    box.appendChild(grid);

    var st = document.createElement('style');
    st.textContent =
      '.yn-related{margin:40px 0 10px;clear:both}' +
      '.yn-related h2{font-family:"Playfair Display",serif;font-size:22px;margin:0 0 14px}' +
      '.yn-related-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:14px}' +
      '.yn-related-card{display:block;background:#fff;border:1px solid #e8e0d5;border-radius:12px;overflow:hidden;color:#332d2a;text-decoration:none;transition:transform .15s,box-shadow .15s}' +
      '.yn-related-card:hover{transform:translateY(-3px);box-shadow:0 6px 16px rgba(0,0,0,.08)}' +
      '.yn-related-card img{width:100%;height:130px;object-fit:cover;border-radius:0;display:block}' +
      '.yn-related-card span{display:block;padding:12px 14px;font:600 14px/1.4 Poppins,sans-serif}';
    document.head.appendChild(st);

    var anchor = document.querySelector('article:not(.blog-card)');
    if (anchor) anchor.parentNode.insertBefore(box, anchor.nextSibling);
    else { var m = document.querySelector('main') || document.body; m.appendChild(box); }
  }

  function init() { load(['/blog', '/blog.html', 'blog.html'], 0).then(run).catch(function () {}); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
