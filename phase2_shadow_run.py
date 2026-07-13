"""Shadow-run Sonnet on ALL VERIFIED rows to measure Phase 4.5 expansion potential.

Two data sources (automatically selected):
  --our-file PATH   Read VERIFIED rows from pipeline output Excel (cols 40/41 = reasoning)
  --run-id N        Read from DB (run must exist with items)

Usage examples:
  python3 phase2_shadow_run.py --our-file "outputs/test/run_1_....xlsx" --limit 20 --output shadow_test.json
  python3 phase2_shadow_run.py --run-id 8 --output shadow_results.json
  python3 phase2_shadow_run.py --our-file "..." --resume --output shadow_results.json
"""

import argparse
import json
import math
import os
import sys
import time
from datetime import datetime

# ── Dependency check ─────────────────────────────────────────────────
try:
    import anthropic as _anthropic_lib
except ImportError:
    print("ERROR: anthropic package not installed. Run: pip install anthropic")
    sys.exit(1)

try:
    import openpyxl
except ImportError:
    print("ERROR: openpyxl not installed. Run: pip install openpyxl")
    sys.exit(1)

# ── Excel column indices (1-indexed) ─────────────────────────────────
C_SHIP       = 1
C_URL        = 19
C_NAME       = 20
C_CODE       = 21
C_COMMENT    = 39
C_CLASSIFIER = 40
C_VERIFIER   = 41

# ── Sonnet pricing (as of 2026-05) ───────────────────────────────────
PRICE_INPUT_PER_MTOK  = 3.0   # $/million input tokens
PRICE_OUTPUT_PER_MTOK = 15.0  # $/million output tokens


def _load_env():
    """Load .env file if present."""
    try:
        import dotenv
        dotenv.load_dotenv(".env")
    except ImportError:
        pass


def _str(val) -> str:
    if val is None:
        return ""
    if isinstance(val, float) and math.isnan(val):
        return ""
    return str(val).strip()


def _normalize_code(code) -> str:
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


def _is_verified(comment: str) -> bool:
    return "confirmed" in comment.lower()


# ── Data loading ──────────────────────────────────────────────────────

def load_from_excel(path: str) -> tuple[list[dict], str]:
    """Load VERIFIED items from pipeline output Excel. Returns (items, code_base).

    Returns items as dicts with: idx, ship_id, url, product_name, ai_code,
    cls_reasoning, ver_reasoning.
    """
    wb = openpyxl.load_workbook(path, data_only=True)
    ws = wb.worksheets[0]

    items = []
    row_idx = 0
    for r in range(2, ws.max_row + 1):
        comment = _str(ws.cell(r, C_COMMENT).value)
        if not _is_verified(comment):
            row_idx += 1
            continue

        ship    = _str(ws.cell(r, C_SHIP).value)
        url     = _str(ws.cell(r, C_URL).value)
        name    = _str(ws.cell(r, C_NAME).value)
        code    = _normalize_code(ws.cell(r, C_CODE).value)
        cls_r   = _str(ws.cell(r, C_CLASSIFIER).value)
        ver_r   = _str(ws.cell(r, C_VERIFIER).value)

        items.append({
            "idx": row_idx,
            "ship_id": ship,
            "url": url,
            "product_name": name,
            "ai_code": code,
            "verifier_code": code,
            "cls_reasoning": cls_r,
            "ver_reasoning": ver_r,
            "site_summary": "",
        })
        row_idx += 1

    wb.close()
    # EU or RU? Guess from code length / comment content
    code_base = "eu"  # default; caller can override
    return items, code_base


def load_from_db(run_id: int) -> tuple[list[dict], str]:
    """Load VERIFIED items from DB for a given run_id."""
    try:
        from database import get_db
        from models import Item, Run
    except ImportError as e:
        print(f"ERROR: Cannot import DB modules: {e}")
        sys.exit(1)

    with get_db() as db:
        run = db.query(Run).filter(Run.id == run_id).first()
        if not run:
            print(f"ERROR: Run {run_id} not found in DB.")
            sys.exit(1)

        code_base = run.code_base or "ru"
        db_items = db.query(Item).filter(Item.run_id == run_id).all()

        if not db_items:
            print(f"ERROR: Run {run_id} has 0 items in DB.")
            sys.exit(1)

        items = []
        for it in db_items:
            p4 = it.phase4_data or {}
            comment = p4.get("comment", "")
            if not _is_verified(comment):
                continue

            p3 = it.phase3_data or {}
            ai_code = _normalize_code(p3.get("code") or it.agent_code)
            ver_code = _normalize_code(p4.get("verify_code") or ai_code)

            items.append({
                "idx": it.item_idx,
                "ship_id": it.shipment_id or "",
                "url": it.site_url or "",
                "product_name": it.product_name or "",
                "ai_code": ai_code,
                "verifier_code": ver_code,
                "cls_reasoning": p3.get("reasoning", ""),
                "ver_reasoning": p4.get("verify_reasoning", "") or p4.get("reasoning", ""),
                "site_summary": (it.site_summary or "")[:1000],
            })

    return items, code_base


