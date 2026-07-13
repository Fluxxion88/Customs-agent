"""Pipeline wrapper with progress callbacks for SSE streaming.

Orchestrates: Phase 1 → Phase 2 → Phase 3 (GPT) → Phase 4 (Grok) → Phase 4.5 (Sonnet arbiter) → Phase 5.
"""

import math
import threading
import time
from collections import Counter
from urllib.parse import urlparse

import openpyxl

import tnved_db
from column_detector import (
    FIELD_NAME_EN,
    FIELD_NAME_RU,
    FIELD_ORDER_NUM,
    FIELD_PRODUCT_NAME,
    FIELD_TNVED_CODE,
    FIELD_URL,
    detect_columns,
    extract_row_dicts,
    extract_urls,
)
from config import BATCH_SIZE, CLASSIFY_PROMPT_PATH, CODES_DB_RU, CODES_DB_EU, CODES_DB_US, PROMPT_RU, PROMPT_EU, PROMPT_US
from exa_enrichment import is_exa_enabled, enrich_via_exa
from llm_client import LLMClient, XAIClient, AnthropicClient
from phase1_fetch import run_phase1
from phase2_categorize import run_phase2
from phase3_classify import classify_batch, prepare_batches, prepare_items, set_prompt_path as set_phase3_prompt
from phase4_verify import verify_batch, set_prompt_path as set_phase4_prompt
from phase5_assemble import run_phase5


def _is_non_empty(value) -> bool:
    if value is None:
        return False
    if isinstance(value, float) and math.isnan(value):
        return False
    return len(str(value).strip()) > 0


def _domain(url: str) -> str:
    try:
        return urlparse(url).netloc or url[:40]
    except Exception:
        return url[:40]


class _Heartbeat:
    """Sends keepalive events every 30s to prevent Railway from killing the SSE connection."""

    def __init__(self, callback):
        self._callback = callback
        self._stop = threading.Event()
        self._thread = None

    def start(self):
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()

    def _run(self):
        while not self._stop.wait(30):
            self._callback({"type": "heartbeat", "line": "⏳ Waiting for AI response..."})


def _stringify_code(val) -> str:
    """Convert any TNVED code value to string for comparison only."""
    if val is None:
        return ""
    if isinstance(val, float):
        if math.isnan(val):
            return ""
        return str(int(val))
    return str(val).strip()


def normalize_code(code) -> str:
    """Normalize a TNVED/HS code for reliable string comparison.

    Handles: None, float (4203300000.0), string "4203300000.0", int, normal string.
    """
    if code is None:
        return ""
    if isinstance(code, float):
        if math.isnan(code):
            return ""
        return str(int(code))
    s = str(code).strip()
    if s.endswith(".0"):
        s = s[:-2]
    return s


# ── Risk filter constants ────────────────────────────────────────────

# Codes that end in these suffixes are "catch-all" in HS but are correct defaults
# for specific product categories — do NOT downgrade these.
KNOWN_GOOD_CATCHALL_CODES = {
    "7117900000",  # imitation jewelry (always "other" per customer rule)
    "6505003000",  # peaked caps
    "6505009000",  # hats without peak
    "9004109900",  # sunglasses
    "4202229000",  # textile bags
    "3301299100",  # essential oils
    "6115950000",  # socks
    "6111209000",  # children's knitwear
    "6209200000",  # children's woven garments
    "6112419000",  # women's swimwear
    "3303001000",  # concentrated perfume (Extrait/Parfum) — PRIORITY-7
    "3303009000",  # eau de toilette/parfum (EDT/EDP/cologne/mist) — PRIORITY-7
    "9503009909",  # toys, other
    "9615900000",  # hair accessories
    "4203300000",  # belts
    "6404199000",  # footwear, textile
    "6403999800",  # footwear, leather
    "6109100000",  # T-shirts, cotton
}

# Substrings in reasoning that signal AI uncertainty — trigger yellow downgrade.
UNCERTAINTY_MARKERS = [
    # Russian
    "по умолчанию", "по дефолту", "сайт недоступен", "недоступен",
    "состав не указан", "состав неизвестен", "состав не подтверж",
    "не уверен", "неоднозначно",
    "материал не указан", "без указания", "без сайта", "medium confidence",
    # English
    "default to", "default for", "fallback", "site unavailable",
    "site is unavailable", "site not available", "without composition",
    "no composition", "no fabric data", "no material",
    "material not specified", "ambiguous", "low confidence",
]


# If True — old behavior: low confidence of ANY model (including the rejected one)
# downgrades green to yellow. If False — Stage 1 is disabled; confidence is controlled
# only by Stage 2 (strict green gate), which looks exclusively at the agreeing pair.
# Set True for an A/B comparison of the old and new behavior.
LOW_CONF_OVERRIDE_USES_ALL_MODELS = False


# ── Phase 4.5: Sonnet arbiter ────────────────────────────────────────

_active_prompt_path = None


def _load_classify_prompt() -> str:
    path = _active_prompt_path or CLASSIFY_PROMPT_PATH
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def _format_codes_list(codes: list[dict]) -> str:
    lines = []
    for c in codes:
        lines.append(f"{c['code']} — {c['desc']}")
    return "\n".join(lines)


def _format_extracted_data(item: dict) -> str:
    """Format extracted product data block for LLM prompt. Skips null/empty fields."""
    fields = [
        ("Composition", item.get("composition", "")),
        ("Product type", item.get("product_type_extracted", "")),
        ("Knit/woven", item.get("knit_or_woven", "")),
        ("Gender", item.get("gender_extracted", "")),
        ("Age group", item.get("age_group", "")),
        ("Size", item.get("size_hint", "")),
        ("Upper material (footwear)", item.get("upper_material", "")),
        ("Features", item.get("key_features", "")),
    ]
    lines = []
    for label, val in fields:
        if val and val.strip():
            lines.append(f"  {label}: {val}")
    if not lines:
        return ""
    return "DATA EXTRACTED FROM THE SITE:\n" + "\n".join(lines)


