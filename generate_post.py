import os, re, json, time, random, datetime
from pathlib import Path
from html import escape, unescape
from html.parser import HTMLParser
import requests
from google import genai
from PIL import Image, ImageOps
from affiliate import pick_links, render_block

ROOT = Path(__file__).resolve().parent
client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
PIXABAY_KEY = os.environ.get("PIXABAY_API_KEY", "")

class Extractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
    def handle_data(self, data):
        self.parts.append(data)

def plain(html):
    parser = Extractor()
    parser.feed(html)
    return re.sub(r"\s+", " ", unescape(" ".join(parser.parts))).strip()

def pixabay_image(search_query):
    if not PIXABAY_KEY:
        raise RuntimeError("PIXABAY_API_KEY is missing. Refusing to publish an article without its required image.")
    cache_key = re.sub(r"[^a-z0-9]+", "-", search_query.lower()).strip("-")[:60] or "yarn-crafts"
    cache = ROOT / ".cache" / f"pixabay-{cache_key}.json"
    data = None
    if cache.exists():
        try:
            old = json.loads(cache.read_text(encoding="utf-8"))
            if time.time() - old["saved"] < 86400:
                data = old["data"]
        except Exception:
            data = None
    if data is None:
        r = requests.get("https://pixabay.com/api/", params={
            "key": PIXABAY_KEY, "q": search_query,
            "image_type": "photo", "safesearch": "true", "per_page": 50,
            "order": "popular"
        }, timeout=30)
        r.raise_for_status()
        data = r.json()
        if not data.get("hits"):
            raise RuntimeError("Pixabay returned no images.")
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"saved": time.time(), "data": data}), encoding="utf-8")

    # Read attribution URLs already used by published pages so a cached Pixabay
    # result cannot be selected again for another post.
    used_urls = set()
    for html_file in ROOT.glob("*.html"):
        try:
            html = html_file.read_text(encoding="utf-8")
            used_urls.update(re.findall(
                r'href="(https?://(?:www\.)?pixabay\.com/[^"]+)',
                html, re.I
            ))
        except OSError:
            continue

    available = [
        hit for hit in data.get("hits", [])
        if hit.get("pageURL") and hit.get("webformatURL")
        and hit.get("pageURL") not in used_urls
    ]
    if not available:
        raise RuntimeError(
            "No unused Pixabay images remain in the cached results. "
            "Refresh the Pixabay cache or expand the search before generating another post."
        )
    relevant_terms = {"yarn", "crochet", "knitting", "wool", "fiber", "fibre", "craft", "needlework", "thread", "sewing"}
    relevant = []
    for candidate in available:
        tags = set(re.findall(r"[a-z]+", (candidate.get("tags") or "").lower()))
        if tags.intersection(relevant_terms):
            relevant.append(candidate)
    if not relevant:
        raise RuntimeError(
            "No clearly relevant craft image was found in the Pixabay results. "
            "No post was published; refine the image search before retrying."
        )
    # Pixabay's relevance-ranked results are safer than choosing a random hit.
    hit = relevant[0]
    image_url, credit_url = hit.get("webformatURL"), hit.get("pageURL")
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d-%H%M%S")
    folder = ROOT / "images"
    folder.mkdir(exist_ok=True)
    name = f"yarn-craft-{stamp}.jpg"
    response = requests.get(image_url, timeout=45)
    response.raise_for_status()
    (folder / name).write_bytes(response.content)
    return "images/" + name, credit_url


def compress_image(relative_path, max_width=1400, quality=78):
    """Resize and optimize a downloaded image while preserving a clear article image."""
    image_path = ROOT / relative_path
    with Image.open(image_path) as source:
        image = ImageOps.exif_transpose(source).convert("RGB")
        if image.width > max_width:
            new_height = round(image.height * max_width / image.width)
            image = image.resize((max_width, new_height), Image.Resampling.LANCZOS)
        image.save(image_path, format="JPEG", quality=quality, optimize=True, progressive=True)
    final_size = image_path.stat().st_size
    if final_size <= 0:
        raise RuntimeError("Image compression produced an empty file.")
    print(f"Compressed image: {relative_path} ({final_size:,} bytes)")
    return final_size

FREE_API_URL = "https://api.apisfreellm.com/v1/chat/completions"
FREE_API_MODEL = "free-ai"
GEMINI_MODEL = "gemini-3.8-flash"


def is_temporary_error(exc):
    status = getattr(exc, "status_code", None)
    message = str(exc)
    return status in (429, 500, 502, 503, 504) or any(
        code in message for code in ("429", "500", "502", "503", "504")
    )


def generate_with_gemini(prompt, attempts=4):
    """Primary writer. Retries short Gemini capacity errors, then raises."""
    for attempt in range(attempts):
        try:
            response = client.models.generate_content(model=GEMINI_MODEL, contents=prompt)
            if response is not None and response.text:
                return response.text
            raise RuntimeError("Gemini returned an empty article.")
        except Exception as exc:
            if not is_temporary_error(exc) or attempt == attempts - 1:
                raise
            delay = min(30, 5 * (2 ** attempt))
            print(f"Gemini temporarily unavailable; retry {attempt + 1}/{attempts - 1} in {delay}s: {exc}")
            time.sleep(delay)


