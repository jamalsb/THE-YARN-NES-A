/* The Yarn Nest - newsletter signup (Mailchimp). Added automatically under every article
   and above the footer on the home and blog pages. Subscribers go to the Mailchimp audience. */
(function () {
  'use strict';
  var SKIP = ['about', 'contact', 'download', 'privacy', '404'];
  var cur = location.pathname.replace(/\.html$/, '').replace(/\/+$/, '').split('/').pop().toLowerCase();
  if (SKIP.indexOf(cur) !== -1 || document.querySelector('.yn-news')) return;

  var HOST = 'https://shop.us19.list-manage.com/subscribe/';
  var QS = 'u=1ba934009a97d0314b129c1bb&id=47818d3880&f_id=0068bce7f0';
  var HONEYPOT = 'b_1ba934009a97d0314b129c1bb_47818d3880';

  var CSS =
    '.yn-news{margin:40px 0;padding:28px 22px;background:#fdf9f4;border:1px solid #e8e0d5;border-radius:14px;text-align:center;clear:both}' +
    '.yn-news h2{font-family:"Playfair Display",serif;font-size:24px;margin:0 0 6px;color:#332d2a}' +
    '.yn-news p{margin:0 0 16px;color:#7a6f68;font-size:14px}' +
    '.yn-news form{display:flex;flex-wrap:wrap;gap:10px;justify-content:center;max-width:460px;margin:0 auto}' +
    '.yn-news input[type=email]{flex:1 1 220px;min-width:0;height:46px;padding:0 16px;border:1px solid #d9cfc2;border-radius:999px;font:15px Poppins,sans-serif;background:#fff}' +
    '.yn-news input[type=email]:focus{outline:2px solid #c76b4a;outline-offset:1px}' +
    '.yn-news button{height:46px;padding:0 26px;border:0;border-radius:999px;background:#c76b4a;color:#fff;font:600 15px Poppins,sans-serif;cursor:pointer}' +
    '.yn-news button:hover{background:#a85336}.yn-news button:disabled{opacity:.6;cursor:wait}' +
    '.yn-news-msg{min-height:20px;margin-top:12px;font-size:14px}' +
    '.yn-news-msg.ok{color:#2e7d32}.yn-news-msg.err{color:#b3261e}' +
    '.yn-news small{display:block;margin-top:10px;color:#9a8f87;font-size:12px}';

  function build() {
    var box = document.createElement('section');
    box.className = 'yn-news';
    box.setAttribute('aria-label', 'Newsletter signup');
    box.innerHTML =
      '<h2>Join The Yarn Nest Newsletter 🧶</h2>' +
      '<p>New crochet guides and beginner tips, straight to your inbox.</p>' +
      '<form action="' + HOST + 'post?' + QS + '" method="post" target="_blank" novalidate>' +
        '<input type="email" name="EMAIL" placeholder="Your email address" aria-label="Email address" required autocomplete="email">' +
        '<div aria-hidden="true" style="position:absolute;left:-5000px"><input type="text" name="' + HONEYPOT + '" tabindex="-1" value=""></div>' +
        '<button type="submit">Subscribe</button>' +
      '</form>' +
      '<div class="yn-news-msg" role="status" aria-live="polite"></div>' +
      '<small>No spam. Unsubscribe anytime. <a href="/privacy#newsletter" style="text-decoration:underline">Privacy</a></small>';

    var form = box.querySelector('form');
    var input = form.querySelector('input[type=email]');
    var btn = form.querySelector('button');
    var msg = box.querySelector('.yn-news-msg');
    var timer, sc;

    function done(text, ok) {
      clearTimeout(timer);
      btn.disabled = false;
      msg.className = 'yn-news-msg ' + (ok ? 'ok' : 'err');
      msg.textContent = text;
      if (sc && sc.parentNode) sc.parentNode.removeChild(sc);
      window.ynNewsCb = function () {};
    }

    form.addEventListener('submit', function (e) {
      var email = input.value.trim();
      if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
        e.preventDefault(); done('Please enter a valid email address.', false); input.focus(); return;
      }
      e.preventDefault();
      btn.disabled = true; msg.className = 'yn-news-msg'; msg.textContent = 'Subscribing...';
      window.ynNewsCb = function (res) {
        if (res && res.result === 'success') { form.style.display = 'none'; done('Thank you! Please check your email to confirm your subscription.', true); }
        else {
          var t = document.createElement('div'); t.innerHTML = (res && res.msg) || '';
          var text = (t.textContent || '').replace(/^\d+\s*-\s*/, '').trim();
          done(/already subscribed/i.test(text) ? 'You are already subscribed. Thank you!' : (text || 'Something went wrong. Please try again.'), false);
        }
      };
      sc = document.createElement('script');
      sc.src = HOST + 'post-json?' + QS + '&EMAIL=' + encodeURIComponent(email) + '&' + HONEYPOT + '=&c=ynNewsCb';
      sc.onerror = function () { done('Could not subscribe right now. Please try again in a moment.', false); };
      timer = setTimeout(function () { done('This is taking too long. Please try again.', false); }, 12000);
      document.body.appendChild(sc);
    });
    return box;
  }

  function init() {
    var st = document.createElement('style'); st.textContent = CSS; document.head.appendChild(st);
    var box = build();
    var article = document.querySelector('article:not(.blog-card)');
    if (article) { article.parentNode.insertBefore(box, article.nextSibling); return; }
    var footer = document.querySelector('footer');
    if (footer) { footer.parentNode.insertBefore(box, footer); return; }
    document.body.appendChild(box);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
