"""Exa.ai enrichment — Phase 1.6 fallback when Playwright + Phase 1.5 (Grok extract) didn't
fill critical product fields.

Triggers when (either):
  1. site_data.url_status != "ok"
     (Playwright/Google Search couldn't fetch the page → Phase 1.5 had nothing to extract)
  2. After Phase 1.5: BOTH `composition` AND `product_type_extracted` are empty.

Uses Exa Deep Search ($12/1k) with structured output schema.
Caches responses in `exa_cache` table for 30 days, keyed by SHA256(domain|brand|name).

WIRING NOTE: This module is created in А.1 but NOT yet called from pipeline_runner.py.
Integration happens in А.2 (replaces both google_search.py blocks).

См. также:
- pipeline_runner.py (А.2 — будет вызывать enrich_via_exa после Phase 1.5)
- app.py (А.3 — endpoints /api/exa/stats, /api/exa/clear-expired)
"""

from __future__ import annotations

import hashlib
import json as _json
import logging
import os
from datetime import datetime, timedelta
from typing import Any, Optional
from urllib.parse import urlparse

logger = logging.getLogger(__name__)


# ─── Configuration ────────────────────────────────────────────────────

EXA_SEARCH_TYPE = "deep"  # "deep" = Deep Search with structured output, $12/1k
EXA_NUM_RESULTS = 3
EXA_CACHE_TTL_DAYS = 30
EXA_SYSTEM_PROMPT = (
    "Extract product details for tariff classification: material composition, "
    "product type, target gender, age group, and key textile features. "
    "Be concise. Use null for fields you cannot determine reliably."
)

EXA_OUTPUT_SCHEMA: dict = {
    "type": "object",
    "properties": {
        "composition": {
            "type": "string",
            "description": "Material composition like '95% cotton 5% elastane' or 'leather' or 'polyester'.",
        },
        "product_type": {
            "type": "string",
            "description": "Type like 'jacket', 'dress', 'sneakers', 'perfume EDT', 'down jacket'.",
        },
        "gender": {
            "type": "string",
            "description": "men / women / unisex / children",
        },
        "knit_or_woven": {
            "type": "string",
            "description": "knit / woven (textile clothing only, else null)",
        },
        "age_group": {
            "type": "string",
            "description": "adult / child / baby",
        },
        "upper_material": {
            "type": "string",
            "description": "leather / textile / rubber (shoes only, else null)",
        },
        "key_features": {
            "type": "string",
            "description": "Comma-separated features: long sleeve, fleece, denim, satin, etc.",
        },
        "confidence": {
            "type": "string",
            "description": "high / medium / low — how confident Exa is in the extraction overall.",
        },
    },
}

# Map: key in Exa response → key in row_dict (matches Phase 1.5 EXTRACT_FIELDS)
EXA_FIELD_MAP: list[tuple[str, str]] = [
    ("composition", "composition"),
    ("product_type", "product_type_extracted"),
    ("gender", "gender_extracted"),
    ("knit_or_woven", "knit_or_woven"),
    ("age_group", "age_group"),
    ("upper_material", "upper_material"),
    ("key_features", "key_features"),
]


# ─── Feature flag + client ────────────────────────────────────────────


def is_exa_enabled() -> bool:
    """Read EXA_ENABLED env var. Default: false (safe rollout, mirrors RAG_ENABLED pattern)."""
    return os.environ.get("EXA_ENABLED", "false").lower() in ("true", "1", "yes")


def _get_exa_client():
    """Lazy import + init. Raises with a clear message if key missing or SDK not installed."""
    api_key = os.environ.get("EXA_API_KEY")
    if not api_key:
        raise RuntimeError("EXA_API_KEY is not set — Exa enrichment cannot proceed")
    try:
        from exa_py import Exa
    except ImportError as e:
        raise RuntimeError("exa-py is not installed — add it to requirements.txt") from e
    return Exa(api_key=api_key)