def generate_with_free_api(prompt, attempts=3):
    """Backup writer: the free keyless chat API (10,000 requests/day). Used only if Gemini fails."""
    last = None
    for attempt in range(attempts):
        try:
            res = requests.post(
                FREE_API_URL,
                json={"model": FREE_API_MODEL, "messages": [{"role": "user", "content": prompt}], "max_tokens": 4000},
                timeout=180,
            )
            data = res.json() if res.content else {}
            choices = data.get("choices") or []
            text = ((choices[0].get("message") or {}).get("content") or "").strip() if choices else ""
            if res.ok and text:
                return text
            last = RuntimeError((data.get("error") or {}).get("message") or f"HTTP {res.status_code}")
            if res.status_code not in (429, 500, 502, 503, 504) and res.ok is False:
                raise last
        except requests.RequestException as exc:
            last = exc
        if attempt < attempts - 1:
            delay = 10 * (attempt + 1)
            print(f"Backup writer temporarily unavailable; retry {attempt + 1}/{attempts - 1} in {delay}s: {last}")
            time.sleep(delay)
    raise RuntimeError(f"Backup writer failed: {last}")


def generate_article_text(prompt):
    try:
        text = generate_with_gemini(prompt)
        print("Article written by: Gemini")
        return text
    except Exception as gemini_exc:
        print(f"Gemini failed ({gemini_exc}). Trying the backup writer.")
        try:
            text = generate_with_free_api(prompt)
        except Exception as backup_exc:
            raise RuntimeError(f"Both writers failed. Gemini: {gemini_exc} | Backup: {backup_exc}")
        print("Article written by: backup writer (free API)")
        return text


def editorial_review_article(article, primary_keyword, secondary_keywords, knowledge_base):
    """Run a separate AI editorial-review pass; this is not represented as human review."""
    review_prompt = f"""You are the independent editorial reviewer for The Yarn Nest, a practical crochet and yarn publication.
Review and improve the draft below before it can be published.

PRIMARY KEYWORD: {primary_keyword}
RELATED TERMS: {", ".join(secondary_keywords)}

EDITORIAL REVIEW REQUIREMENTS:
- Preserve accurate, useful information and improve clarity, flow, natural wording, and reader usefulness.
- Remove generic filler, repeated points, robotic transitions, exaggerated claims, and unnecessary keyword repetition.
- Make the opening answer the reader's likely question quickly.
- Ensure each section gives topic-specific information, practical decision help, examples, or steps rather than vague advice.
- Check that the draft genuinely covers the important sub-questions implied by the search intent, not just the headline topic.
- Add cautions or troubleshooting only when supported by the reference knowledge or established craft knowledge.
- Never invent personal experience, testing, quotes, reviews, measurements, customer stories, or credentials.
- Never imply that the publisher personally made or tested a project or product.
- Never invent product specifications, prices, availability, safety claims, or citations.
- If a factual claim is uncertain, qualify it or tell readers to check the yarn label, pattern, or manufacturer.
- Keep crochet, knitting, and other crafts technically distinct.
- Retain a useful FAQ with 3-5 distinct questions and answers.
- Preserve all 4-5 contextual internal article links from the draft, including exact href values and meaningful anchor text. Do not remove or invent links.
- Where the topic benefits from it, preserve practical tools such as size charts, comparison tables, worked calculations, checklists, step-by-step patterns, decision guides, and troubleshooting tables. Include only those that are accurate and useful for this particular topic.
- Retain the H1 and required SEO_DESCRIPTION comment. Keep the primary keyword in the H1 and naturally in the opening.
- Return clean semantic HTML only, followed by the SEO_DESCRIPTION comment. No Markdown fences or explanation.

REFERENCE KNOWLEDGE:
{knowledge_base}

DRAFT TO REVIEW:
{article}
"""
    reviewed = generate_article_text(review_prompt).strip()
    reviewed = re.sub(r"^\x60\x60\x60(?:html)?\s*|\s*\x60\x60\x60$", "", reviewed, flags=re.I).strip()
    if not reviewed or "<h1" not in reviewed.lower():
        raise RuntimeError("EDITORIAL REVIEW FAILED: reviewer returned an empty or invalid draft. No article was published.")
    print("Editorial review pass completed (AI-assisted; not a human review).")
    return reviewed


# Same header, navigation and footer as the hand-made articles, so every automatic post has a menu,
# a privacy/affiliate-disclosure link and works on mobile (js/main.js powers the hamburger button).
SITE_HEADER = (
    '<header class="header"><div class="container header-inner"><a href="/" class="logo"><span class="logo-icon">🧶</span>'
    '<span class="logo-text">The Yarn <span>Nest</span></span></a>\n'
    '<nav class="nav" id="nav"><ul><li><a href="/" class="nav-link">Home</a></li><li><a href="blog" class="nav-link active">Blog</a></li>'
    '<li><a href="about" class="nav-link">About</a></li><li><a href="contact" class="nav-link">Contact</a></li></ul></nav>\n'
    '<button type="button" class="hamburger" id="hamburger" aria-label="Open navigation menu" aria-controls="nav" aria-expanded="false">'
    '<span></span><span></span><span></span></button></div></header>\n'
)
SITE_FOOTER = (
    '<footer class="footer"><div class="container footer-inner"><p>© {year} The Yarn Nest. All rights reserved. '
    '<a href="privacy">Privacy &amp; Affiliate Disclosure</a></p><p>Made with 🧶 for yarn lovers.</p></div></footer>\n'
    '<script src="js/main.js"></script>'
).replace("{year}", str(datetime.datetime.now(datetime.timezone.utc).year))


