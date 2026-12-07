import json
import os
import re
import datetime
from pathlib import Path

import requests
from google import genai
from google.genai import types

ROOT = Path(__file__).resolve().parent
RESEARCH_DIR = ROOT / "research"
DISCOVERED_PATH = RESEARCH_DIR / "discovered_keywords.json"
LOG_PATH = RESEARCH_DIR / "ongoing-research.md"
BANK_PATH = ROOT / "keyword_bank.json"

MODEL = os.getenv("GEMINI_RESEARCH_MODEL", "gemini-3.8-flash")
FREE_API_URL = "https://api.apisfreellm.com/v1/chat/completions"
FREE_API_MODEL = "free-ai"
COUNTRY = "United States"

def load_json(path, default):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))

def extract_json(text):
    cleaned = re.sub(r"^\x60\x60\x60(?:json)?\s*|\s*\x60\x60\x60$", "", text.strip(), flags=re.I)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("Gemini research response did not contain a JSON object.")
    return json.loads(cleaned[start:end + 1])

def grounding_sources(response):
    found = []
    try:
        for candidate in response.candidates or []:
            metadata = getattr(candidate, "grounding_metadata", None)
            for chunk in (getattr(metadata, "grounding_chunks", None) or []):
                web = getattr(chunk, "web", None)
                uri = getattr(web, "uri", None) if web else None
                title = getattr(web, "title", None) if web else None
                if uri and uri.startswith("http"):
                    item = {"title": title or uri, "url": uri}
                    if item not in found:
                        found.append(item)
    except Exception as exc:
        print(f"Could not read optional grounding metadata: {exc}")
    return found

def generate_with_backup(prompt):
    """Fallback writer. It does not provide live search grounding, so its ideas stay unverified."""
    response = requests.post(
        FREE_API_URL,
        json={"model": FREE_API_MODEL, "messages": [{"role": "user", "content": prompt}],
              "max_tokens": 4000},
        timeout=180,
    )
    data = response.json() if response.content else {}
    choices = data.get("choices") or []
    answer = ((choices[0].get("message") or {}).get("content") or "").strip() if choices else ""
    if not response.ok or not answer:
        message = (data.get("error") or {}).get("message") or f"HTTP {response.status_code}"
        raise RuntimeError(f"Backup research API failed: {message}")
    return answer