# ─── Cache key + trigger ──────────────────────────────────────────────


def compute_cache_key(brand: str, name: str, url: str) -> str:
    """SHA256 of '<domain>|<brand_lower>|<name_lower>'. Domain empty if URL invalid."""
    domain = ""
    if url:
        try:
            parsed = urlparse(url)
            domain = (parsed.hostname or "").lower()
        except Exception:
            domain = ""
    brand_n = (brand or "").lower().strip()
    name_n = (name or "").lower().strip()
    key_str = f"{domain}|{brand_n}|{name_n}"
    return hashlib.sha256(key_str.encode("utf-8")).hexdigest()


def should_enrich(row_dict: dict, site_data: Any) -> bool:
    """Conservative trigger — fire Exa only when we're truly short on data.

    Returns True if either:
      1. site_data is missing or url_status != "ok" (no page text at all)
      2. After Phase 1.5, both 'composition' and 'product_type_extracted' are empty
    """
    # Rule 1: no page
    url_status = getattr(site_data, "url_status", None) if site_data is not None else None
    if url_status != "ok":
        return True

    # Rule 2: Phase 1.5 didn't give us the two most critical fields
    has_composition = bool(str(row_dict.get("composition", "") or "").strip())
    has_product_type = bool(str(row_dict.get("product_type_extracted", "") or "").strip())
    if not has_composition and not has_product_type:
        return True

    return False


# ─── Query + merge ────────────────────────────────────────────────────


def _build_query(row_dict: dict) -> str:
    """Build a short query string for Exa: '<brand> <name>' (max 200 chars)."""
    brand = (row_dict.get("brand", "") or "").strip()
    name = (row_dict.get("name_en", "") or row_dict.get("name_ru", "") or "").strip()
    q = f"{brand} {name}".strip()
    return q[:200]


def merge_enrichment(row_dict: dict, exa_data: dict) -> list[str]:
    """Fill empty fields in row_dict from exa_data. Never overwrites non-empty Phase 1.5 values.

    Returns list of field keys actually filled (for logging).
    """
    filled: list[str] = []
    for exa_key, item_key in EXA_FIELD_MAP:
        existing = str(row_dict.get(item_key, "") or "").strip()
        if existing:
            continue  # Phase 1.5 already filled this — trust it
        raw = exa_data.get(exa_key)
        if raw is None:
            continue
        val = str(raw).strip()
        if not val or val.lower() in ("null", "none", "n/a"):
            continue
        row_dict[item_key] = val
        filled.append(item_key)
    return filled


# ─── Main entry point ─────────────────────────────────────────────────


def _parse_exa_response(resp: Any) -> Optional[dict]:
    """Extract the structured dict from an Exa search response. None if shape unexpected."""
    output = getattr(resp, "output", None)
    if output is None:
        return None
    content = getattr(output, "content", None)
    if content is None:
        return None
    if isinstance(content, dict):
        return content
    if isinstance(content, str):
        try:
            parsed = _json.loads(content)
            return parsed if isinstance(parsed, dict) else None
        except Exception:
            return None
    return None