def main():
    # Select the next unused long-tail keyword candidate. These candidates are not live competition metrics.
    bank_path = ROOT / "keyword_bank.json"
    history_path = ROOT / "keyword_history.json"
    if not bank_path.exists():
        raise RuntimeError("keyword_bank.json is missing.")
    bank = json.loads(bank_path.read_text(encoding="utf-8"))
    history = json.loads(history_path.read_text(encoding="utf-8")) if history_path.exists() else {"used": []}
    def normalize_keyword(value):
        return " ".join(str(value or "").strip().lower().split())

    # A primary keyword is a one-time target: once recorded in history, it is never selected again.
    used = {normalize_keyword(item.get("primary")) for item in history.get("used", [])}
    def is_verified(item):
        evidence = item.get("verification") or {}
        difficulty = evidence.get("organic_difficulty")
        volume = evidence.get("monthly_searches")
        return (
            item.get("status") == "verified"
            and isinstance(evidence.get("source"), str) and evidence["source"].strip()
            and isinstance(evidence.get("checked_at"), str) and evidence["checked_at"].strip()
            and isinstance(volume, (int, float)) and volume >= 0
            and isinstance(difficulty, (int, float)) and 0 <= difficulty <= 30
            and isinstance(evidence.get("search_intent"), str) and evidence["search_intent"].strip()
            and evidence.get("serp_review") is True
        )
    def is_approved(item):
        return (
            item.get("status") == "approved"
            and isinstance(item.get("approved_by"), str) and item["approved_by"].strip()
            and isinstance(item.get("approved_at"), str) and item["approved_at"].strip()
        )
    candidates = [
        item for item in bank.get("keywords", [])
        if normalize_keyword(item.get("primary")) not in used and (is_verified(item) or is_approved(item))
    ]
    def keyword_ease_rank(item):
        evidence = item.get("verification") or {}
        metrics = item.get("metrics") or {}
        difficulty = evidence.get("organic_difficulty")
        if not isinstance(difficulty, (int, float)):
            difficulty = metrics.get("organic_difficulty")
        volume = metrics.get("monthly_searches")
        if not isinstance(volume, (int, float)):
            volume = 0
        volume_rank = -float(volume)
        priority_rank = {"high": 0, "medium": 1}.get(item.get("research_priority"), 2)

        # Verified/recorded organic KD ranks first; when KD ties, higher monthly search volume wins.
        if isinstance(difficulty, (int, float)) and 0 <= difficulty <= 100:
            return (0, float(difficulty), volume_rank, priority_rank)

        # For owner-approved entries without structured metrics, use only an explicitly recorded
        # organic SEO KD value or an explicit "KD Easy" note. Advertiser competition is not SEO KD.
        note = str(item.get("source_note") or "")
        kd_match = re.search(r"KD *[:=]? *([0-9]{1,2})", note, re.I)
        if kd_match:
            return (1, int(kd_match.group(1)), volume_rank, priority_rank)
        if re.search(r"KD *[:=]? *easy|reported easy|user reported easy", note, re.I):
            return (2, 0, volume_rank, priority_rank)

        # No reliable difficulty evidence: keep approved items eligible, but place them after
        # keywords with explicit easy/low-difficulty evidence.
        return (3, 0, volume_rank, priority_rank)

    # The owner-approved editorial priority queue takes precedence on its scheduled Pakistan dates.
    # Once all queued topics are published, normal easiest-keyword automation resumes.
    queue_path = ROOT / "priority_topics.json"
    priority_queue = json.loads(queue_path.read_text(encoding="utf-8")) if queue_path.exists() else {"topics": []}
    local_today = datetime.datetime.now(datetime.timezone.utc).astimezone(
        datetime.timezone(datetime.timedelta(hours=5))
    ).date().isoformat()
    # Machine-focused topics are paused. Keep automatic publishing on regular
    # crochet/yarn topics only; never alternate into machine articles.
    desired_content_type = "regular"

    def queue_content_type(item):
        return item.get("content_type", "regular")

    priority_item = next((
        item for item in priority_queue.get("topics", [])
        if item.get("status", "pending") == "pending"
        and item.get("publish_on", "9999-12-31") <= local_today
        and normalize_keyword(item.get("primary")) not in used
        and queue_content_type(item) == desired_content_type
    ), None)

    # Normal automation remains sorted by the easiest evidenced keyword.
    candidates.sort(key=keyword_ease_rank)
    if priority_item:
        keyword = {
            "primary": priority_item["primary"],
            "secondary": priority_item.get("secondary", []),
            "status": "approved",
            "approved_by": "owner",
            "approved_at": priority_item.get("approved_at", local_today),
            "source_note": "Owner-approved temporary four-article Pinterest editorial queue."
        }
        print(f"Priority editorial queue: {priority_item['primary']} (scheduled {priority_item['publish_on']})")
    else:
        if not candidates:
            raise RuntimeError(
                "SAFE STOP: No unused keyword is verified or owner-approved. "
                "No article was generated or published. Verify a keyword first "
                "(organic_difficulty 0-30, source, checked_at, monthly_searches, "
                "search_intent, and serp_review=true)."
            )
        keyword = candidates[0]
    primary_keyword = keyword["primary"]
    secondary_keywords = keyword.get("secondary", [])
    # Affiliate (Buy Now) links come only from affiliate_links.json and are inserted by code, never written by the AI.
    affiliate_picks = []  # New articles are informational only; no affiliate links or Shop Now buttons.
    affiliate_html = render_block(affiliate_picks)

    knowledge_path = ROOT / "yarn_knowledge_base.md"
    knowledge_base = ""
    if knowledge_path.exists():
        knowledge_base = knowledge_path.read_text(encoding="utf-8")[:24000]

    # Build a verified list of existing article pages for contextual internal linking.
    excluded_pages = {"index.html", "blog.html", "about.html", "contact.html", "privacy.html",
                      "affiliate-disclosure.html", "editorial-policy.html", "404.html"}
    internal_link_candidates = []
    for candidate_path in sorted(ROOT.glob("*.html")):
        if candidate_path.name.lower() in excluded_pages:
            continue
        try:
            candidate_html = candidate_path.read_text(encoding="utf-8")
        except OSError:
            continue
        h1_match = re.search(r"<h1\\b[^>]*>(.*?)</h1>", candidate_html, re.I | re.S)
        title_match = re.search(r"<title[^>]*>(.*?)</title>", candidate_html, re.I | re.S)
        meta_match = re.search(r'<meta\\s+name=["\\']description["\\']\\s+content=["\\'](.*?)["\\']', candidate_html, re.I | re.S)
        page_title = plain(h1_match.group(1)) if h1_match else (plain(title_match.group(1)) if title_match else candidate_path.stem.replace("-", " "))
        page_summary = plain(meta_match.group(1))[:180] if meta_match else ""
        internal_link_candidates.append({"url": "/" + candidate_path.stem, "title": page_title, "summary": page_summary})
    internal_link_candidates = internal_link_candidates[:120]
    internal_link_inventory = "\\n".join(
        f'- {item["url"]} | {item["title"]} | {item["summary"]}'
        for item in internal_link_candidates
    )

    prompt = f"""You are the senior human-style editor and specialist craft writer for The Yarn Nest, an English-language craft publication for readers in the United States.
Your job is to produce genuinely useful, accurate, original editorial content, not generic AI-sounding filler.

EDITORIAL VOICE:
- Sound like a skilled, thoughtful human craft instructor speaking clearly to a real beginner or hobbyist.
- Use natural sentence rhythm and varied paragraph lengths. Be warm, practical, specific, and confident without sounding salesy.
- Avoid robotic openings, generic claims, repetitive transitions, empty enthusiasm, fake personal anecdotes, and phrases such as "In today's world", "Let's dive in", "Whether you're a seasoned crafter", "unleash your creativity", or "the possibilities are endless".
- Do not mention AI, language models, prompts, or that the article was generated.
- Do not pretend to have personally tested a yarn, hook, kit, pattern, or technique. Never invent first-hand experience, quotes, reviews, measurements, or results.
- Prefer concrete useful details over inflated word count. Every paragraph must help the reader understand, choose, make, fix, or care for something.

MANDATORY READER-VALUE STANDARD:
- Every article must be genuinely useful, highly informative, and focused on the reader's real needs. Do not publish a shallow overview that merely repeats common facts.
- Identify the reader's likely question or problem and answer it clearly near the beginning. The article must be useful even to someone who does not buy a product or click an affiliate link.
- Explain important details, why they matter, and what the reader should do next. Include practical examples, decision criteria, tips, or troubleshooting wherever they genuinely help.
- For how-to topics, provide complete, logically ordered steps with enough detail for a beginner to follow. Explain what to look for at important stages and how to correct common mistakes.
- For comparison or choice topics, explain meaningful differences and who each option suits. Never give vague advice such as "choose what works best" without explaining how.
- Anticipate useful follow-up questions and answer them in the relevant sections or FAQ. Do not repeat information just to increase length.
- Add original value through clear explanations, careful synthesis, and topic-specific insight. Never copy or lightly reword another article, and never invent facts to sound authoritative.
- Be specific when reliable information is available. If a detail cannot be verified from the supplied knowledge base, qualify it or omit it rather than presenting it as fact.
- Before returning the article, review it from the reader's perspective: Does it fully answer the search intent? Can the reader act on the information? Are important steps, explanations, examples, or cautions missing? Revise weak sections before returning the HTML.
- Use a competitor/SERP review only when dated, source-linked competitor notes are explicitly present in the supplied knowledge base. Identify useful content gaps and reader needs, then create a more helpful original treatment. Never claim to have reviewed live top-ranking pages if that evidence is not supplied. Never copy competitor wording, structure verbatim, unique examples, or proprietary patterns.
- Use the length needed to answer the topic thoroughly. Do not pad the article to reach a word count; completeness and usefulness matter more than length.

SUBJECT KNOWLEDGE AND ACCURACY:
- Use the supplied knowledge base as background, not as a source to copy. If it does not contain enough reliable information, keep claims conservative and identify what needs checking rather than guessing.
- Keep crochet, knitting, weaving, macrame, and other yarn crafts technically distinct. Do not describe one technique as another.
- Explain unfamiliar terms briefly on first use. Give practical steps in the correct order when the topic is a tutorial.
- Do not invent yarn fiber properties, hook/needle sizes, gauge, care instructions, safety claims, or product specifications. State that readers should check the yarn label or pattern where details depend on a specific product.
- Do not give unsafe advice for projects involving children; mention age-appropriate supervision when relevant.

INTERNAL LINKING (MANDATORY):
- Add exactly 4 or 5 contextual internal links to other relevant existing The Yarn Nest articles.
- Choose only from the VERIFIED INTERNAL ARTICLE INVENTORY below. Never invent URLs or filenames.
- Place links naturally on meaningful, relevant words in the article body. Use descriptive anchor text, never "click here".
- Spread links across relevant sections. Do not create a link dump or force irrelevant links.
- Use standard anchors with the exact inventory URL, e.g. <a href="/existing-article-slug">relevant descriptive words</a>.
- Do not link to the current article, homepage, blog listing, About, Contact, or policy pages.
- If fewer than four genuinely relevant pages exist, stop and report the limitation rather than inventing links.

VERIFIED INTERNAL ARTICLE INVENTORY:
{internal_link_inventory}

SEO AND SEARCH INTENT:
- Primary keyword: "{primary_keyword}"
- Related keywords: {", ".join(secondary_keywords)}
- Match the likely search intent exactly. Do not force every related keyword into the article; use only terms that fit naturally and help the reader.
- Use verified Search Console queries and documented keyword research as topic signals when available. Distinguish actual site queries from estimated keyword metrics.
- If dated, source-linked SERP competitor notes exist in the knowledge base, compare reader needs and content coverage at a high level, then fill genuine gaps with original, accurate explanations. If no such notes exist, do not invent a competitor analysis or claim a competitor is ranked first.
- Include the exact primary keyword naturally in the H1, first 100 words, SEO description, and one relevant subheading when it reads naturally.
- Use relevant secondary phrases in suitable H2/H3 headings and body copy without keyword stuffing or awkward repetition.
- Add helpful synonyms and related entities naturally, but never repeat keywords just to increase density.
- Write for people first. Avoid over-optimizing, keyword lists in paragraphs, or unnatural exact-match repetition.
- Do not make ranking guarantees or claims about search volume or difficulty in the article.
- Treat Google Search Console observations in the supplied knowledge base as first-party, site-specific topic signals. Prioritize recurring or rising queries, but do not label low-impression queries as proven winners and never invent search volume, keyword difficulty, clicks, or ranking results.
- Before selecting a topic, check whether it duplicates an existing article; prefer a distinct search intent or a genuinely useful supporting article within the site's yarn/crochet subject clusters.
- For product-led topics, use only product facts and dated marketplace observations recorded in the knowledge base. Best Seller rank is not unit sales. Do not state that a product is the top-selling item by units unless a reliable source explicitly reports sales volume.
- When current product specifications, prices, stock, or ranks are not present in the knowledge base, avoid precise claims and flag the facts for human verification before publishing.

ARTICLE STRUCTURE:
- READING TYPOGRAPHY (MANDATORY): All ordinary article body paragraphs and list items must render at 22px with line-height: 1.5. This replaces the old 17px body-text default. Keep headings, captions, affiliate disclosures, and interface controls at their separately designed sizes.
- Return one compelling, accurate H1 title containing the primary keyword.
- Start with a useful introduction that quickly answers what the reader will learn and who the guide is for. Avoid generic hooks.
- Use 4-7 descriptive H2 sections in a logical order. Add H3s only when they improve navigation.
- For tutorials, include materials/tools only when relevant, realistic step-by-step instructions, common mistakes and fixes, and practical finishing/care advice where appropriate. Make steps complete enough for the stated skill level, and include a small practice example or sample pattern only when it is technically sound and helpful.
- For sizing or quantity topics, include a grounded chart, measurement method, or worked calculation when it materially helps; state assumptions and explain that estimates vary.
- For comparison topics, use a clear table when it improves understanding and explain the practical consequences of the differences.
- For troubleshooting topics, connect each problem to likely causes and safe, specific fixes.
- Choose article sections to fit the subject. Do not force every article into the same template or add irrelevant calculators, tables, or patterns.
- Include a concise FAQ section with 3-5 questions that genuinely match reader questions. Do not repeat the same answer in different wording.
- End with a useful conclusion and a natural next step.
- Aim for 900-1,300 words only when the topic supports that depth. A shorter complete answer is better than padding.
- Use US English spelling and measurements where relevant, while preserving standard crochet terminology and explaining alternatives when useful.
- Return clean semantic HTML only: h1, h2, h3, p, ul, ol, li, strong, em. No Markdown fences, no outer html/head/body tags, no invented citations.

META DESCRIPTION:
- Write a clear, accurate meta description of 140-160 characters containing the primary keyword naturally.
- Return it in an HTML comment exactly like: <!-- SEO_DESCRIPTION: your description here -->

INTERNAL KNOWLEDGE BASE:
{knowledge_base}

Return only the finished article HTML and the required SEO_DESCRIPTION comment.
"""

    # Gemini first; if it stays unavailable, fall back to the free API.
    article = generate_article_text(prompt).strip()
    article = re.sub(r"^\x60\x60\x60(?:html)?\s*|\s*\x60\x60\x60$", "", article, flags=re.I).strip()

    # Separate AI-assisted editorial review. Publication stops if the review fails.
    article = editorial_review_article(article, primary_keyword, secondary_keywords, knowledge_base)
    article = re.sub(r"^\\x60\\x60\\x60(?:html)?\\s*|\\s*\\x60\\x60\\x60$", "", article, flags=re.I).strip()

    # Require 4-5 contextual links to existing local article pages before publication.
    internal_links = re.findall(r'<a\\b[^>]*href=["\\'](/[^"\\']+)["\\'][^>]*>(.*?)</a>', article, re.I | re.S)
    article_link_targets = []
    for href, anchor_html in internal_links:
        target = href.split("#", 1)[0].rstrip("/")
        if target and target not in ("/", "/blog", "/about", "/contact", "/privacy"):
            article_link_targets.append((target, plain(anchor_html)))
    if not (4 <= len(article_link_targets) <= 5):
        raise RuntimeError(
            f"INTERNAL LINK QUALITY GATE FAILED: expected 4-5 contextual internal article links, "
            f"found {len(article_link_targets)}. No article was published."
        )
    for target, anchor_text in article_link_targets:
        if not (ROOT / (target.lstrip("/") + ".html")).is_file():
            raise RuntimeError(f"INTERNAL LINK QUALITY GATE FAILED: {target}.html does not exist. No article was published.")
        if not anchor_text.strip():
            raise RuntimeError(f"INTERNAL LINK QUALITY GATE FAILED: empty anchor text for {target}. No article was published.")

    # Editorial quality gate: stop shallow drafts before they become public pages.
    article_text = plain(article)
    word_count = len(article_text.split())
    h2_count = len(re.findall(r"<h2\b", article, re.I))
    faq_match = re.search(r"<h[2-3]\b[^>]*>[^<]*(?:faq|frequently asked questions)[^<]*</h[2-3]>", article, re.I)
    faq_text = article[faq_match.end():] if faq_match else ""
    faq_questions = len(re.findall(r"\?", plain(faq_text)))
    unsupported_experience = re.search(
        r"based on my personal experience|i personally tested|i have tested this|i tested this yarn|my hands-on test|"
        r"when i made this|when i crocheted this|in my own projects|from my own experience|"
        r"my customers|my students|my workshop|i recommend from experience",
        article_text, re.I
    )
    unsupported_first_person = re.search(
        r"\bI (?:tried|tested|made|crocheted|knitted|used|measured|found)\b",
        article_text
    )
    if word_count < 650 or h2_count < 4 or not faq_match or faq_questions < 3:
        raise RuntimeError(
            f"EDITORIAL QUALITY GATE FAILED: {word_count} words, {h2_count} H2 sections, "
            f"FAQ found={bool(faq_match)}, FAQ questions={faq_questions}. "
            "No page was published; improve the draft and retry."
        )
    if unsupported_experience or unsupported_first_person:
        raise RuntimeError(
            "EDITORIAL QUALITY GATE FAILED: the draft appears to claim personal product/technique experience "
            "that has not been documented. No page was published."
        )

    title_match = re.search(r"<h1\b[^>]*>(.*?)</h1>", article, re.I | re.S)
    if not title_match:
        raise RuntimeError("Generated article did not contain an h1 title.")
    title = plain(title_match.group(1))
    if primary_keyword.lower() not in title.lower():
        # The backup writer sometimes words the H1 differently. Repair it rather than lose the post.
        fixed_title = f"{primary_keyword.title()}: {title}"
        print(f"WARNING: H1 lacked the primary keyword; rewrote it as: {fixed_title}")
        article = article.replace(title_match.group(0), f"<h1>{escape(fixed_title)}</h1>", 1)
        title = fixed_title
    safe_title = escape(title)
    description_match = re.search(r"<!--\s*SEO_DESCRIPTION:\s*(.*?)\s*-->", article, re.I | re.S)
    description = plain(description_match.group(1)) if description_match else ""
    if not (120 <= len(description) <= 180):
        # Build a valid meta description from the article's first paragraph.
        first_p = next((plain(m) for m in re.findall(r"<p\b[^>]*>(.*?)</p>", article, re.I | re.S) if len(plain(m)) > 60), "")
        base = first_p or f"A practical, beginner-friendly guide to {primary_keyword} from The Yarn Nest."
        if primary_keyword.lower() not in base.lower():
            base = f"{primary_keyword.capitalize()}: {base}"
        for filler in (" Read the full guide at The Yarn Nest.", " Step-by-step tips for beginners.", " Simple, clear and practical."):
            if len(base) >= 125:
                break
            base += filler
        if len(base) > 160:
            base = base[:157].rsplit(" ", 1)[0] + "..."
        print(f"WARNING: SEO description was missing or the wrong length; rebuilt it ({len(base)} characters)")
        description = base
    article = re.sub(r"<!--\s*SEO_DESCRIPTION:.*?-->", "", article, flags=re.I | re.S).strip()
    # Use the validated meta description as the card excerpt. (plain(article) starts with the H1,
    # which made every card repeat its own headline.)
    excerpt = description if len(description) <= 160 else description[:157].rsplit(" ", 1)[0] + "..."
    # Google cuts titles at roughly 60 characters: only add the site name when it still fits.
    title_suffix = " | The Yarn Nest" if len(title) + len(" | The Yarn Nest") <= 60 else ""

    blog_path = ROOT / "blog.html"
    blog = blog_path.read_text(encoding="utf-8")
    grid_start = blog.find('<div class="blog-grid">')
    if grid_start < 0:
        raise RuntimeError("blog-grid container not found.")
    # Permanent IDs come from the master register, not the number of blog cards.
    register_path = ROOT / "research" / "master-article-register.md"
    if not register_path.exists():
        raise RuntimeError("Master Article Register is missing; refusing to publish an unnumbered article.")
    register = register_path.read_text(encoding="utf-8")
    registered_numbers = [int(value) for value in re.findall(r"^\| (\d{3}) \|", register, re.M)]
    post_number = max(registered_numbers, default=0) + 1
    article_number = f"{post_number:03d}"
    if post_number > 999:
        raise RuntimeError("Article numbering exceeded the 3-digit register format.")
    depth = 1
    token = re.compile(r"<div\b[^>]*>|</div>", re.I)
    grid_end = -1
    for match in token.finditer(blog, grid_start + len('<div class="blog-grid">')):
        if match.group(0).lower().startswith("<div"):
            depth += 1
        else:
            depth -= 1
            if depth == 0:
                grid_end = match.start()
                break
    if grid_end < 0:
        raise RuntimeError("Could not safely locate blog-grid end.")

    now = datetime.datetime.now(datetime.timezone.utc)
    stamp = now.strftime("%Y-%m-%d-%H-%M-%S")
    slug = re.sub(r"[^a-z0-9]+", "-", primary_keyword.lower()).strip("-")[:70].strip("-")
    filename = slug + ".html"
    if not slug or (ROOT / filename).exists():
        filename = (slug + "-" if slug else "post-") + stamp + ".html"
    canonical_url = "https://www.theyarnnest.shop/" + filename.removesuffix(".html")
    # Owner-priority topics marked manual_images deliberately skip automatic Pixabay downloads.
    # The owner will add the relevant AliExpress product image after publication.
    image_path, credit_url, image_url = None, None, None
    if not (priority_item and priority_item.get("manual_images")):
        try:
            image_path, credit_url = pixabay_image(primary_keyword)
            compress_image(image_path)
            image_url = "https://www.theyarnnest.shop/" + image_path
        except Exception as image_exc:
            raise RuntimeError(
                f"IMAGE QUALITY GATE FAILED: no suitable, unused craft image could be prepared ({image_exc}). "
                "No article was published; resolve the image issue and retry."
            ) from image_exc
    published_at = now.isoformat(timespec="seconds").replace("+00:00", "Z")

    # Structured data for search engines: BlogPosting + BreadcrumbList.
    article_schema = {
        "@context": "https://schema.org",
        "@type": "BlogPosting",
        "mainEntityOfPage": {"@type": "WebPage", "@id": canonical_url},
        "headline": title,
        "description": description,
        **({"image": image_url} if image_url else {}),
        "keywords": ", ".join([primary_keyword] + secondary_keywords),
        "datePublished": published_at,
        "dateModified": published_at,
        "author": {"@type": "Organization", "name": "The Yarn Nest"},
        "publisher": {"@type": "Organization", "name": "The Yarn Nest"},
        "articleSection": "Yarn Crafts",
        "inLanguage": "en"
    }
    breadcrumb_schema = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Home", "item": "https://www.theyarnnest.shop/"},
            {"@type": "ListItem", "position": 2, "name": "Blog", "item": "https://www.theyarnnest.shop/blog"},
            {"@type": "ListItem", "position": 3, "name": title, "item": canonical_url}
        ]
    }
    og_image_tag = f'<meta property="og:image" content="{image_url}">' if image_url else ""
    hero_figure = (
        f'<figure class="article-featured-image"><img class="article-hero-img" src="/{image_path}" alt="{escape(title, quote=True)}" loading="eager" fetchpriority="high" width="1400">'
        f'<figcaption>Image via <a href="{escape(credit_url, quote=True)}" target="_blank" rel="noopener noreferrer">Pixabay</a></figcaption></figure>'
    ) if image_path else ""
    card_media = (
        f'<div class="blog-img"><img src="/{image_path}" alt="{escape(title, quote=True)}" loading="lazy" width="600" height="400"><span class="blog-cat">Yarn Crafts</span></div>'
        if image_path else
        f'<div class="blog-img" style="background:#f3e8dc;display:flex;align-items:center;justify-content:center;min-height:190px;color:#805039;font-size:3rem" role="img" aria-label="{escape(title, quote=True)}">🧶<span class="blog-cat">Yarn Crafts</span></div>'
    )
    article_json = json.dumps(article_schema, ensure_ascii=False).replace("<", "\\u003c")
    breadcrumb_json = json.dumps(breadcrumb_schema, ensure_ascii=False).replace("<", "\\u003c")
    page = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{safe_title}{title_suffix}</title>
