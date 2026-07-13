"""Phase 4: Independent classification of TNVED codes using Grok 4.1 Fast (xAI).

Runs in PARALLEL with Phase 3 (GPT). Uses the SAME prompt (classify.txt).
Does NOT receive any data from Phase 3 — classifies independently.
"""

import json

import tnved_db
from config import BATCH_SIZE, CLASSIFICATION_EXAMPLES_PATH, CLASSIFY_PROMPT_PATH
from llm_client import XAIClient


MAX_PROMPT_CHARS = 120000
TRUNCATED_SITE_SUMMARY_LEN = 3000

# Instruction header for the independent verifier.
# Prepended BEFORE the rules body (classify.txt) so the verifier reasons
# in a different order compared to the classifier.
# To disable (A/B test without the header) — set VERIFIER_REASONING_HEADER = "".
VERIFIER_REASONING_HEADER = """\
[Independent reviewing classifier instruction]
You are an independent reviewer. Classify the product FROM SCRATCH. No previously proposed code exists — do not try to confirm one. Reason STRICTLY in this order (it intentionally differs from the usual one):
1) First determine the composition and the dominant fiber (>50%) from the item card and page data.
2) Then determine the product type.
3) Then determine the construction method (knit or woven).
4) Only after that output the code according to the rules below.
Apply the same classification rules given further below. Return a code and an honest confidence.

"""


def _load_prompt_template() -> str:
    with open(CLASSIFY_PROMPT_PATH, "r", encoding="utf-8") as f:
        return f.read()