def _format_items_for_arbiter(items: list[dict], max_site_len: int = 0) -> str:
    """Format items for Sonnet arbiter — same format as Phase 3 classify."""
    lines = []
    for item in items:
        parts = [f"idx={item['idx']}"]
        for key in ["type", "brand", "color_size", "name_ru", "name_en"]:
            if item.get(key):
                parts.append(f"{key}={item[key]}")
        header = ", ".join(parts)
        site_summary = item.get("site_summary", "SITE: unavailable")
        if max_site_len > 0 and len(site_summary) > max_site_len:
            site_summary = site_summary[:max_site_len] + "..."
        entry = f"{header}\n    {site_summary}"
        extracted = _format_extracted_data(item)
        if extracted:
            entry += f"\n    {extracted}"
        lines.append(entry)
    return "\n\n".join(lines)


def phase45_arbitrate(
    anthropic_client: AnthropicClient,
    conflict_items: list[dict],
    all_items: list[dict],
) -> dict[int, dict]:
    """Phase 4.5: Sonnet classifies items from scratch (same prompt as Phase 3).

    Args:
        anthropic_client: AnthropicClient instance
        conflict_items: list of item dicts that had CONFLICT between Phase 3 and Phase 4
        all_items: full items list (for looking up item data)

    Returns:
        dict mapping idx -> {"code": str, "confidence": str, ...}
    """
    if not conflict_items:
        return {}

    # Collect codes for all conflict items
    seen = set()
    all_codes = []
    for item in conflict_items:
        for group in item.get("categories", []):
            if group == "unknown":
                continue
            for code_entry in tnved_db.get_codes_for_group(group):
                if code_entry["code"] not in seen:
                    seen.add(code_entry["code"])
                    all_codes.append(code_entry)

    codes_list_str = _format_codes_list(all_codes)

    # Use classify.txt prompt — same as Phase 3
    classify_prompt = _load_classify_prompt()
    system_prompt = classify_prompt.replace("{codes_list}", codes_list_str)
    system_prompt = system_prompt.replace("{items}", "")
    # Remove {examples} if present (Sonnet doesn't need examples)
    system_prompt = system_prompt.replace("{examples}", "")

    user_prompt = _format_items_for_arbiter(conflict_items)

    results = {}
    for _attempt in range(2):
        results = {}
        try:
            batch_results = anthropic_client.call(user_prompt, system_prompt)
            for res in batch_results:
                idx = res.get("idx")
                if idx is None:
                    continue
                code_c = normalize_code(res.get("code"))

                # Validate code exists in DB (Bug 1: arbiter code validation)
                if code_c and not tnved_db.code_exists(code_c):
                    print(f"  WARNING (Sonnet): Code {code_c} for item {idx} not in DB, retrying single...")
                    item_data = next((it for it in conflict_items if it["idx"] == idx), None)
                    if item_data:
                        try:
                            single = anthropic_client.call(
                                _format_items_for_arbiter([item_data]), system_prompt
                            )
                            if single:
                                rc = normalize_code(single[0].get("code"))
                                if rc and tnved_db.code_exists(rc):
                                    res = single[0]
                                    code_c = rc
                                else:
                                    print(f"  WARNING (Sonnet): Retry also invalid for item {idx}")
                                    code_c = None
                            else:
                                code_c = None
                        except Exception as _e2:
                            print(f"  WARNING (Sonnet): Retry failed for item {idx}: {_e2}")
                            code_c = None
                    else:
                        code_c = None

                results[idx] = {
                    "code": code_c,
                    "confidence": res.get("confidence", "low"),
                    "name_ru": res.get("name_ru", ""),
                    "reasoning": res.get("reasoning", ""),
                }
            break  # success — exit retry loop
        except Exception as e:
            if _attempt == 0:
                print(f"  ERROR in Phase 4.5 arbiter (Sonnet) attempt 1: {e}, retrying in 5s...")
                time.sleep(5)
            else:
                print(f"  ERROR in Phase 4.5 arbiter (Sonnet) attempt 2: {e}, leaving conflicts as CONFLICT")

    return results


def _code_in_nomenclature(code: str) -> bool:
    """Return True if code exists in the DB or is a known-good catch-all."""
    if code in KNOWN_GOOD_CATCHALL_CODES:
        return True
    return tnved_db.code_exists(code)


def resolve_codes(item_idx: int, all_classify: list, all_verify: list, arbiter_results: dict) -> None:
    """Resolve final code by comparing Phase 3 (GPT), Phase 4 (Grok), Phase 4.5 (Sonnet).

    Modifies all_verify[item_idx] in-place.
    """
    code_a = normalize_code(all_classify[item_idx].get("code"))  # GPT
    code_b = normalize_code(all_verify[item_idx].get("verify_code"))  # Grok

    if code_a == code_b:
        # Two different models/providers agree = GREEN — but only if the code is real
        if code_a and not _code_in_nomenclature(code_a):
            print(f"  [guard] final code {code_a} not in nomenclature → CONFLICT (idx={item_idx})")
            all_verify[item_idx]["status"] = "CONFLICT"
            all_verify[item_idx]["comment"] = f"Guard: final code {code_a} not in nomenclature."
            return
        all_verify[item_idx]["status"] = "VERIFIED"
        all_verify[item_idx]["comment"] = f"Match: Classifier + Verifier: {code_a}"
        return

    # Codes differ — check arbiter
    arbiter = arbiter_results.get(item_idx)
    if not arbiter:
        # Arbiter failed or wasn't called — stay CONFLICT
        all_verify[item_idx]["status"] = "CONFLICT"
        all_verify[item_idx]["comment"] = f"Needs review. Classifier: {code_a}, Verifier: {code_b}. Decider unavailable."
        return

    code_c = normalize_code(arbiter.get("code"))  # Decider

    if code_c == code_a:
        if code_a and not _code_in_nomenclature(code_a):
            print(f"  [guard] final code {code_a} not in nomenclature → CONFLICT (idx={item_idx})")
            all_verify[item_idx]["status"] = "CONFLICT"
            all_verify[item_idx]["comment"] = f"Guard: final code {code_a} not in nomenclature."
            return
        all_verify[item_idx]["status"] = "VERIFIED"
        all_verify[item_idx]["verify_code"] = code_a
        all_verify[item_idx]["classify_code"] = code_a
        all_verify[item_idx]["comment"] = f"Match: Classifier + Decider: {code_a} (Verifier: {code_b})"
    elif code_c == code_b:
        if code_b and not _code_in_nomenclature(code_b):
            print(f"  [guard] final code {code_b} not in nomenclature → CONFLICT (idx={item_idx})")
            all_verify[item_idx]["status"] = "CONFLICT"
            all_verify[item_idx]["comment"] = f"Guard: final code {code_b} not in nomenclature."
            return
        # Verifier + Decider agree — use Verifier's code
        all_classify[item_idx]["code"] = code_b
        all_verify[item_idx]["status"] = "VERIFIED"
        all_verify[item_idx]["verify_code"] = code_b
        all_verify[item_idx]["classify_code"] = code_b
        all_verify[item_idx]["comment"] = f"Match: Verifier + Decider: {code_b} (Classifier: {code_a})"
    else:
        # All three different — YELLOW
        all_classify[item_idx]["code"] = code_a  # keep Classifier as default
        all_verify[item_idx]["status"] = "CONFLICT"
        all_verify[item_idx]["comment"] = f"No match. Classifier: {code_a}, Verifier: {code_b}, Decider: {code_c}"