<meta name="description" content="{escape(description, quote=True)}">
<link rel="canonical" href="{canonical_url}">
<meta property="og:title" content="{safe_title}">
<meta property="og:description" content="{escape(description, quote=True)}">
<meta property="og:url" content="{canonical_url}">
{og_image_tag}
<meta property="og:type" content="article">
<meta name="twitter:card" content="summary_large_image">
<script type="application/ld+json">{article_json}</script>
<script type="application/ld+json">{breadcrumb_json}</script>
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="css/style.css">
<style>
.article-wrap > p, .article-wrap li {{ font-size: 22px !important; line-height: 1.5 !important; }}
</style>  <!-- Google tag (gtag.js) -->
  <script async src="https://www.googletagmanager.com/gtag/js?id=G-ZT8H6KLQH6"></script>
  <script>
    window.dataLayer = window.dataLayer || [];
    function gtag(){{dataLayer.push(arguments);}}
    gtag('js', new Date());
    gtag('config', 'G-ZT8H6KLQH6');
  </script>
<link rel="stylesheet" href="css/chat.css">
<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=ca-pub-5619905086772247" crossorigin="anonymous"></script>
</head>
<body>
{SITE_HEADER}<main class="article-wrap"><a href="blog">← Back to Blog</a>
<div class="article-number" style="display:inline-block;margin:14px 0 10px;padding:4px 10px;border:1px solid #b88955;border-radius:999px;font-size:12px;font-weight:700;letter-spacing:.05em;color:#8b5e34;background:#fbf7f1;">ARTICLE #{article_number}</div>
{hero_figure}
{article}
{affiliate_html}
</main>
{SITE_FOOTER}<script src="js/share.js" defer></script><script src="js/related.js" defer></script><script src="js/newsletter.js" defer></script><script src="js/chat.js" defer></script></body></html>"""
    post_file = ROOT / filename
    if post_file.exists():
        raise RuntimeError("Refusing to overwrite an existing post.")

    sitemap_path = ROOT / "sitemap.xml"
    if not sitemap_path.exists():
        raise RuntimeError("sitemap.xml not found; refusing to create a post without updating the sitemap.")
    sitemap = sitemap_path.read_text(encoding="utf-8")
    sitemap_entry = f"<url><loc>{canonical_url}</loc><lastmod>{now.strftime('%Y-%m-%d')}</lastmod></url>"
    if canonical_url not in sitemap:
        if "</urlset>" not in sitemap:
            raise RuntimeError("sitemap.xml has no closing urlset element.")
        sitemap = sitemap.replace("</urlset>", f"  {sitemap_entry}\n</urlset>")

    post_file.write_text(page, encoding="utf-8")
    card = f"""