def _load_examples() -> list[dict]:
    with open(CLASSIFICATION_EXAMPLES_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def _format_codes_list(codes: list[dict]) -> str:
    lines = []
    for c in codes:
        lines.append(f"{c['code']} — {c['desc']}")
    return "\n".join(lines)


def _format_examples(examples: list[dict]) -> str:
    lines = []
    for ex in examples:
        inp = ex["input"]
        out = ex["output"]
        lines.append(
            f"Input: type={inp['type']}, brand={inp['brand']}, name_ru={inp['name_ru']}, name_en={inp['name_en']}\n"
            f"Output: code={out['code']}, name_ru={out['name']}"
        )
    return "\n\n".join(lines)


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


def _format_items(items: list[dict], max_site_len: int = 0) -> str:
    """Format items for LLM prompt — same format as Phase 3 (independent classification)."""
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


def _collect_codes_for_batch(items: list[dict]) -> list[dict]:
    """Collect union of TNVED codes from all group candidates of all items in batch."""
    seen = set()
    all_codes = []
    for item in items:
        for group in item.get("categories", []):
            if group == "unknown":
                continue
            for code_entry in tnved_db.get_codes_for_group(group):
                if code_entry["code"] not in seen:
                    seen.add(code_entry["code"])
                    all_codes.append(code_entry)
    return all_codes


def _build_user_prompt(items: list[dict], system_prompt: str, rag_block: str = "") -> str:
    """Build user prompt, truncating site_summary if combined size > MAX_PROMPT_CHARS.

    Args:
        rag_block: optional RAG context block (B.3) — prepended to user_prompt.
    """
    user_prompt = _format_items(items)
    if rag_block:
        user_prompt = rag_block + "\n\n" + user_prompt
    if len(system_prompt) + len(user_prompt) > MAX_PROMPT_CHARS:
        print(f"  [prompt] {len(system_prompt) + len(user_prompt)} chars > {MAX_PROMPT_CHARS}, "
              f"truncating site_summary to {TRUNCATED_SITE_SUMMARY_LEN} chars")
        user_prompt = _format_items(items, max_site_len=TRUNCATED_SITE_SUMMARY_LEN)
        if rag_block:
            user_prompt = rag_block + "\n\n" + user_prompt
    return user_prompt


_prompt_template = None
_prompt_path_override = None
_examples = None


def set_prompt_path(path: str):
    """Override the classify prompt path. Resets the cached template."""
    global _prompt_path_override, _prompt_template
    _prompt_path_override = path
    _prompt_template = None


def _get_prompt_template():
    global _prompt_template
    if _prompt_template is None:
        if _prompt_path_override:
            with open(_prompt_path_override, "r", encoding="utf-8") as f:
                _prompt_template = f.read()
        else:
            _prompt_template = _load_prompt_template()
    return _prompt_template


def _get_examples():
    global _examples
    if _examples is None:
        _examples = _load_examples()
    return _examples


def verify_batch(client: XAIClient, batch: dict, cancel_check=None, rag_block=None) -> list[dict]:
    """Classify a batch of items independently using Grok (same prompt as Phase 3).

    Runs in PARALLEL with Phase 3 — does NOT depend on GPT results.

    Args:
        client: XAIClient instance
        batch: dict with 'items'
        cancel_check: optional callable that raises CancelledError if task was cancelled
        rag_block: pre-built RAG context string; if None, build it here (backward compat)

    Returns:
        list of result dicts with idx, code, confidence, reasoning, etc.
        On API failure, returns api_error results for all items.
    """
    if cancel_check:
        cancel_check()

    items = batch["items"]

    codes = _collect_codes_for_batch(items)
    codes_list_str = _format_codes_list(codes)
    examples_str = _format_examples(_get_examples())

    rules_body = _get_prompt_template().replace("{codes_list}", codes_list_str)
    rules_body = rules_body.replace("{examples}", examples_str)
    rules_body = rules_body.replace("{items}", "")
    system_prompt = VERIFIER_REASONING_HEADER + rules_body

    # RAG block: use the provided one (if passed), otherwise build it ourselves (backward compat)
    if rag_block is None:
        rag_block = ""
        try:
            from rag_embeddings import is_rag_enabled, build_rag_context_for_items
            if is_rag_enabled():
                rag_block = build_rag_context_for_items(items)
        except Exception as e:
            print(f"  [Phase 4 RAG] error building context, skipping: {e}")
            rag_block = ""

    user_prompt = _build_user_prompt(items, system_prompt, rag_block=rag_block)

    try:
        batch_results = client.call(user_prompt, system_prompt)
    except Exception as e:
        print(f"  ERROR classifying batch (Nebius verifier): {e}")
        return _api_error_results(items)

    results = []
    returned_indices = set()
    for res in batch_results:
        idx = res.get("idx")
        try:
            idx = int(idx) if idx is not None else None
        except (ValueError, TypeError):
            idx = None
        if idx is None:
            continue
        returned_indices.add(idx)
        code = str(res.get("code", "")) if res.get("code") is not None else ""

        # Validate code exists in DB (mirrors phase3_classify behavior)
        if not tnved_db.code_exists(code):
            print(f"  WARNING (Nebius verifier): Code {code} for item {idx} not in DB, retrying single...")
            item = next((it for it in items if it["idx"] == idx), None)
            if item:
                try:
                    single = client.call(_format_items([item]), system_prompt)
                    if single and tnved_db.code_exists(str(single[0].get("code", "") or "")):
                        res = single[0]
                        code = str(res.get("code", "")) if res.get("code") is not None else ""
                    else:
                        print(f"  WARNING (Nebius verifier): Retry also produced invalid code for item {idx}")
                except Exception:
                    results.append(_make_api_error(item))
                    continue

        results.append({
            "idx": idx,
            "code": code,
            "name_ru": res.get("name_ru", ""),
            "material": res.get("material", ""),
            "gender": res.get("gender", ""),
            "confidence": res.get("confidence", "low"),
            "reasoning": res.get("reasoning", ""),
        })

    for item in items:
        if item["idx"] not in returned_indices:
            results.append(_make_api_error(item))

    return results


def _api_error_results(items: list[dict]) -> list[dict]:
    return [_make_api_error(item) for item in items]


def _make_api_error(item: dict) -> dict:
    return {
        "idx": item["idx"],
        "code": None,
        "name_ru": item.get("name_ru", ""),
        "confidence": "none",
        "status": "api_error",
        "reasoning": "API unavailable (Nebius verifier), manual classification required",
    }