# ── Prompt builder ────────────────────────────────────────────────────

def _build_system_prompt(code_base: str) -> str:
    cb = "ТН ВЭД ЕАЭС" if code_base == "ru" else "EU Combined Nomenclature (TARIC)"
    return (
        f"Ты — независимый арбитр в системе таможенной классификации {cb}. "
        "Тебе дают товар и решение двух моделей которые СОГЛАСИЛИСЬ на один код. "
        "Классифицируй товар НЕЗАВИСИМО и скажи: согласен ли ты с их кодом или предлагаешь другой.\n\n"
        "Верни JSON массив, одна запись на товар:\n"
        '[{"idx": N, "code": "10-digit-code", "agree": true/false, '
        '"confidence": "high|medium|low", "reasoning": "1-2 sentences"}]\n\n'
        "КРИТИЧНО: верни ТОЛЬКО JSON массив без markdown, без ```json, без пояснений."
    )


def _format_batch(batch: list[dict]) -> str:
    parts = []
    for item in batch:
        cls_short = item["cls_reasoning"][:300]
        ver_short = item["ver_reasoning"][:300]
        site_part = f"\nSite: {item['site_summary'][:500]}" if item["site_summary"] else ""
        parts.append(
            f"idx={item['idx']}\n"
            f"product_name: {item['product_name']}{site_part}\n"
            f"Classifier (GPT) said: {item['ai_code']} — {cls_short}\n"
            f"Verifier (Grok) said:  {item['verifier_code']} — {ver_short}"
        )
    return "\n\n---\n\n".join(parts)


# ── Sonnet call ───────────────────────────────────────────────────────

def _call_sonnet(client, system_prompt: str, user_prompt: str, model: str) -> tuple[list[dict], int, int]:
    """Call Sonnet and return (results_list, input_tokens, output_tokens)."""
    full_user = user_prompt + "\n\nКРИТИЧНО: верни ТОЛЬКО JSON массив. Без markdown, без ```json."

    for attempt in range(3):
        try:
            response = client.messages.create(
                model=model,
                max_tokens=4096,
                system=system_prompt,
                messages=[{"role": "user", "content": full_user}],
            )
            text = response.content[0].text.strip()
            in_tok  = response.usage.input_tokens
            out_tok = response.usage.output_tokens

            # Strip markdown fences if model added them anyway
            if text.startswith("```"):
                text = text.split("\n", 1)[1] if "\n" in text else text[3:]
                if text.endswith("```"):
                    text = text[:-3].strip()

            results = json.loads(text)
            if isinstance(results, dict):
                results = [results]
            return results, in_tok, out_tok

        except json.JSONDecodeError as e:
            print(f"    ⚠️  JSON parse error (attempt {attempt+1}/3): {e} — raw: {text[:200]!r}")
            if attempt < 2:
                time.sleep(5)
        except Exception as e:
            print(f"    ⚠️  Sonnet API error (attempt {attempt+1}/3): {e}")
            if attempt < 2:
                time.sleep(10 * (attempt + 1))

    return [], 0, 0