<!-- POST {post_number} - AUTO GENERATED -->
<article class="blog-card">{card_media}
<div class="blog-content"><span class="article-number" style="display:inline-block;margin:0 0 7px;padding:3px 8px;border:1px solid #b88955;border-radius:999px;font-size:11px;font-weight:700;letter-spacing:.05em;color:#8b5e34;background:#fbf7f1;">ARTICLE #{article_number}</span>
<span class="blog-date">{now.strftime("%B %d, %Y")}</span>
<h3><a href="{filename.removesuffix('.html')}">{safe_title}</a></h3><p>{escape(excerpt)}</p>
<a href="{filename.removesuffix('.html')}" class="read-more">Read Article</a>
</div></article>
"""
    insert_at = grid_start + len('<div class="blog-grid">')
    blog_path.write_text(blog[:insert_at] + card + blog[insert_at:], encoding="utf-8")
    sitemap_path.write_text(sitemap, encoding="utf-8")
    history.setdefault("used", []).append({
        "primary": primary_keyword,
        "secondary": secondary_keywords,
        "title": title,
        "file": filename,
        "published_at": published_at,
        "affiliate_ids": [link["id"] for link in affiliate_picks],
        "content_type": "machine" if priority_item and priority_item.get("content_type") == "machine" else "regular"
    })
    history_path.write_text(json.dumps(history, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Append the permanent article ID to the master register in the same publication commit.
    register_row = (
        f"| {article_number} | {now.astimezone(datetime.timezone(datetime.timedelta(hours=5))).date().isoformat()} "
        f"| {now.astimezone(datetime.timezone(datetime.timedelta(hours=5))).strftime('%H:%M:%S')} "
        f"| {title.replace('|', '&#124;')} | `{filename.removesuffix('.html')}` |"
    )
    if re.search(rf"^\| {article_number} \|", register, re.M):
        raise RuntimeError(f"Article number {article_number} already exists in the master register.")
    maintenance_heading = "## Rules for future articles"
    if maintenance_heading not in register:
        raise RuntimeError("Master register maintenance section is missing; cannot safely append article ID.")
    register = register.replace(maintenance_heading, register_row + "\n\n" + maintenance_heading, 1)
    register_path.write_text(register, encoding="utf-8")

    # Mark a queued topic complete only after the article, blog card, sitemap and history are written.
    if priority_item:
        for item in priority_queue.get("topics", []):
            if item.get("primary") == priority_item.get("primary") and item.get("status", "pending") == "pending":
                item["status"] = "published"
                item["published_file"] = filename
                item["published_at"] = published_at
                break
        queue_path.write_text(json.dumps(priority_queue, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"Created article #{article_number} (post {post_number}): {filename}; primary keyword: {primary_keyword}; image: {image_path or 'none'}; sitemap and master register updated.")

if __name__ == "__main__":
    main()