def _apply_risk_filter(
    item_idx: int,
    all_classify: list,
    all_verify: list,
) -> bool:
    """Post-filter: downgrade VERIFIED → CONFLICT when AI shows uncertainty markers.

    Returns True if downgraded, False otherwise.
    Modifies all_verify[item_idx] in-place: status, comment.
    """
    if all_verify[item_idx].get("status") != "VERIFIED":
        return False

    code = normalize_code(all_classify[item_idx].get("code", ""))
    if not code:
        return False

    if code in KNOWN_GOOD_CATCHALL_CODES:
        return False

    risks = []

    # Trigger A — catch-all code suffix or .90xx subheading
    if code.endswith(("9000", "9009", "8000", "8009")):
        risks.append(f"catchall code ending in {code[-4:]}")
    elif len(code) >= 6 and code[4:6] == "90":
        risks.append(f"catchall subcode .90xx in {code}")

    # Trigger B — uncertainty phrases in classifier or verifier reasoning
    cls_reasoning = str(all_classify[item_idx].get("reasoning", "")).lower()
    ver_reasoning = str(all_verify[item_idx].get("reasoning", "")).lower()
    combined = cls_reasoning + " " + ver_reasoning
    found_markers = [m for m in UNCERTAINTY_MARKERS if m in combined]
    if found_markers:
        risks.append(f"uncertainty markers: {', '.join(found_markers[:3])}")

    # Trigger C — explicit low confidence from classifier
    if str(all_classify[item_idx].get("confidence", "")).lower() == "low":
        risks.append("confidence=low")

    if not risks:
        return False

    original_comment = all_verify[item_idx].get("comment", "")
    all_verify[item_idx]["status"] = "CONFLICT"
    all_verify[item_idx]["comment"] = f"Risk filter: {' | '.join(risks)}. Original: {original_comment}"
    return True


def green_pair_is_high(comment: str, classify_conf, verify_conf, arbiter_conf) -> bool:
    """Strict green gate: the model pair that agreed on the final code — are both 'high'?
    The rejected model's confidence is ignored. True iff both members of the pair are high."""
    def _c(v):
        return str(v or "").strip().lower()
    cl, ve, ar = _c(classify_conf), _c(verify_conf), _c(arbiter_conf)
    if "Classifier + Decider" in comment:
        pair = (cl, ar)
    elif "Verifier + Decider" in comment:
        pair = (ve, ar)
    else:  # "Classifier + Verifier" or fallback
        pair = (cl, ve)
    return pair[0] == "high" and pair[1] == "high"


# ── Main pipeline ────────────────────────────────────────────────────

