# 🧶 The Yarn Nest

Crochet, knitting and yarn blog with affiliate product links. Live at https://www.theyarnnest.shop (static site: pure HTML, CSS and JavaScript, no build step).

## How it is organised
- `index.html`, `blog.html`, `about.html`, `contact.html`, `privacy.html`: main pages.
- One HTML file per article (hand-made articles plus `post-*.html` written by the automation).
- `css/`, `js/`: styles and small scripts (mobile menu, related articles, share buttons, newsletter, chat helper).
- `sitemap.xml`, `robots.txt`, `_headers`, `_redirects`: SEO and Cloudflare settings.

## Automatic posts
- `.github/workflows/auto-blog.yml` runs `generate_post.py` twice a day (10:00 and 18:00 Pakistan time).
- Keywords come from `keyword_bank.json`; only keywords that are owner-approved or verified are used. Used keywords are logged in `keyword_history.json`.
- Affiliate links come only from `affiliate_links.json` and are inserted by code, never written by the AI.
- Each run adds the article to `blog.html` and `sitemap.xml`, then `update_home.py` refreshes the "Latest Articles" section of `index.html`.
- Standard article reading text: body paragraphs and list items render at **22px** with **1.5 line-height**. Headings, captions, affiliate disclosures and interface controls keep their separate styles.
- `.github/workflows/daily-health-check.yml` checks every evening that two posts were published.

Secrets needed in GitHub: `GEMINI_API_KEY`, `PIXABAY_API_KEY`.

## Rules for editing
- Do not put API keys in website files.
- Affiliate links must keep `rel="sponsored nofollow noopener"` and the affiliate disclosure next to them.
- Do not touch the markers `<!-- LATEST-POSTS:START -->` / `<!-- LATEST-POSTS:END -->` in `index.html`; the script rewrites what is between them.
