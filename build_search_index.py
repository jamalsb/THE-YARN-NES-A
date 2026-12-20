#!/usr/bin/env python3
"""Build a lightweight full-text search index for The Yarn Nest articles. Triggered by article updates."""
from html.parser import HTMLParser
from pathlib import Path
import json, re

ROOT = Path(__file__).resolve().parent
SKIP = {"index.html","blog.html","about.html","contact.html","privacy.html","editorial-policy.html",
        "advertise-with-us.html","calculators.html","download.html","404.html","image-compressor.html"}

class ArticleText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts=[]; self.title=[]; self.h1=[]; self.desc=""
        self.capture_title=False; self.capture_h1=False; self.skip=0; self.depth=0; self.has_content=False
    def handle_starttag(self, tag, attrs):
        a=dict(attrs)
        if tag in ("script","style","nav","footer","header","noscript"): self.skip+=1
        if tag=="title": self.capture_title=True
        if tag=="h1": self.capture_h1=True
        if tag=="meta" and a.get("name","").lower()=="description": self.desc=a.get("content","")
        classes=a.get("class","").lower().split()
        if tag in ("main","article") or any(c in classes for c in ("article-content","article-wrap","post-content")):
            self.depth+=1; self.has_content=True
    def handle_endtag(self, tag):
        if tag in ("script","style","nav","footer","header","noscript") and self.skip: self.skip-=1
        if tag=="title": self.capture_title=False
        if tag=="h1": self.capture_h1=False
        if tag in ("main","article") and self.depth: self.depth-=1
    def handle_data(self, data):
        t=" ".join(data.split())
        if not t: return
        if self.capture_title: self.title.append(t)
        if self.capture_h1: self.h1.append(t)
        if not self.skip and self.depth: self.parts.append(t)

def clean(s): return re.sub(r"\s+"," ",s or "").strip()

items=[]
for path in sorted(ROOT.glob("*.html")):
    if path.name in SKIP: continue
    try: raw=path.read_text(encoding="utf-8")
    except (OSError,UnicodeError): continue
    p=ArticleText()
    try: p.feed(raw)
    except Exception: continue
    title=clean(" ".join(p.h1)) or clean(" ".join(p.title))
    body=clean(" ".join(p.parts))
    if not title or len(body)<120: continue
    desc=clean(p.desc) or body[:220]
    items.append({"title":title,"url":"/"+path.name,"description":desc[:260],"text":(title+" "+desc+" "+body)[:30000]})
items.sort(key=lambda x:x["title"].casefold())
(ROOT/"search-index.json").write_text(json.dumps(items,ensure_ascii=False,separators=(",",":")),encoding="utf-8")
print(f"Built search index with {len(items)} articles.")
