/* The Yarn Nest: accessible mobile navigation.
   Keep this file intentionally small so pages without a mobile menu do not
   produce null-element errors in the browser console. */
document.addEventListener('DOMContentLoaded', function () {
  const hamburger = document.getElementById('hamburger');
  const nav = document.getElementById('nav');

  if (!hamburger || !nav) return;

  hamburger.setAttribute('aria-controls', 'nav');
  hamburger.setAttribute('aria-expanded', 'false');
  if (!hamburger.hasAttribute('aria-label')) {
    hamburger.setAttribute('aria-label', 'Open navigation menu');
  }

  hamburger.addEventListener('click', function () {
    const isOpen = hamburger.classList.toggle('open');
    nav.classList.toggle('open', isOpen);
    hamburger.setAttribute('aria-expanded', String(isOpen));
    hamburger.setAttribute('aria-label', isOpen ? 'Close navigation menu' : 'Open navigation menu');
  });

  nav.querySelectorAll('.nav-dropdown > .nav-link').forEach(function (link) {
    link.addEventListener('click', function (event) {
      if (window.matchMedia('(max-width: 768px)').matches) {
        const item = link.parentElement;
        if (!item.classList.contains('dropdown-open')) {
          event.preventDefault();
          item.classList.add('dropdown-open');
        }
      }
    });
  });

  nav.querySelectorAll('a').forEach(function (link) {
    link.addEventListener('click', function () {
      hamburger.classList.remove('open');
      nav.classList.remove('open');
      hamburger.setAttribute('aria-expanded', 'false');
      hamburger.setAttribute('aria-label', 'Open navigation menu');
    });
  });
});

/* Track The Yarn Nest affiliate product clicks in the existing GA4 property. */
document.addEventListener('click', function (event) {
  const link = event.target && event.target.closest
    ? event.target.closest('a.shop-now-button, a.shop-button, a.yn-shop, a[href*="s.click.aliexpress.com"]')
    : null;

  if (!link) return;

  const card = link.closest('.affiliate-product-card, .product-cta, .product-card, .yn-product');
  const heading = card && card.querySelector('h3, h2, h4');
  const productName = heading ? heading.textContent.trim() : (link.getAttribute('aria-label') || link.textContent.trim() || 'AliExpress affiliate link');
  const pageTitle = document.title || '';
  const pagePath = window.location.pathname || '/';

  if (typeof window.gtag === 'function') {
    window.gtag('event', 'yarn_affiliate_click', {
      product_name: productName,
      page_title: pageTitle,
      page_path: pagePath,
      link_domain: 's.click.aliexpress.com'
    });
  }
}, true);



/* Load the shared article-search interface on pages using the site navigation script. */
(function(){var s=document.createElement('script');s.src='/js/search.js';s.defer=true;document.head.appendChild(s);})();