def main():
    api_key = os.environ.get("GEMINI_API_KEY")

    RESEARCH_DIR.mkdir(parents=True, exist_ok=True)

    bank = load_json(BANK_PATH, {"keywords": []})
    existing = load_json(DISCOVERED_PATH, {"keywords": []})
    known = set()
    for item in bank.get("keywords", []):
        known.add(str(item.get("primary", "")).strip().lower())
        known.update(str(x).strip().lower() for x in item.get("secondary", []))
    for item in existing.get("keywords", []):
        known.add(str(item.get("keyword", "")).strip().lower())

    # Build the research brief after loading the existing keyword lists.
    # The same prompt is used by Gemini and the fallback provider.
    known_keywords = sorted(keyword for keyword in known if keyword)
    prompt = f"""You are the SEO topic researcher for The Yarn Nest, a premium English-language
crochet and yarn affiliate blog targeting readers in the United States.

Find 8 to 12 genuinely distinct, useful article keyword ideas about crochet, yarn,
knitting, yarn crafts, crochet tools, beginner projects, patterns, and related supplies.
Prioritize specific reader questions and commercial or practical search intent where
appropriate. Avoid broad generic phrases and avoid topics that would require unsupported
claims or professional advice.

Do not repeat or closely rephrase any keyword in this existing list:
{json.dumps(known_keywords, ensure_ascii=False)}

Return ONLY one valid JSON object with this exact structure:
{{
  "research_summary": "A short summary of the research and its limitations.",
  "keywords": [
    {{
      "keyword": "specific keyword phrase",
      "category": "crochet, yarn, knitting, tools, patterns, or crafts",
      "search_intent": "informational, commercial, or transactional",
      "why_useful": "Why this topic helps a real reader.",
      "suggested_article_angle": "A distinct, practical article angle.",
      "seasonality": "evergreen or a named season",
      "evidence_note": "What evidence supports the idea and any limitation."
    }}
  ]
}}

Never invent search volume, keyword difficulty, ranking data, or citations. If Google Search
grounding is available, use it to inform ideas and mention only sources actually returned.
If a metric is unavailable, say it was not measured. Keep every idea distinct and suitable
for a helpful, original article. This workflow is research-only: do not write or publish
blog posts.
"""

    provider = "Gemini with Google Search grounding"
    sources = []
    try:
        if not api_key:
            raise RuntimeError("GEMINI_API_KEY secret is not configured.")
        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model=MODEL,
            contents=prompt,
            config=types.GenerateContentConfig(
                tools=[types.Tool(google_search=types.GoogleSearch())],
                temperature=1.0,
            ),
        )
        if not response.text:
            raise RuntimeError("Gemini returned an empty research response.")
        result = extract_json(response.text)
        sources = grounding_sources(response)
    except Exception as gemini_error:
        print(f"Gemini research unavailable ({gemini_error}). Using backup writer.")
        provider = "Backup writer (unverified topic suggestions; no live search grounding)"
        backup_prompt = prompt + """

BACKUP MODE LIMITATION:
You do not have a live web-search tool in this request. Do not claim that you searched Google,
do not report current trends, search volumes, keyword difficulty, or cite invented sources.
Suggest only plausible evergreen reader questions and practical article angles based on general
knowledge. Set evidence_note to say that the idea is an unverified editorial suggestion and
needs manual SERP review. Return the same JSON schema and no fabricated URLs.
"""
        response_text = generate_with_backup(backup_prompt)
        result = extract_json(response_text)
        sources = []
    today = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    new_items = []
    seen_this_run = set()
    for raw in result.get("keywords", []):
        phrase = re.sub(r"\s+", " ", str(raw.get("keyword", "")).strip())
        key = phrase.lower()
        if not phrase or key in known or key in seen_this_run:
            continue
        if len(phrase) > 120:
            continue
        seen_this_run.add(key)
        new_items.append({
            "keyword": phrase,
            "category": str(raw.get("category", "other")),
            "search_intent": str(raw.get("search_intent", "informational")),
            "why_useful": str(raw.get("why_useful", "")),
            "suggested_article_angle": str(raw.get("suggested_article_angle", "")),
            "seasonality": str(raw.get("seasonality", "evergreen")),
            "evidence_note": str(raw.get("evidence_note", "")),
            "target_country": "US",
            "discovered_at": today,
            "status": "candidate_unverified",
            "search_volume": None,
            "organic_keyword_difficulty": None,
            "sources": sources,
        })

    # Keep all discoveries, deduplicated, without changing verified keyword-bank entries.
    existing_items = existing.get("keywords", [])
    old_keys = {str(x.get("keyword", "")).strip().lower() for x in existing_items}
    for item in new_items:
        if item["keyword"].lower() not in old_keys:
            existing_items.append(item)
            old_keys.add(item["keyword"].lower())
    existing["keywords"] = existing_items
    existing["last_researched_at"] = today
    existing["target_country"] = COUNTRY
    existing["last_research_provider"] = provider
    DISCOVERED_PATH.write_text(json.dumps(existing, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    log = LOG_PATH.read_text(encoding="utf-8") if LOG_PATH.exists() else "# The Yarn Nest: Ongoing Keyword & Topic Research\n\nResearch-only log. Candidate ideas are not verified SEO metrics and never trigger publishing.\n"
    log += f"\n## Research run: {today}\n\n"
    log += f"Provider: {provider}\n\n"
    log += f"{result.get('research_summary', 'Research completed.')}\n\n"
    if new_items:
        for item in new_items:
            log += f"### {item['keyword']}\n"
            log += f"- Category: {item['category']}\n- Search intent: {item['search_intent']}\n"
            log += f"- Article angle: {item['suggested_article_angle']}\n"
            log += f"- Why useful: {item['why_useful']}\n"
            log += f"- Evidence note: {item['evidence_note']}\n"
            log += "- Status: candidate_unverified; US volume and organic KD not measured.\n\n"
    else:
        log += "No new distinct candidates were added in this run.\n\n"
    if sources:
        log += "Grounding sources returned by Google Search:\n"
        for source in sources:
            log += f"- [{source['title']}]({source['url']})\n"
        log += "\n"
    LOG_PATH.write_text(log, encoding="utf-8")
    print(f"Research completed for {COUNTRY}. Added {len(new_items)} new candidate keywords. No blog content was generated or published.")

if __name__ == "__main__":
    main()
