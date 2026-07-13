"""Web step via the You.com Search API — a replacement for Playwright. Searches by product name."""
import requests
from phase1_fetch import SiteData
from config import YDC_API_KEY, YDC_SEARCH_URL, YDC_COUNT

def _parse_hits(data):
    if not isinstance(data, dict):
        return []
    if isinstance(data.get("hits"), list):
        return data["hits"]
    if isinstance(data.get("results"), dict):
        return data["results"].get("web") or []
    if isinstance(data.get("web"), list):
        return data["web"]
    return []

def _snippets(h):
    parts = []
    if h.get("description"):
        parts.append(h["description"])
    sn = h.get("snippets")
    if isinstance(sn, list):
        parts.extend([s for s in sn if isinstance(s, str)])
    elif isinstance(sn, str):
        parts.append(sn)
    return parts

def fetch_one_youcom(query, url=None):
    query = (query or url or "").strip()
    if not query:
        return SiteData(url_status="no_url")
    try:
        r = requests.get(YDC_SEARCH_URL.strip(), headers={"X-API-Key": YDC_API_KEY.strip()},
                         params={"query": query, "count": YDC_COUNT}, timeout=20)
        r.raise_for_status()
        data = r.json()
    except Exception as e:
        print(f"  [youcom] error '{query[:40]}': {e}")
        return SiteData(url_status="not_found")
    hits = _parse_hits(data)
    texts, src = [], None
    for h in hits[:YDC_COUNT]:
        if src is None:
            src = h.get("url")
        title = h.get("title") or ""
        for sn in _snippets(h):
            texts.append((title + ": " if title else "") + sn)
    product_text = "\n".join(texts)[:4000]
    return SiteData(
        product_text=product_text or None,
        meta_description=(texts[0][:500] if texts else None),
        source_url=src,
        url_status="ok" if product_text else "not_found",
    )

def fetch_all_youcom(queries, urls=None, cancel_check=None):
    urls = urls or [None] * len(queries)
    out = []
    for i, q in enumerate(queries):
        if cancel_check and cancel_check():
            out.append(SiteData(url_status="not_found"))
            continue
        print(f"  [youcom] {i+1}/{len(queries)}: {str(q)[:60]}")
        out.append(fetch_one_youcom(q, urls[i] if i < len(urls) else None))
    return out