def run_pipeline_with_callbacks(input_path: str, output_path: str, callback, mode: str = "verify", cancel_check=None, code_base: str = "ru"):
    """Run the full pipeline with SSE callbacks.

    Args:
        mode: "fill" — codes were empty, fill from scratch (green/yellow only)
              "verify" — codes existed, compare and correct (green/red/yellow)
        cancel_check: optional callable that raises CancelledError if task was cancelled
        code_base: "ru" for EAEU HS, "eu" for EU Combined Nomenclature, "us" for US HTS
    """
    t0 = time.time()

    # Configure DB and prompt based on code_base
    if code_base == "eu":
        tnved_db.set_db_path(CODES_DB_EU)
        active_prompt_path = PROMPT_EU
        callback({"type": "log", "line": "🇪🇺 Code base: EU Combined Nomenclature (TARIC)"})
    elif code_base == "us":
        tnved_db.set_db_path(CODES_DB_US)
        active_prompt_path = PROMPT_US
        callback({"type": "log", "line": "🇺🇸 Code base: US HTS"})
    else:
        tnved_db.set_db_path(CODES_DB_RU)
        active_prompt_path = PROMPT_RU
        callback({"type": "log", "line": "🇷🇺 Code base: EAEU HS"})

    # Set prompt path for Phase 3, Phase 4, and arbiter
    global _active_prompt_path
    _active_prompt_path = active_prompt_path
    set_phase3_prompt(active_prompt_path)
    set_phase4_prompt(active_prompt_path)

    # --- Load input ---
    wb = openpyxl.load_workbook(input_path)
    ws = wb.worksheets[0]
    headers = [ws.cell(1, c).value for c in range(1, ws.max_column + 1)]
    raw_rows = []
    for r in range(2, ws.max_row + 1):
        raw_rows.append([ws.cell(r, c).value for c in range(1, ws.max_column + 1)])
    wb.close()

    fmt = detect_columns(headers)

    # Filter completely empty rows only (preserve rows with any data)
    def _is_completely_empty(row):
        return all(
            v is None
            or (isinstance(v, str) and v.strip() == "")
            or (isinstance(v, float) and math.isnan(v))
            for v in row
        )

    total_raw = len(raw_rows)
    raw_rows = [r for r in raw_rows if not _is_completely_empty(r)]
    total = len(raw_rows)
    removed = total_raw - total
    mode_label = "Filling codes" if mode == "fill" else "Verifying and correcting"
    callback({"type": "log", "line": f"📦 {mode_label}: {total} items (from {total_raw} rows)"})
    if removed > 0:
        callback({"type": "log", "line": f"   Removed {removed} completely empty rows"})

    row_dicts = extract_row_dicts(raw_rows, fmt)
    urls = extract_urls(raw_rows, fmt)

    # --- Phase 1: Fetch URLs ---
    callback({"type": "log", "line": ""})

    from config import WEB_PROVIDER
    if WEB_PROVIDER == "youcom":
        callback({"type": "log", "line": "🔍 Phase 1: Fetching via You.com search..."})
        from web_youcom import fetch_all_youcom
        queries = [(str(row_dicts[i].get("name_ru") or "") + " " + str(row_dicts[i].get("name_en") or "")).strip() for i in range(len(urls))]
        site_data = fetch_all_youcom(queries, urls, cancel_check=cancel_check)
    else:
        callback({"type": "log", "line": "🔍 Phase 1: Fetching product pages (Playwright)..."})
        site_data = run_phase1(urls, cancel_check=cancel_check)
    callback({"type": "log", "line": f"✅ Phase 1 complete — elapsed {round(time.time()-t0)}s"})

    ok_count = blocked_count = notfound_count = timeout_count = 0
    for i, sd in enumerate(site_data):
        row_num = i + 1
        status = sd.url_status

        if status == "ok":
            ok_count += 1
        elif status == "blocked":
            blocked_count += 1
        elif status in ("not_found", "product_removed", "no_url"):
            notfound_count += 1
        else:
            timeout_count += 1

        if row_num % 10 == 0 or row_num == total:
            callback({"type": "log", "line": (
                f"  Fetched {row_num}/{total} "
                f"({ok_count} ok, {blocked_count} blocked, "
                f"{notfound_count} unavailable"
                + (f", {timeout_count} timeout" if timeout_count else "")
                + ")"
            )})

        callback({"type": "progress", "current": row_num, "total": total})

    # --- Create LLM clients ---
    client = LLMClient()          # OpenAI — Phase 2 + Phase 3
    xai_client = XAIClient()      # xAI Grok — Phase 1.5 + Phase 4
    anthropic_client = AnthropicClient()  # Anthropic Sonnet — Phase 4.5

    # --- Phase 1.5: Extract product data via Grok (batched) ---
    callback({"type": "log", "line": ""})
    callback({"type": "log", "line": "🧵 Phase 1.5: Extracting product data..."})

    EXTRACT_SYSTEM = (
        'You are a product data extraction tool. For each product below, extract ALL of these fields '
        'from the product page text. If a field is not found, use null. '
        'Fields: composition, product_type (t-shirt/sweater/blouse/jacket/trousers/dress/shoes/bag/etc), '
        'knit_or_woven (knit/woven/null), gender (male/female/unisex/children), '
        'age_group (adult/child/baby), size_hint (116 cm/6 years/S/42/etc), '
        'upper_material (leather/textile/rubber — for shoes only), '
        'key_features (long sleeve/ribbed/fleece/denim/satin/pique/etc).'
    )

    EXTRACT_FIELDS = [
        ("composition", "composition"),
        ("product_type", "product_type_extracted"),
        ("knit_or_woven", "knit_or_woven"),
        ("gender", "gender_extracted"),
        ("age_group", "age_group"),
        ("size_hint", "size_hint"),
        ("upper_material", "upper_material"),
        ("key_features", "key_features"),
    ]

    EXTRACT_BATCH_SIZE = 15

    # Collect items that have usable site text
    extract_work = []  # list of (original_index, site_text)
    for i, sd in enumerate(site_data):
        if sd.url_status == "ok":
            site_text = sd.get_summary_for_llm()[:3000]
            if site_text and len(site_text.strip()) >= 50:
                extract_work.append((i, site_text))

    extracted_count = 0

    if extract_work:
        import json as _json

        total_extract_batches = math.ceil(len(extract_work) / EXTRACT_BATCH_SIZE)
        callback({"type": "log", "line": f"   {len(extract_work)} items with data, {total_extract_batches} batches of {EXTRACT_BATCH_SIZE}"})

        for batch_idx in range(total_extract_batches):
            if cancel_check:
                cancel_check()

            batch_start = batch_idx * EXTRACT_BATCH_SIZE
            batch_end = min(batch_start + EXTRACT_BATCH_SIZE, len(extract_work))
            batch = extract_work[batch_start:batch_end]
            batch_num = batch_idx + 1

            callback({"type": "log", "line": f"   🧵 Phase 1.5: batch {batch_num}/{total_extract_batches} ({len(batch)} items)..."})

            # Build batch prompt
            prompt_parts = []
            for j, (orig_idx, site_text) in enumerate(batch):
                name = row_dicts[orig_idx].get("name_en", "") or row_dicts[orig_idx].get("name_ru", "") or f"Item {orig_idx}"
                prompt_parts.append(f"=== PRODUCT idx={orig_idx} ({name[:60]}) ===\n{site_text}")
            batch_prompt = "\n\n".join(prompt_parts)

            try:
                results = xai_client.call_extract_batch(batch_prompt, EXTRACT_SYSTEM, max_tokens=4096, timeout=120)

                # Map results back by idx
                results_by_idx = {}
                for res in results:
                    idx = res.get("idx")
                    if idx is not None:
                        results_by_idx[int(idx)] = res

                batch_extracted = 0
                for orig_idx, _ in batch:
                    data = results_by_idx.get(orig_idx)
                    if not data:
                        continue

                    has_any = False
                    for json_key, item_key in EXTRACT_FIELDS:
                        val = data.get(json_key)
                        if val is not None and str(val).strip() and str(val).strip().lower() != "null":
                            row_dicts[orig_idx][item_key] = str(val).strip()
                            has_any = True

                    if has_any:
                        extracted_count += 1
                        batch_extracted += 1

                callback({"type": "log", "line": f"   ✅ Batch {batch_num}/{total_extract_batches}: extracted {batch_extracted}/{len(batch)}"})
            except Exception as e:
                callback({"type": "log", "line": f"   ⚠️ Batch {batch_num}/{total_extract_batches}: error — {str(e)[:80]}"})
                print(f"  Phase 1.5: batch {batch_num} failed: {e}")

            callback({"type": "progress", "current": batch_end, "total": len(extract_work)})

    callback({"type": "log", "line": f"🧵 Phase 1.5 done: data extracted for {extracted_count} of {total} items"})
    callback({"type": "log", "line": f"✅ Phase 1.5 complete — elapsed {round(time.time()-t0)}s"})

    # --- Phase 1.6: Exa.ai enrichment (fallback for items with missing data) ---
    if is_exa_enabled():
        callback({"type": "log", "line": ""})
        callback({"type": "log", "line": "🌐 Phase 1.6: Exa.ai enrichment (fallback)..."})

        items_for_exa = [
            (i, row_dicts[i], site_data[i], urls[i] or "")
            for i in range(total)
        ]

        enriched_results: dict = {}
        try:
            from database import SessionLocal
            with SessionLocal() as exa_session:
                def _exa_log(msg: str):
                    callback({"type": "log", "line": f"   {msg}"})
                enriched_results = enrich_via_exa(items_for_exa, exa_session, log_callback=_exa_log)
        except Exception as e:
            callback({"type": "log", "line": f"   ⚠️ Exa enrichment crashed: {str(e)[:120]}"})

        cache_hits = sum(1 for r in enriched_results.values() if r.get("source") == "cache")
        api_calls = sum(1 for r in enriched_results.values() if r.get("source") == "api")
        callback({"type": "log", "line": (
            f"🌐 Phase 1.6 done: {len(enriched_results)} items enriched "
            f"(cache HIT: {cache_hits}, API calls: {api_calls})"
        )})
        callback({"type": "log", "line": f"✅ Phase 1.6 complete — elapsed {round(time.time()-t0)}s"})
    else:
        callback({"type": "log", "line": "🌐 Phase 1.6: Exa enrichment skipped (EXA_ENABLED=false)"})

    # --- Phase 2: Categorize ---
    callback({"type": "log", "line": ""})
    callback({"type": "log", "line": "📂 Phase 2: Categorizing products..."})
    categories = run_phase2(row_dicts, site_data, client)
    primary_counts = Counter(cats[0] for cats in categories)
    for cat, cnt in sorted(primary_counts.items()):
        callback({"type": "log", "line": f"   Group {cat}: {cnt} items"})
    callback({"type": "log", "line": f"✅ Phase 2 complete — elapsed {round(time.time()-t0)}s"})

    # --- Prepare batches ---
    items = prepare_items(row_dicts, categories, site_data)
    batches = prepare_batches(items)
    total_batches = len(batches)

    # Time estimate: GPT+Grok parallel per batch (~17s each), + potential Sonnet arbiter
    est_minutes = math.ceil(total_batches * 17 / 60)
    callback({"type": "log", "line": ""})
    callback({"type": "log", "line": f"⏱ Estimated time: ~{est_minutes} min ({total_batches} batches, parallel classification)"})

    # --- Phase 3 + 4: Classify (GPT + Grok PARALLEL) per batch ---
    from concurrent.futures import ThreadPoolExecutor

    callback({"type": "log", "line": ""})
    callback({"type": "log", "line": "🤖 Phase 3+4: AI classification (Classifier + Verifier in parallel)..."})

    heartbeat = _Heartbeat(callback)

    all_classify = [None] * total  # Phase 3 (GPT) results
    all_grok = [None] * total      # Phase 4 (Grok) results
    classified_so_far = 0

    for batch_idx, batch in enumerate(batches):
        if cancel_check:
            cancel_check()

        batch_num = batch_idx + 1
        batch_items = batch["items"]
        batch_size = len(batch_items)

        callback({"type": "log", "line": f"📦 Batch {batch_num}/{total_batches}: classifying {batch_size} items (Classifier + Verifier)..."})

        # Build RAG context once per batch — shared by both classifier and verifier
        batch_rag_block = ""
        try:
            from rag_embeddings import is_rag_enabled, build_rag_context_for_items
            if is_rag_enabled():
                batch_rag_block = build_rag_context_for_items(batch_items)
        except Exception as _rag_err:
            print(f"  [RAG] error building context for batch {batch_num}: {_rag_err}")

        heartbeat.start()

        # Run GPT and Grok in parallel
        gpt_results = None
        grok_results = None
        gpt_error = None
        grok_error = None

        def _run_gpt():
            return classify_batch(client, batch, cancel_check=cancel_check, rag_block=batch_rag_block)

        def _run_grok():
            return verify_batch(xai_client, batch, cancel_check=cancel_check, rag_block=batch_rag_block)

        with ThreadPoolExecutor(max_workers=2) as executor:
            future_gpt = executor.submit(_run_gpt)
            future_grok = executor.submit(_run_grok)

            try:
                gpt_results = future_gpt.result(timeout=180)
            except Exception as e:
                gpt_error = e
                print(f"  ERROR GPT batch {batch_num}: {e}")

            try:
                grok_results = future_grok.result(timeout=180)
            except Exception as e:
                grok_error = e
                print(f"  ERROR Grok batch {batch_num}: {e}")

        heartbeat.stop()

        # Retry failed models once after 10s
        if gpt_error and not gpt_results:
            callback({"type": "log", "line": f"   ⚠️ Classifier error in batch {batch_num}, retrying in 10s..."})
            time.sleep(10)
            try:
                gpt_results = classify_batch(client, batch, cancel_check=cancel_check, rag_block=batch_rag_block)
                gpt_error = None
            except Exception as e:
                gpt_error = e
                print(f"  ERROR GPT batch {batch_num} retry: {e}")

        if grok_error and not grok_results:
            callback({"type": "log", "line": f"   ⚠️ Verifier error in batch {batch_num}, retrying in 10s..."})
            time.sleep(10)
            try:
                grok_results = verify_batch(xai_client, batch, cancel_check=cancel_check, rag_block=batch_rag_block)
                grok_error = None
            except Exception as e:
                grok_error = e
                print(f"  ERROR Grok batch {batch_num} retry: {e}")

        # Process GPT results
        if gpt_results:
            for cr in gpt_results:
                raw_idx = cr.get("idx")
                try:
                    idx_int = int(raw_idx)
                except (TypeError, ValueError):
                    print(f"  WARNING: GPT result has non-integer idx={raw_idx!r}, skipping")
                    continue
                if idx_int < 0 or idx_int >= total:
                    print(f"  WARNING: GPT result has out-of-range idx={idx_int} (total={total}), skipping")
                    continue
                all_classify[idx_int] = cr
        else:
            # GPT failed both attempts — mark all items in batch as api_error
            callback({"type": "log", "line": f"   ⚠️ Classifier failed batch {batch_num}: {str(gpt_error)[:60]}"})
            for item in batch_items:
                all_classify[item["idx"]] = {
                    "idx": item["idx"], "code": None, "name_ru": item.get("name_ru", ""),
                    "confidence": "none", "status": "api_error",
                    "reasoning": "Classifier API unavailable",
                }

        # Process Grok results
        if grok_results:
            for gr in grok_results:
                raw_idx = gr.get("idx")
                try:
                    idx_int = int(raw_idx)
                except (TypeError, ValueError):
                    print(f"  WARNING: Grok result has non-integer idx={raw_idx!r}, skipping")
                    continue
                if idx_int < 0 or idx_int >= total:
                    print(f"  WARNING: Grok result has out-of-range idx={idx_int} (total={total}), skipping")
                    continue
                all_grok[idx_int] = gr
        else:
            # Grok failed both attempts — mark all items in batch as api_error
            callback({"type": "log", "line": f"   ⚠️ Verifier failed batch {batch_num}: {str(grok_error)[:60]}"})
            for item in batch_items:
                all_grok[item["idx"]] = {
                    "idx": item["idx"], "code": None, "name_ru": item.get("name_ru", ""),
                    "confidence": "none", "status": "api_error",
                    "reasoning": "Verifier API unavailable",
                }

        classified_so_far += batch_size

        # Count matches/conflicts for this batch
        batch_matches = 0
        batch_conflicts = 0
        for item in batch_items:
            idx = item["idx"]
            code_a = normalize_code(all_classify[idx].get("code"))
            code_b = normalize_code(all_grok[idx].get("code"))
            if code_a and code_b and code_a == code_b:
                batch_matches += 1
            else:
                batch_conflicts += 1

        callback({"type": "log", "line": f"   ✅ Batch {batch_num}/{total_batches}: {batch_matches} matches, {batch_conflicts} conflicts"})
        callback({"type": "progress", "current": classified_so_far, "total": total})

    callback({"type": "log", "line": f"✅ Phase 3+4 complete — elapsed {round(time.time()-t0)}s"})

    # Fill any missing results (safety net)
    for i in range(total):
        if all_classify[i] is None:
            all_classify[i] = {
                "idx": i,
                "code": None,
                "name_ru": row_dicts[i].get("name_ru", ""),
                "confidence": "none",
                "status": "api_error",
                "reasoning": "API unavailable, manual classification required",
            }
        if all_grok[i] is None:
            all_grok[i] = {
                "idx": i,
                "code": None,
                "name_ru": row_dicts[i].get("name_ru", ""),
                "confidence": "none",
                "status": "api_error",
                "reasoning": "API unavailable (Verifier), manual classification required",
            }

    # ── Build all_verify from comparison of GPT vs Grok ──
    all_verify = [None] * total
    for i in range(total):
        code_a = normalize_code(all_classify[i].get("code"))
        code_b = normalize_code(all_grok[i].get("code"))
        gpt_err = all_classify[i].get("status") == "api_error"
        grok_err = all_grok[i].get("status") == "api_error"

        if gpt_err and grok_err:
            status = "UNVERIFIED"
        elif gpt_err or grok_err:
            status = "CONFLICT"
        elif code_a == code_b:
            status = "VERIFIED"
        else:
            status = "CONFLICT"

        all_verify[i] = {
            "idx": i,
            "verify_code": code_b,
            "classify_code": code_a,
            "status": status,
            "confidence": all_grok[i].get("confidence", "low"),
            "reasoning": all_grok[i].get("reasoning", ""),
            "verify_reasoning": all_grok[i].get("reasoning", ""),
        }

    # Count totals
    total_verified = sum(1 for v in all_verify if v["status"] == "VERIFIED")
    total_conflicts = sum(1 for v in all_verify if v["status"] == "CONFLICT")
    callback({"type": "log", "line": ""})
    callback({"type": "log", "line": f"📊 Total: {total_verified} matches (Classifier+Verifier), {total_conflicts} conflicts"})

    # ── Phase 4.5: Sonnet arbiter (ONLY for conflicts) ──
    conflict_indices = [
        i for i in range(total)
        if all_verify[i].get("status") == "CONFLICT"
    ]

    arbiter_results = {}
    if conflict_indices:
        callback({"type": "log", "line": ""})
        # Log sample conflicts for debugging
        for ci in conflict_indices[:3]:
            ca = normalize_code(all_classify[ci].get("code"))
            cb = normalize_code(all_grok[ci].get("code"))
            callback({"type": "log", "line": f"   Conflict: row {ci+1} — Classifier: {ca}, Verifier: {cb}"})

        callback({"type": "log", "line": f"⚖️ Phase 4.5: Decider arbitration for {len(conflict_indices)} conflicts..."})

        # Batch conflict items for Sonnet (same BATCH_SIZE)
        conflict_items = [items[i] for i in conflict_indices]
        for batch_start in range(0, len(conflict_items), BATCH_SIZE):
            if cancel_check:
                cancel_check()

            batch_end = min(batch_start + BATCH_SIZE, len(conflict_items))
            batch_conflict = conflict_items[batch_start:batch_end]
            batch_num = batch_start // BATCH_SIZE + 1
            total_arb_batches = math.ceil(len(conflict_items) / BATCH_SIZE)

            callback({"type": "log", "line": f"   ⚖️ Decider batch {batch_num}/{total_arb_batches} ({len(batch_conflict)} items)..."})

            heartbeat.start()
            batch_arbiter = phase45_arbitrate(anthropic_client, batch_conflict, items)
            heartbeat.stop()

            if not batch_arbiter:
                callback({"type": "log", "line": f"   ⚠️ Decider batch {batch_num}: no results returned"})
            else:
                arbiter_results.update(batch_arbiter)

            callback({"type": "log", "line": f"   ✅ Arbitration: {len(arbiter_results)}/{len(conflict_indices)} processed"})

        callback({"type": "log", "line": f"✅ Phase 4.5 complete — elapsed {round(time.time()-t0)}s"})
        # Log how many conflicts Sonnet actually resolved
        unresolved = [i for i in conflict_indices if i not in arbiter_results]
        if unresolved:
            callback({"type": "log", "line": f"   ⚠️ Decider did not respond for {len(unresolved)} items — will be flagged"})

    # ── Resolve codes: Python comparison (NOT LLM) ──
    for i in range(total):
        if all_verify[i].get("status") in ("VERIFIED", "UNVERIFIED"):
            # Already verified or unverified (API error) — keep as is
            if all_verify[i].get("status") == "VERIFIED":
                code_a = normalize_code(all_classify[i].get("code"))
                all_verify[i]["comment"] = f"Match: Classifier + Verifier: {code_a}"
            continue
        # CONFLICT items — resolve with arbiter
        resolve_codes(i, all_classify, all_verify, arbiter_results)

    # ── Store reasoning from all models into all_verify for Phase 5 output ──
    for i in range(total):
        all_verify[i]["classify_reasoning"] = all_classify[i].get("reasoning", "")
        arbiter = arbiter_results.get(i)
        all_verify[i]["arbiter_reasoning"] = arbiter.get("reasoning", "") if arbiter else ""

    # ── Confidence override ──
    # LOW_CONF_OVERRIDE_USES_ALL_MODELS=True : old mode — ANY model low → CONFLICT
    #   (includes the rejected model, may produce extra yellows)
    # LOW_CONF_OVERRIDE_USES_ALL_MODELS=False: new mode — Stage 1 disabled;
    #   Stage 2 (strict green gate) below is the only confidence gate, and it already
    #   looks only at the agreeing pair. The missing_data annotation in reasoning
    #   is preserved, but does not downgrade the color.
    confidence_forced = 0
    # Indices where at least one model = low (the old Stage 1 would have downgraded them).
    # Used below to count gate_fix_kept after Stage 2.
    old_override_candidates: set[int] = set()
    for i in range(total):
        if all_verify[i].get("status") != "VERIFIED":
            continue

        classify_conf = all_classify[i].get("confidence", "medium")
        verify_conf = all_verify[i].get("confidence", "medium")
        arbiter_conf = arbiter_results.get(i, {}).get("confidence")

        all_confs = [classify_conf, verify_conf]
        if arbiter_conf:
            all_confs.append(arbiter_conf)
        any_low = any(c == "low" for c in all_confs)

        if LOW_CONF_OVERRIDE_USES_ALL_MODELS:
            if any_low:
                all_verify[i]["status"] = "CONFLICT"
                confidence_forced += 1
                comment = all_verify[i].get("comment", "")
                all_verify[i]["comment"] = f"{comment} [LOW CONFIDENCE override]"
                missing = all_classify[i].get("missing_data", "")
                old_reasoning = all_classify[i].get("reasoning", "")
                if missing:
                    all_classify[i]["reasoning"] = f"⚠️ Insufficient data: {missing} | {old_reasoning}"
        else:
            if any_low:
                old_override_candidates.add(i)
                # Preserve the missing_data annotation in reasoning, but do NOT downgrade the color —
                # confidence is controlled by Stage 2 (strict green gate) via the agreeing pair.
                missing = all_classify[i].get("missing_data", "")
                old_reasoning = all_classify[i].get("reasoning", "")
                if missing:
                    all_classify[i]["reasoning"] = f"⚠️ Insufficient data: {missing} | {old_reasoning}"

    if LOW_CONF_OVERRIDE_USES_ALL_MODELS and confidence_forced > 0:
        callback({"type": "log", "line": f"⚠️ {confidence_forced} items flagged due to low confidence"})

    # ── Strict green gate: green ONLY if the agreeing pair are both "high" ──
    # Business rule (Oleg/Andrey, 2026-06): greens are not re-checked, so
    # both models that converged on the final code must be high. Everything else → yellow.
    # The rejected model's confidence does not count. The accuracy metric is unchanged (it ignores color).
    strict_gate_forced = 0
    for i in range(total):
        if all_verify[i].get("status") != "VERIFIED":
            continue
        classify_conf = all_classify[i].get("confidence")
        verify_conf = all_verify[i].get("confidence")
        arbiter_conf = (arbiter_results.get(i) or {}).get("confidence")
        comment = all_verify[i].get("comment", "")
        if not green_pair_is_high(comment, classify_conf, verify_conf, arbiter_conf):
            all_verify[i]["status"] = "CONFLICT"
            all_verify[i]["comment"] = (
                f"{comment} [STRICT GREEN GATE → yellow: pair not both high "
                f"(cls={classify_conf or 'none'}, ver={verify_conf or 'none'}, arb={arbiter_conf or 'none'})]"
            )
            strict_gate_forced += 1
    if strict_gate_forced > 0:
        callback({"type": "log", "line": f"🟡 Strict green gate: {strict_gate_forced} VERIFIED → CONFLICT (pair not both high)"})

    # gate-fix log: count after Stage 2 so we don't include those that Stage 2 itself downgraded
    if not LOW_CONF_OVERRIDE_USES_ALL_MODELS and old_override_candidates:
        gate_fix_kept = sum(
            1 for i in old_override_candidates
            if all_verify[i].get("status") == "VERIFIED"
        )
        if gate_fix_kept > 0:
            callback({"type": "log", "line": f"[gate-fix] kept {gate_fix_kept} VERIFIED that old low-conf override would demote"})


    # ── Phase 1.5: Risk filter — downgrade suspicious VERIFIED to CONFLICT ──
    risk_downgrades = 0
    for i in range(total):
        if _apply_risk_filter(i, all_classify, all_verify):
            risk_downgrades += 1
    callback({"type": "log", "line": f"🟡 Risk filter: {risk_downgrades} VERIFIED → CONFLICT (suspicious markers)"})

    phase3_results = all_classify
    phase4_results = all_verify

    ok_count = sum(1 for r in phase3_results if r.get("status") != "api_error" and r.get("confidence") != "none")
    api_errors = sum(1 for r in phase3_results if r.get("status") == "api_error")
    callback({"type": "log", "line": ""})
    callback({"type": "log", "line": f"   Total classified: {ok_count}/{total}"})
    if api_errors > 0:
        callback({"type": "log", "line": f"   ⚠️ API errors: {api_errors} items need manual classification"})

    # --- Per-row result logging ---
    callback({"type": "log", "line": ""})
    callback({"type": "log", "line": "📊 Verification results:"})

    row_statuses = []
    stats = {"verified": 0, "flagged": 0}

    for i in range(total):
        p3 = phase3_results[i]
        new_code = p3.get("code") or ""
        new_code_str = str(new_code) if new_code else ""
        p4_status = phase4_results[i].get("status", "")
        p4_comment = phase4_results[i].get("comment", "")
        row_num = i + 1

        if p3.get("status") == "api_error":
            status = "flagged"
            comment = "API unavailable, manual classification required"
            callback({"type": "log", "line": f"🟡 Row {row_num}/{total}: API error — manual classification required"})
        elif p4_status == "CONFLICT":
            status = "flagged"
            comment = f"Needs review. {p4_comment}"
            callback({"type": "log", "line": f"🟡 Row {row_num}/{total}: Code {new_code_str} — needs review"})
        else:
            status = "verified"
            comment = f"Code {new_code_str} confirmed. {p4_comment}"
            callback({"type": "log", "line": f"🟢 Row {row_num}/{total}: Code {new_code_str} ✓"})

        stats[status] += 1
        row_statuses.append({
            "status": status,
            "new_code": new_code_str,
            "comment": comment,
        })

        callback({"type": "progress", "current": row_num, "total": total})

    # --- Phase 5: Assemble ---
    if cancel_check:
        cancel_check()
    callback({"type": "log", "line": ""})
    callback({"type": "log", "line": "📝 Phase 5: Assembling output file..."})
    sort_order = run_phase5(output_path, phase3_results, phase4_results, raw_rows, fmt, row_statuses)
    callback({"type": "log", "line": f"✅ Phase 5 complete — file saved: {total} rows, elapsed {round(time.time()-t0)}s"})

    # Save original output + read for DB (FULLY non-blocking — pipeline must not fail here)
    original_output_path = None
    output_rows_for_db = None
    output_headers_for_db = None
    try:
        import os as _os
        import shutil as _shutil
        import openpyxl as _opx

        # 1. Save original copy
        originals_dir = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "outputs", "originals")
        _os.makedirs(originals_dir, exist_ok=True)
        _orig_ts = int(time.time() * 1000)
        _original_filename = f"run_{_orig_ts}_original.xlsx"
        _candidate_path = _os.path.join(originals_dir, _original_filename)
        _shutil.copy2(output_path, _candidate_path)
        original_output_path = _candidate_path

        # 2. Read output for DB persistence
        _wb = _opx.load_workbook(output_path, data_only=True)
        _ws = _wb.worksheets[0]
        output_headers_for_db = [_ws.cell(1, c).value for c in range(1, _ws.max_column + 1)]
        output_rows_for_db = []
        for _r in range(2, _ws.max_row + 1):
            output_rows_for_db.append([_ws.cell(_r, _c).value for _c in range(1, _ws.max_column + 1)])
        _wb.close()
    except Exception as _audit_err:
        callback({"type": "log", "line": f"⚠️ Audit/DB-prep failed (non-blocking): {_audit_err}"})

    # --- DB persistence (non-blocking) ---
    run_id = None
    try:
        from db_writer import persist_run
        from prompt_version import get_prompt_version
        _pv = get_prompt_version(active_prompt_path)
        run_id = persist_run(
            input_path=input_path,
            items_count=total,
            prompt_version_str=_pv,
            code_base=code_base,
            raw_rows=raw_rows,
            fmt=fmt,
            row_dicts=row_dicts,
            site_data=site_data,
            phase3_results=phase3_results,
            phase4_results=phase4_results,
            arbiter_results=arbiter_results,
            row_statuses=row_statuses,
            output_rows=output_rows_for_db,
            output_headers=output_headers_for_db,
            original_output_path=original_output_path,
            sort_order=sort_order,
        )
        if run_id:
            callback({"type": "log", "line": f"💾 Run saved to DB (id={run_id}, prompt_v={_pv})"})
        else:
            callback({"type": "log", "line": "⚠️ DB save failed (see server logs) — pipeline continues"})
    except Exception as _db_err:
        callback({"type": "log", "line": f"⚠️ DB save failed (non-blocking): {_db_err}"})

    # --- ROI stats ---
    elapsed = time.time() - t0

    new_unique_codes = set()
    for i in range(total):
        nc = phase3_results[i].get("code") or ""
        nc_str = str(nc) if nc else ""
        if nc_str:
            new_unique_codes.add(nc_str)

    grouped_declarations = len(new_unique_codes)

    final_stats = {
        "mode": mode,
        "total_rows": total,
        "verified_count": stats["verified"],
        "flagged_count": stats["flagged"],
        "grouped_declarations": grouped_declarations,
        "original_declarations": grouped_declarations,
        "processing_time_seconds": round(elapsed, 1),
        "human_time_minutes": total * 3,
        "run_id": run_id,
    }

    callback({"type": "complete", "stats": final_stats})
    return final_stats
