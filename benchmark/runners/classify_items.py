"""Reusable classification runner for benchmark and smoke tests.

Runs Phase 2 → Phase 3 → Phase 4 → Phase 4.5 → resolve_codes on synthetic items
(no website fetch, no xlsx output). Used by smoke_test and dataset_B runner.
"""

import sys
import os

# Make repo root importable
_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

import tnved_db
import pipeline_runner as _pipeline_runner_module
from config import CODES_DB_EU, CODES_DB_RU, PROMPT_EU, PROMPT_RU, BATCH_SIZE
from llm_client import LLMClient, XAIClient, AnthropicClient
from phase1_fetch import SiteData
from phase2_categorize import run_phase2
from phase3_classify import classify_batch, prepare_batches, prepare_items, set_prompt_path as set_phase3_prompt
from phase4_verify import verify_batch, set_prompt_path as set_phase4_prompt
from pipeline_runner import phase45_arbitrate, resolve_codes, normalize_code


def _make_synthetic_site_data(n: int) -> list:
    """Create N empty SiteData objects (simulates 'site unavailable' for all items)."""
    return [SiteData(url_status="ok", product_text=None, meta_description=None) for _ in range(n)]


def classify_items(
    row_dicts: list[dict],
    code_base: str = "eu",
    verbose: bool = False,
) -> list[dict]:
    """Run classification pipeline on a list of synthetic items (no website data).

    Args:
        row_dicts: list of dicts with keys: type, brand, name_ru, name_en, color_size.
        code_base: "eu" or "ru".
        verbose: print progress to stdout.

    Returns:
        list of result dicts, one per input row, with keys:
            idx, classifier_code, verifier_code, arbiter_code, final_code, status,
            classifier_reasoning, verifier_reasoning, arbiter_reasoning, top3_groups
    """
    n = len(row_dicts)
    if n == 0:
        return []

    # Configure code base and prompt
    if code_base == "eu":
        tnved_db.set_db_path(CODES_DB_EU)
        prompt_path = PROMPT_EU
    else:
        tnved_db.set_db_path(CODES_DB_RU)
        prompt_path = PROMPT_RU

    set_phase3_prompt(prompt_path)
    set_phase4_prompt(prompt_path)
    # phase45_arbitrate uses pipeline_runner._active_prompt_path
    _pipeline_runner_module._active_prompt_path = prompt_path

    # Synthetic site_data (no website info)
    site_data = _make_synthetic_site_data(n)

    # LLM clients
    gpt = LLMClient()
    grok = XAIClient()
    sonnet = AnthropicClient()

    # Phase 2: categorize
    if verbose:
        print(f"[smoke] Phase 2: categorizing {n} items...")
    categories = run_phase2(row_dicts, site_data, gpt)

    # Prepare items (attaches site_summary as "SITE: unavailable")
    items = prepare_items(row_dicts, categories, site_data)
    batches = prepare_batches(items)

    if verbose:
        print(f"[smoke] Phase 3+4: {len(batches)} batches of up to {BATCH_SIZE}...")

    # Phase 3 + Phase 4 (sequential for simplicity)
    all_classify = [None] * n
    all_grok = [None] * n
    for batch in batches:
        c = classify_batch(gpt, batch)
        for cr in c:
            all_classify[cr["idx"]] = cr
        v = verify_batch(grok, batch)
        for vr in v:
            all_grok[vr["idx"]] = vr

    # Backfill any missing results
    for i in range(n):
        if all_classify[i] is None:
            all_classify[i] = {"idx": i, "code": None, "confidence": "none", "reasoning": "", "status": "api_error"}
        if all_grok[i] is None:
            all_grok[i] = {"idx": i, "code": None, "confidence": "none", "reasoning": "", "status": "api_error"}

    # Build all_verify from comparison of Phase 3 vs Phase 4
    all_verify = [None] * n
    for i in range(n):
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

    # Phase 4.5: arbitrate conflicts
    conflict_indices = [i for i in range(n) if all_verify[i]["status"] == "CONFLICT"]
    arbiter_results = {}
    if conflict_indices:
        if verbose:
            print(f"[smoke] Phase 4.5: arbitrating {len(conflict_indices)} conflicts...")
        conflict_items = [items[i] for i in conflict_indices]
        arbiter_results = phase45_arbitrate(sonnet, conflict_items, items)

    # Resolve final codes (modifies all_classify[i]["code"] and all_verify[i] in-place)
    for i in range(n):
        if all_verify[i].get("status") in ("VERIFIED", "UNVERIFIED"):
            continue
        resolve_codes(i, all_classify, all_verify, arbiter_results)

    # Build results — final_code comes from all_classify[i]["code"] after resolve_codes
    results = []
    for i in range(n):
        arbiter = arbiter_results.get(i, {})
        results.append({
            "idx": i,
            "classifier_code": normalize_code(all_classify[i].get("code")),
            "verifier_code": normalize_code(all_grok[i].get("code")),
            "arbiter_code": normalize_code(arbiter.get("code")) if arbiter else "",
            "final_code": normalize_code(all_classify[i].get("code")),
            "status": all_verify[i].get("status", ""),
            "classifier_reasoning": all_classify[i].get("reasoning", "")[:300],
            "verifier_reasoning": all_grok[i].get("reasoning", "")[:300],
            "arbiter_reasoning": arbiter.get("reasoning", "")[:300] if arbiter else "",
            "top3_groups": items[i].get("categories", []),
        })

    return results