def enrich_via_exa(
    items_with_data: list[tuple[int, dict, Any, str]],
    session,
    log_callback=None,
) -> dict[int, dict]:
    """Enrich items that fail should_enrich() check via Exa Deep Search.

    Args:
        items_with_data: list of (idx, row_dict, site_data, url) for ALL items in the run.
                         This function decides per-item whether to call Exa.
                         IMPORTANT: this function MUTATES row_dict in place for filled fields.
        session: SQLAlchemy session (for cache table read/write).
        log_callback: optional fn(str) — called for each item with a log line.
                       If None, falls back to print().

    Returns:
        dict {idx: {"source": "cache"|"api", "fields_filled": [...], "data": {...}}}
        — only for items where Exa actually returned something useful.
    """
    results: dict[int, dict] = {}

    if not is_exa_enabled():
        return results

    # Lazy import to avoid hard dependency at module load
    from models import ExaCache

    def _log(msg: str) -> None:
        if log_callback:
            log_callback(msg)
        else:
            print(msg)

    client = None  # lazy-init on first API call

    for idx, row_dict, site_data, url in items_with_data:
        if not should_enrich(row_dict, site_data):
            continue

        brand = row_dict.get("brand", "") or ""
        name = (row_dict.get("name_en", "") or row_dict.get("name_ru", "") or "").strip()
        if not brand.strip() and not name:
            _log(f"[EXA] idx={idx}: skip — no brand and no name")
            continue

        cache_key = compute_cache_key(brand, name, url)

        # 1. Cache lookup
        cached = (
            session.query(ExaCache)
            .filter(ExaCache.cache_key == cache_key)
            .filter(ExaCache.expires_at > datetime.utcnow())
            .first()
        )
        if cached:
            cached.hit_count = (cached.hit_count or 1) + 1
            try:
                session.commit()
            except Exception:
                session.rollback()
            exa_data = cached.response_data or {}
            if not isinstance(exa_data, dict):
                _log(f"[EXA] idx={idx}: cache HIT but data not a dict — skip")
                continue
            filled = merge_enrichment(row_dict, exa_data)
            results[idx] = {"source": "cache", "fields_filled": filled, "data": exa_data}
            _log(f"[EXA] idx={idx}: cache HIT, filled: {','.join(filled) if filled else '<none>'}")
            continue

        # 2. Lazy-init client
        if client is None:
            try:
                client = _get_exa_client()
            except Exception as e:
                _log(f"[EXA] init failed: {e} — skipping all remaining items")
                return results

        # 3. API call
        query = _build_query(row_dict)
        if not query:
            _log(f"[EXA] idx={idx}: skip — empty query")
            continue

        try:
            resp = client.search(
                query,
                type=EXA_SEARCH_TYPE,
                output_schema=EXA_OUTPUT_SCHEMA,
                system_prompt=EXA_SYSTEM_PROMPT,
                num_results=EXA_NUM_RESULTS,
            )
        except Exception as e:
            _log(f"[EXA] idx={idx}: API error — {str(e)[:120]}")
            continue

        exa_data = _parse_exa_response(resp)
        if not exa_data:
            _log(f"[EXA] idx={idx}: empty/invalid response")
            continue

        # 4. Save to cache (UPSERT — handles expired entries with same cache_key)
        cache_row = None
        try:
            existing = (
                session.query(ExaCache)
                .filter(ExaCache.cache_key == cache_key)
                .first()
            )
            if existing:
                # Expired entry with same key — refresh in place
                existing.query_text = query
                existing.response_data = exa_data
                existing.created_at = datetime.utcnow()
                existing.expires_at = datetime.utcnow() + timedelta(days=EXA_CACHE_TTL_DAYS)
                existing.hit_count = 1
                existing.fields_extracted = None
                cache_row = existing
            else:
                cache_row = ExaCache(
                    cache_key=cache_key,
                    query_text=query,
                    response_data=exa_data,
                    created_at=datetime.utcnow(),
                    expires_at=datetime.utcnow() + timedelta(days=EXA_CACHE_TTL_DAYS),
                    hit_count=1,
                )
                session.add(cache_row)
            session.commit()
        except Exception as e:
            _log(f"[EXA] idx={idx}: cache write failed — {str(e)[:80]}")
            session.rollback()
            cache_row = None

        # 5. Merge into row_dict
        filled = merge_enrichment(row_dict, exa_data)

        # Annotate which fields came from Exa (for cache analytics)
        if cache_row is not None and filled:
            try:
                cache_row.fields_extracted = {"filled": filled}
                session.commit()
            except Exception:
                session.rollback()

        results[idx] = {"source": "api", "fields_filled": filled, "data": exa_data}
        _log(f"[EXA] idx={idx}: API ok, filled: {','.join(filled) if filled else '<none>'}")

    return results
