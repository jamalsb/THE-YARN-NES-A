#!/usr/bin/env python3
"""Refresh the homepage "Latest Articles" grid from the newest cards in blog.html.

blog.html is the source of truth (generate_post.py puts every new article at the top of it).
This script copies the newest cards into index.html between the LATEST-POSTS markers, so the
homepage always links to fresh articles as plain HTML that search engines can crawl.

No third-party packages and no network access are needed. Safe to run repeatedly.
Usage: python update_home.py [number_of_cards]   (default 6)
"""
import html
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
START = "<!-- LATEST-POSTS:START -->"
END = "<!-- LATEST-POSTS:END -->"
PLACEHOLDER_STYLE = "background:#f3e8dc;display:flex;align-items:center;justify-content:center;min-height:190px;color:#805039;font-size:3rem"


def parse_cards(blog_html):
    cards = []
    for raw in re.findall(r'<article class="blog-card"[^>]*>.*?</article>', blog_html, re.S):
        link = re.search(r'<h3><a href="([^"]+)">(.*?)</a>', raw, re.S)
        if not link:
            continue
        excerpt = re.search(r"</h3>\s*<p>(.*?)</p>", raw, re.S)
        date = re.search(r'class="blog-date">([^<]+)<', raw)
        image = re.search(r'<img src="([^"]+)"(?:[^>]*?alt="([^"]*)")?', raw)
        category = re.search(r'class="blog-cat">([^<]+)<', raw)
        number = re.search(r'class="article-number"[^>]*>\s*(ARTICLE #\d{3})\s*<', raw)
        cards.append({
            "number": number.group(1) if number else "",
            "href": link.group(1),
            "title": link.group(2).strip(),
            "excerpt": excerpt.group(1).strip() if excerpt else "",
            "date": date.group(1).strip() if date else "",
            "image": image.group(1) if image else "",
            "alt": (image.group(2) or "") if image else "",
            "category": category.group(1).strip() if category else "Yarn Crafts",
        })
    return cards


def render(card):
    if card["image"]:
        alt = card["alt"] or html.unescape(card["title"])
        media = (
            f'<img src="{card["image"]}" alt="{html.escape(html.unescape(alt), quote=True)}" loading="lazy" decoding="async">'
            f'<span class="blog-cat">{card["category"]}</span>'
        )
        img_div = f'<div class="blog-img">{media}</div>'
    else:
        img_div = (
            f'<div class="blog-img" style="{PLACEHOLDER_STYLE}" role="img" '
            f'aria-label="{html.escape(html.unescape(card["title"]), quote=True)}">🧶</div>'
        )
    number = (
        f'<span class="article-number" style="display:inline-block;margin:0 0 7px;padding:3px 8px;border:1px solid #b88955;border-radius:999px;font-size:11px;font-weight:700;letter-spacing:.05em;color:#8b5e34;background:#fbf7f1;">{card["number"]}</span>'
        if card.get("number") else ""
    )
    date = f'<span class="blog-date">{card["date"]}</span>' if card["date"] else ""
    return (
        '<article class="blog-card">'
        f"{img_div}"
        f'<div class="blog-content">{number}{date}'
        f'<h3><a href="{card["href"]}">{card["title"]}</a></h3>'
        f'<p>{card["excerpt"]}</p>'
        f'<a href="{card["href"]}" class="read-more">Read Article →</a></div></article>'
    )


def main():
    count = int(sys.argv[1]) if len(sys.argv) > 1 else 6
    index_path = ROOT / "index.html"
    index = index_path.read_text(encoding="utf-8")
    if START not in index or END not in index:
        raise SystemExit("index.html has no LATEST-POSTS markers; nothing changed.")
    cards = parse_cards((ROOT / "blog.html").read_text(encoding="utf-8"))[:count]
    if not cards:
        raise SystemExit("No cards found in blog.html; index.html left unchanged.")
    block = START + "\n" + "\n".join(render(c) for c in cards) + "\n" + END
    new_index = re.sub(re.escape(START) + r".*?" + re.escape(END), lambda _m: block, index, count=1, flags=re.S)
    if new_index != index:
        index_path.write_text(new_index, encoding="utf-8")
        print(f"index.html updated with {len(cards)} latest articles.")
    else:
        print("index.html already up to date.")


if __name__ == "__main__":
    main()
