"""Run Dataset A through the classification pipeline (Mode A1 — no website fetch).

Operator runs this in a separate terminal to watch live progress.
Saves intermediate results every batch — safe to interrupt.

Usage (in a separate terminal):
    python -m benchmark.runners.run_dataset_A
    python -m benchmark.runners.run_dataset_A --resume benchmark/runs/dataset_A_eu_<timestamp>.json

Output:
    benchmark/runs/dataset_A_eu_<timestamp>.json    (results)
    benchmark/runs/dataset_A_eu_<timestamp>.log     (full log)
"""

import argparse
import json
import math
import os
import sys
import time
import traceback
from datetime import datetime, timedelta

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


GT_PATH = os.path.join(_REPO_ROOT, "benchmark", "datasets", "dataset_A_real", "ground_truth.json")


class TeeLogger:
    """Print to stdout AND append to log file simultaneously."""
    def __init__(self, log_path: str):
        self.log_file = open(log_path, "a", encoding="utf-8", buffering=1)
        self.stdout = sys.stdout

    def write(self, msg):
        self.stdout.write(msg)
        self.stdout.flush()
        self.log_file.write(msg)
        self.log_file.flush()

    def flush(self):
        self.stdout.flush()
        self.log_file.flush()

    def close(self):
        self.log_file.close()


def fmt_duration(seconds: float) -> str:
    return str(timedelta(seconds=int(seconds)))


def save_results(out_path: str, run_metadata: dict, combined_results: list):
    """Save current results to disk (atomic via tmp + replace)."""
    tmp_path = out_path + ".tmp"
    payload = {"run_metadata": run_metadata, "results": combined_results}
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, out_path)


def load_partial_state(partial_path: str, items: list) -> tuple:
    """Load partial run JSON. Returns (combined_results, partial_metadata).

    Validates that the partial run matches our ground truth (same items_total, same IDs).
    """
    if not os.path.exists(partial_path):
        print(f"[runner] ERROR: partial file not found: {partial_path}")
        sys.exit(1)

    with open(partial_path, "r", encoding="utf-8") as f:
        partial = json.load(f)

    partial_meta = partial.get("run_metadata", {})
    partial_results = partial.get("results", [])

    if partial_meta.get("dataset") != "A":
        print(f"[runner] ERROR: partial file is not Dataset A (dataset={partial_meta.get('dataset')!r})")
        sys.exit(1)

    if len(partial_results) != len(items):
        print(f"[runner] ERROR: partial has {len(partial_results)} items but ground truth has {len(items)}")
        sys.exit(1)

    for i, (p, gt) in enumerate(zip(partial_results, items)):
        if p.get("id") != gt["id"]:
            print(f"[runner] ERROR: ID mismatch at index {i}: partial={p.get('id')}, gt={gt['id']}")
            sys.exit(1)

    pending_count = sum(1 for r in partial_results if r.get("status") == "pending")
    done_count = sum(1 for r in partial_results if r.get("status") == "phase34_done")
    print(f"[runner] Partial state loaded: {done_count} done, {pending_count} pending")

    return partial_results, partial_meta