# ── Main ──────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Shadow-run Sonnet on VERIFIED rows")
    parser.add_argument("--run-id",     type=int,   default=None, help="DB run_id to load items from")
    parser.add_argument("--our-file",   type=str,   default=None, help="Path to pipeline output Excel (fallback if no DB run)")
    parser.add_argument("--limit",      type=int,   default=-1,   help="Max items to process (-1 = all)")
    parser.add_argument("--output",     type=str,   default="shadow_results.json")
    parser.add_argument("--resume",     action="store_true",       help="Resume from existing output file")
    parser.add_argument("--batch-size", type=int,   default=10)
    parser.add_argument("--code-base",  type=str,   default=None, help="Override code_base: 'ru' or 'eu'")
    args = parser.parse_args()

    _load_env()

    # ── Anthropic key ──
    api_key = os.environ.get("ANTHROPIC_API_KEY", "")
    if not api_key:
        print("ERROR: ANTHROPIC_API_KEY not set in environment or .env")
        sys.exit(1)

    # ── Pick model ──
    try:
        from config import ANTHROPIC_MODEL
        model = ANTHROPIC_MODEL
    except Exception:
        model = "claude-sonnet-4-6"
    print(f"Using model: {model}")

    # ── Load data ──
    if args.our_file:
        print(f"\nLoading VERIFIED items from Excel: {args.our_file}")
        items, code_base = load_from_excel(args.our_file)
        print(f"  Found {len(items)} VERIFIED rows")
    elif args.run_id is not None:
        print(f"\nLoading VERIFIED items from DB (run_id={args.run_id})")
        items, code_base = load_from_db(args.run_id)
        print(f"  Found {len(items)} VERIFIED rows")
    else:
        print("ERROR: provide either --our-file or --run-id")
        sys.exit(1)

    if args.code_base:
        code_base = args.code_base

    if not items:
        print("ERROR: 0 VERIFIED items found — nothing to process")
        sys.exit(1)

    # ── Apply limit ──
    if args.limit > 0:
        items = items[:args.limit]
        print(f"  Limiting to {len(items)} items (--limit {args.limit})")

    # ── Resume ──
    completed_idxs: set[int] = set()
    existing_results: list[dict] = []
    if args.resume and os.path.exists(args.output):
        with open(args.output, "r", encoding="utf-8") as f:
            old = json.load(f)
        existing_results = old.get("results", [])
        completed_idxs = {r["idx"] for r in existing_results}
        print(f"  Resuming: {len(completed_idxs)} already processed")

    items_to_run = [it for it in items if it["idx"] not in completed_idxs]
    print(f"  Items to process: {len(items_to_run)}")

    if not items_to_run:
        print("All items already processed. Done.")
        return

    # ── Init Anthropic client ──
    client = _anthropic_lib.Anthropic(api_key=api_key)
    system_prompt = _build_system_prompt(code_base)

    # ── Batch loop ──
    batch_size    = args.batch_size
    total_batches = math.ceil(len(items_to_run) / batch_size)
    all_results   = list(existing_results)
    total_in_tok  = 0
    total_out_tok = 0
    started_at    = datetime.utcnow().isoformat()

    print(f"\nStarting shadow run: {len(items_to_run)} items, {total_batches} batches of {batch_size}")
    print(f"Code base: {code_base} | Output: {args.output}\n")

    for batch_num in range(total_batches):
        b_start = batch_num * batch_size
        b_end   = min(b_start + batch_size, len(items_to_run))
        batch   = items_to_run[b_start:b_end]

        user_prompt   = _format_batch(batch)
        batch_results, in_tok, out_tok = _call_sonnet(client, system_prompt, user_prompt, model)
        total_in_tok  += in_tok
        total_out_tok += out_tok

        cost_so_far = (total_in_tok / 1_000_000 * PRICE_INPUT_PER_MTOK
                       + total_out_tok / 1_000_000 * PRICE_OUTPUT_PER_MTOK)

        # Map Sonnet results back to items
        results_by_idx = {r.get("idx"): r for r in batch_results if r.get("idx") is not None}

        for item in batch:
            s = results_by_idx.get(item["idx"], {})
            all_results.append({
                "idx":               item["idx"],
                "ship_id":           item["ship_id"],
                "product_name":      item["product_name"],
                "ai_code":           item["ai_code"],
                "verifier_code":     item["verifier_code"],
                "sonnet_code":       _normalize_code(s.get("code", "")),
                "sonnet_agree":      bool(s.get("agree", True)),
                "sonnet_confidence": s.get("confidence", "unknown"),
                "sonnet_reasoning":  s.get("reasoning", ""),
            })

        processed = b_end + len(completed_idxs)
        total_all  = len(items) + len(completed_idxs)
        print(f"[batch {batch_num+1}/{total_batches}] processed {processed}/{total_all} — "
              f"tokens: {in_tok}+{out_tok} — cost so far: ${cost_so_far:.3f}")

        # Checkpoint every 5 batches
        if (batch_num + 1) % 5 == 0 or batch_num == total_batches - 1:
            checkpoint = {
                "run_id":          args.run_id,
                "our_file":        args.our_file,
                "code_base":       code_base,
                "started_at":      started_at,
                "items_processed": len(all_results),
                "total_in_tokens": total_in_tok,
                "total_out_tokens": total_out_tok,
                "total_cost_usd":  round(cost_so_far, 4),
                "results":         all_results,
            }
            with open(args.output, "w", encoding="utf-8") as f:
                json.dump(checkpoint, f, ensure_ascii=False, indent=2)
            print(f"  💾 Checkpoint saved → {args.output}")

        if batch_num < total_batches - 1:
            time.sleep(1.5)

    total_cost = (total_in_tok / 1_000_000 * PRICE_INPUT_PER_MTOK
                  + total_out_tok / 1_000_000 * PRICE_OUTPUT_PER_MTOK)

    # Final save
    final = {
        "run_id":           args.run_id,
        "our_file":         args.our_file,
        "code_base":        code_base,
        "started_at":       started_at,
        "finished_at":      datetime.utcnow().isoformat(),
        "items_processed":  len(all_results),
        "total_in_tokens":  total_in_tok,
        "total_out_tokens": total_out_tok,
        "total_cost_usd":   round(total_cost, 4),
        "results":          all_results,
    }
    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(final, f, ensure_ascii=False, indent=2)

    print(f"\n✅ Done. {len(all_results)} items written to {args.output}")
    print(f"   Tokens: {total_in_tok:,} input + {total_out_tok:,} output")
    print(f"   Total cost: ${total_cost:.3f}")


if __name__ == "__main__":
    main()