def main():
    parser = argparse.ArgumentParser(description="Run Dataset A through classification pipeline (Mode A1)")
    parser.add_argument("--resume", type=str, default=None,
                        help="Path to partial JSON to resume from")
    parser.add_argument("--code-base", type=str, choices=["ru", "eu"], default="eu",
                        help="Code base: ru (ТН ВЭД ЕАЭС) or eu (EU CN). Default: eu.")
    parser.add_argument("--limit-chapters", type=str, default=None,
                        help="Comma-separated list of 2-digit chapters to process (e.g. '61,62'). Default: all.")
    args = parser.parse_args()
    print(f"[runner] Dataset A — Mode A1 (no website fetch)")
    print(f"[runner] Loading ground truth...")

    if not os.path.exists(GT_PATH):
        print(f"[runner] ERROR: ground_truth.json not found at {GT_PATH}")
        print(f"[runner] Run benchmark/datasets/dataset_A_real/build_from_corrected.py first.")
        sys.exit(1)

    with open(GT_PATH, "r", encoding="utf-8") as f:
        gt = json.load(f)
    items = gt["items"]
    n = len(items)
    print(f"[runner] {n} items loaded from {gt.get('source', '?')}")

    if args.limit_chapters:
        chapters = set(c.strip() for c in args.limit_chapters.split(","))
        original_count = len(items)
        items = [it for it in items if str(it.get("expected_code", ""))[:2] in chapters]
        n = len(items)
        print(f"[runner] Filtered to chapters {sorted(chapters)}: {n}/{original_count} items")

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    runs_dir = os.path.join(_REPO_ROOT, "benchmark", "runs")
    os.makedirs(runs_dir, exist_ok=True)
    out_path = os.path.join(runs_dir, f"dataset_A_{args.code_base}_{timestamp}.json")
    log_path = os.path.join(runs_dir, f"dataset_A_{args.code_base}_{timestamp}.log")

    print(f"[runner] Output: {out_path}")
    print(f"[runner] Log:    {log_path}")
    print()

    sys.stdout = TeeLogger(log_path)

    print(f"[runner] Starting at {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"[runner] Mode: A1 (no Phase 1 site fetch)")
    print(f"[runner] Code base: {args.code_base.upper()}")
    print()

    if args.code_base == "ru":
        db_path = CODES_DB_RU
        prompt_path = PROMPT_RU
    else:
        db_path = CODES_DB_EU
        prompt_path = PROMPT_EU
    tnved_db.set_db_path(db_path)
    set_phase3_prompt(prompt_path)
    set_phase4_prompt(prompt_path)
    _pipeline_runner_module._active_prompt_path = prompt_path

    row_dicts = [
        {
            "type": "",
            "brand": "",
            "name_ru": item["name_ru"],
            "name_en": "",
            "color_size": "",
        }
        for item in items
    ]

    site_data = [SiteData(url_status="ok", product_text=None, meta_description=None) for _ in range(n)]

    gpt = LLMClient()
    grok = XAIClient()
    sonnet = AnthropicClient()

    if args.resume:
        print(f"[runner] RESUME mode from: {args.resume}")
        combined_results, prev_meta = load_partial_state(args.resume, items)
        print(f"[runner] Previous run elapsed: {prev_meta.get('elapsed_seconds', 0):.0f}s")
    else:
        combined_results = [
            {
                "id": item["id"],
                "name_ru": item["name_ru"],
                "expected_code": item["expected_code"],
                "expected_chapter": item.get("expected_chapter", item["expected_code"][:2]),
                "expected_heading": item.get("expected_heading", item["expected_code"][:4]),
                "source_file": item.get("source_file", ""),
                "url": item.get("url", ""),
                "classifier_code": "",
                "verifier_code": "",
                "classifier_confidence": "",
                "verifier_confidence": "",
                "arbiter_code": "",
                "arbiter_confidence": "",
                "final_code": "",
                "status": "pending",
                "classifier_reasoning": "",
                "verifier_reasoning": "",
                "arbiter_reasoning": "",
                "top3_groups": [],
            }
            for item in items
        ]

    run_metadata = {
        "dataset": "A",
        "mode": "A1",
        "code_base": args.code_base,
        "timestamp": timestamp,
        "started_at": datetime.now().isoformat(),
        "items_total": n,
        "items_processed": 0,
        "elapsed_seconds": 0,
        "error": None,
        "resumed_from": args.resume if args.resume else None,
    }

    save_results(out_path, run_metadata, combined_results)

    t_start = time.time()

    try:
        print(f"[runner] Phase 2: categorizing {n} products...")
        t_p2 = time.time()
        categories = run_phase2(row_dicts, site_data, gpt)
        print(f"[runner] Phase 2 done in {time.time() - t_p2:.1f}s")
        print()

        items_for_classify = prepare_items(row_dicts, categories, site_data)
        batches = prepare_batches(items_for_classify)
        n_batches = len(batches)
        print(f"[runner] Prepared {n_batches} batches of up to {BATCH_SIZE}")
        print()

        print(f"[runner] Phase 3+4: classifying...")
        all_classify = [None] * n
        all_grok = [None] * n
        batch_times = []
        items_processed = 0

        for batch_idx, batch in enumerate(batches):
            batch_num = batch_idx + 1
            batch_size = len(batch["items"])

            # Resume mode: skip batches already completed, restore their state into all_classify/all_grok
            if args.resume:
                batch_items = batch["items"]
                all_done = all(combined_results[it["idx"]]["status"] == "phase34_done" for it in batch_items)
                if all_done:
                    print(f"[runner] Batch {batch_num}/{n_batches}: already done, skipping")
                    for it in batch_items:
                        idx = it["idx"]
                        cr = combined_results[idx]
                        all_classify[idx] = {
                            "idx": idx,
                            "code": cr.get("classifier_code") or None,
                            "confidence": cr.get("classifier_confidence") or "medium",
                            "reasoning": cr.get("classifier_reasoning", ""),
                            "status": "ok" if cr.get("classifier_code") else "api_error",
                        }
                        all_grok[idx] = {
                            "idx": idx,
                            "code": cr.get("verifier_code") or None,
                            "confidence": cr.get("verifier_confidence") or "medium",
                            "reasoning": cr.get("verifier_reasoning", ""),
                            "status": "ok" if cr.get("verifier_code") else "api_error",
                        }
                    items_processed += batch_size
                    continue

            print(f"[runner] Batch {batch_num}/{n_batches} ({batch_size} items)...")
            t_batch = time.time()

            try:
                c_results = classify_batch(gpt, batch)
                for cr in c_results:
                    all_classify[cr["idx"]] = cr
            except Exception as e:
                print(f"[runner]   GPT error in batch {batch_num}: {type(e).__name__}: {e}")
                for it in batch["items"]:
                    all_classify[it["idx"]] = {
                        "idx": it["idx"], "code": None, "confidence": "none",
                        "reasoning": f"batch error: {e}", "status": "api_error",
                    }

            try:
                v_results = verify_batch(grok, batch)
                for vr in v_results:
                    all_grok[vr["idx"]] = vr
            except Exception as e:
                print(f"[runner]   Grok error in batch {batch_num}: {type(e).__name__}: {e}")
                for it in batch["items"]:
                    all_grok[it["idx"]] = {
                        "idx": it["idx"], "code": None, "confidence": "none",
                        "reasoning": f"batch error: {e}", "status": "api_error",
                    }

            batch_elapsed = time.time() - t_batch
            batch_times.append(batch_elapsed)

            for it in batch["items"]:
                idx = it["idx"]
                cr = all_classify[idx] or {}
                gr = all_grok[idx] or {}
                combined_results[idx]["classifier_code"] = normalize_code(cr.get("code"))
                combined_results[idx]["verifier_code"] = normalize_code(gr.get("code"))
                combined_results[idx]["classifier_confidence"] = cr.get("confidence", "")
                combined_results[idx]["verifier_confidence"] = gr.get("confidence", "")
                combined_results[idx]["classifier_reasoning"] = (cr.get("reasoning") or "")[:300]
                combined_results[idx]["verifier_reasoning"] = (gr.get("reasoning") or "")[:300]
                combined_results[idx]["top3_groups"] = items_for_classify[idx].get("categories", [])
                combined_results[idx]["status"] = "phase34_done"

            items_processed += batch_size
            elapsed = time.time() - t_start
            avg_batch = sum(batch_times) / len(batch_times)
            remaining_batches = n_batches - batch_num
            eta_seconds = avg_batch * remaining_batches
            pct = 100.0 * items_processed / n
            print(f"[runner]   Batch {batch_num}/{n_batches} done in {batch_elapsed:.1f}s. "
                  f"Progress: {items_processed}/{n} ({pct:.1f}%) | "
                  f"elapsed {fmt_duration(elapsed)} | "
                  f"ETA Phase 3+4 ~{fmt_duration(eta_seconds)}")

            run_metadata["items_processed"] = items_processed
            run_metadata["elapsed_seconds"] = round(elapsed, 1)
            save_results(out_path, run_metadata, combined_results)

        print()
        print(f"[runner] Phase 3+4 complete in {fmt_duration(time.time() - t_start)}")

        for i in range(n):
            if all_classify[i] is None:
                all_classify[i] = {"idx": i, "code": None, "confidence": "none", "reasoning": "", "status": "api_error"}
            if all_grok[i] is None:
                all_grok[i] = {"idx": i, "code": None, "confidence": "none", "reasoning": "", "status": "api_error"}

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
                "idx": i, "verify_code": code_b, "classify_code": code_a,
                "status": status, "confidence": all_grok[i].get("confidence", "low"),
                "reasoning": all_grok[i].get("reasoning", ""),
                "verify_reasoning": all_grok[i].get("reasoning", ""),
            }

        conflict_indices = [i for i in range(n) if all_verify[i]["status"] == "CONFLICT"]
        n_conflicts = len(conflict_indices)
        print()
        print(f"[runner] Phase 4.5: {n_conflicts} conflicts to arbitrate")

        arbiter_results = {}
        if conflict_indices:
            conflict_items = [items_for_classify[i] for i in conflict_indices]
            n_arb_batches = math.ceil(len(conflict_items) / BATCH_SIZE)
            arb_times = []

            for arb_batch_idx in range(n_arb_batches):
                arb_batch_num = arb_batch_idx + 1
                start = arb_batch_idx * BATCH_SIZE
                end = min(start + BATCH_SIZE, len(conflict_items))
                arb_batch = conflict_items[start:end]
                print(f"[runner] Arbiter batch {arb_batch_num}/{n_arb_batches} ({len(arb_batch)} items)...")
                t_arb = time.time()
                try:
                    batch_arb = phase45_arbitrate(sonnet, arb_batch, items_for_classify)
                    arbiter_results.update(batch_arb)
                except Exception as e:
                    print(f"[runner]   Arbiter error: {type(e).__name__}: {e}")
                arb_elapsed = time.time() - t_arb
                arb_times.append(arb_elapsed)
                avg_arb = sum(arb_times) / len(arb_times)
                eta_arb = avg_arb * (n_arb_batches - arb_batch_num)
                print(f"[runner]   Arbiter batch {arb_batch_num}/{n_arb_batches} done in {arb_elapsed:.1f}s | "
                      f"ETA ~{fmt_duration(eta_arb)}")

                run_metadata["elapsed_seconds"] = round(time.time() - t_start, 1)
                save_results(out_path, run_metadata, combined_results)

        for i in range(n):
            if all_verify[i].get("status") != "VERIFIED":
                resolve_codes(i, all_classify, all_verify, arbiter_results)

        for i in range(n):
            arbiter = arbiter_results.get(i, {})
            combined_results[i]["arbiter_code"] = normalize_code(arbiter.get("code")) if arbiter else ""
            combined_results[i]["arbiter_confidence"] = arbiter.get("confidence", "") if arbiter else ""
            combined_results[i]["arbiter_reasoning"] = (arbiter.get("reasoning") or "")[:300] if arbiter else ""
            combined_results[i]["final_code"] = normalize_code(all_classify[i].get("code"))
            combined_results[i]["status"] = all_verify[i].get("status", "")

        run_metadata["items_processed"] = n
        run_metadata["elapsed_seconds"] = round(time.time() - t_start, 1)
        run_metadata["finished_at"] = datetime.now().isoformat()
        save_results(out_path, run_metadata, combined_results)

        print()
        print(f"[runner] DONE. Total elapsed: {fmt_duration(time.time() - t_start)}")
        print(f"[runner] Results: {out_path}")
        print(f"[runner] Run scoring: python -m benchmark.evaluators.score --run latest")

    except KeyboardInterrupt:
        print()
        print(f"[runner] INTERRUPTED by user. Partial results saved to {out_path}")
        run_metadata["error"] = "interrupted"
        save_results(out_path, run_metadata, combined_results)
        sys.exit(1)
    except Exception as e:
        print(f"[runner] FATAL: {type(e).__name__}: {e}")
        traceback.print_exc()
        run_metadata["error"] = f"{type(e).__name__}: {e}"
        save_results(out_path, run_metadata, combined_results)
        sys.exit(1)


if __name__ == "__main__":
    main()
