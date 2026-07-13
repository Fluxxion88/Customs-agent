"""Mini-test: re-classify 27-32 target rows through updated prompts (Phase 5 effect test).

Finds rows where our AI code != Igor's correction AND igor_code is in one of the 7
target clusters. Strips the old code, re-runs the full pipeline, then measures
how many cases the new prompts fixed.

Usage:
    /opt/homebrew/opt/python@3.11/bin/python3.11 mini_test_phase5.py
"""

import json
import math
import os
import sys
import tempfile
import time
from collections import defaultdict, Counter
from datetime import datetime

# ── Dependency bootstrap ──────────────────────────────────────────────
try:
    import dotenv
    dotenv.load_dotenv(".env")
except ImportError:
    pass

# ── API key health-check ──────────────────────────────────────────────
REQUIRED_KEYS = ["OPENAI_API_KEY", "XAI_API_KEY", "ANTHROPIC_API_KEY"]
missing = [k for k in REQUIRED_KEYS if not os.environ.get(k, "").strip()]
if missing:
    print(f"ERROR: Missing API keys: {', '.join(missing)}")
    print("Add them to .env and retry.")
    sys.exit(1)
print("✅ API keys: OPENAI ✓  XAI ✓  ANTHROPIC ✓")

try:
    import openpyxl
except ImportError:
    print("ERROR: pip install openpyxl")
    sys.exit(1)

# ── File paths ────────────────────────────────────────────────────────
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
OUR_FILE  = os.path.join(BASE_DIR, "outputs", "test",
    "run_1_3270965e__Реестр кодирован на проверку 30.04 (3).xlsx")
IGOR_FILE = os.path.join(BASE_DIR, "outputs", "test",
    "classified_3270965e_Реестр_кодирован_30_04_3.xlsx")

for p in (OUR_FILE, IGOR_FILE):
    if not os.path.exists(p):
        print(f"ERROR: File not found: {p}")
        sys.exit(1)

# ── Target clusters (by Igor's correction code) ───────────────────────
TARGET_IGOR_CODES = {
    "2106909803": "БАДы",
    "3303001000": "Парфюм-духи",
    "4202229000": "Сумки текстиль",
    "6112120000": "Спорткостюм хлопок",
    "6204130000": "Костюмы синтет жен",
    "3304300000": "Гели для ногтей",
    "6109100000": "Поло",
}

# ── Helpers ───────────────────────────────────────────────────────────

def _str(val) -> str:
    if val is None:
        return ""
    if isinstance(val, float) and math.isnan(val):
        return ""
    return str(val).strip()


def _norm_code(code) -> str:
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


def _extract_cs(name: str) -> str:
    if "," not in name:
        return name.lower().strip()
    parts = [p.strip().lower() for p in name.split(",")]
    return ",".join(parts[-2:]) if len(parts) >= 2 else parts[-1]


# ── Step 1: Load files and find target rows ───────────────────────────

print(f"\nLoading files...")
wb_igor = openpyxl.load_workbook(IGOR_FILE, data_only=True)
ws_igor = wb_igor.worksheets[0]
igor_rows = []
for r in range(2, ws_igor.max_row + 1):
    igor_rows.append({
        "ship": _str(ws_igor.cell(r, 1).value),
        "url":  _str(ws_igor.cell(r, 19).value),
        "name": _str(ws_igor.cell(r, 20).value),
        "code": _norm_code(ws_igor.cell(r, 21).value),
        "_used": False,
    })
wb_igor.close()

wb_our = openpyxl.load_workbook(OUR_FILE, data_only=True)
ws_our = wb_our.worksheets[0]
n_cols = ws_our.max_column
headers = [ws_our.cell(1, c).value for c in range(1, n_cols + 1)]
all_rows_data = []  # list of raw cell values (list of lists)
all_rows_meta = []  # parallel meta info
for i, r in enumerate(range(2, ws_our.max_row + 1)):
    vals = [ws_our.cell(r, c).value for c in range(1, n_cols + 1)]
    all_rows_meta.append({
        "row_excel": r,
        "row_idx":   i,
        "ship":      _str(ws_our.cell(r, 1).value),
        "url":       _str(ws_our.cell(r, 19).value),
        "name":      _str(ws_our.cell(r, 20).value),
        "old_ai_code": _norm_code(ws_our.cell(r, 21).value),
    })
    all_rows_data.append(vals)
wb_our.close()
print(f"  run_1: {len(all_rows_meta)} rows  |  Igor: {len(igor_rows)} rows")

# Match and find targets
igor_by_key = defaultdict(list)
for r in igor_rows:
    igor_by_key[(r["ship"], r["url"])].append(r)

target_rows = []  # list of {row_idx, old_ai_code, igor_code, cluster, name, url, ship}
for meta, vals in zip(all_rows_meta, all_rows_data):
    candidates = igor_by_key.get((meta["ship"], meta["url"]), [])
    our_cs = _extract_cs(meta["name"])
    match = None
    for c in candidates:
        if not c["_used"] and _extract_cs(c["name"]) == our_cs:
            match = c
            break
    if match is None:
        for c in candidates:
            if not c["_used"]:
                match = c
                break
    if match:
        match["_used"] = True
        igor_code = match["code"]
        cluster = TARGET_IGOR_CODES.get(igor_code)
        if cluster and meta["old_ai_code"] != igor_code:
            target_rows.append({
                "row_idx":     meta["row_idx"],
                "old_ai_code": meta["old_ai_code"],
                "igor_code":   igor_code,
                "cluster":     cluster,
                "name":        meta["name"],
                "url":         meta["url"],
                "ship":        meta["ship"],
            })

clust_counts = Counter(t["cluster"] for t in target_rows)
print(f"\n✅ Target rows found: {len(target_rows)}")
for k in sorted(clust_counts):
    print(f"  {k}: {clust_counts[k]}")

if not target_rows:
    print("ERROR: No target rows found — check file paths")
    sys.exit(1)

# ── Step 2: Build mini-input Excel ────────────────────────────────────

target_indices = {t["row_idx"] for t in target_rows}

print(f"\nBuilding mini-input Excel ({len(target_rows)} rows)...")
wb_mini = openpyxl.Workbook()
ws_mini = wb_mini.active
# Write headers (keep original headers, clear cols 39-42 which are AI output)
for c_i, h in enumerate(headers, 1):
    ws_mini.cell(1, c_i, h)

mini_row_map = []  # maps mini-row position (0-based) -> target_rows entry
mini_r = 2
for t in target_rows:
    src_vals = list(all_rows_data[t["row_idx"]])
    # Ensure enough columns
    while len(src_vals) < n_cols:
        src_vals.append(None)
    # Clear col 21 (Код ТН ВЭД) → mode="fill" will classify from scratch
    src_vals[20] = None  # 0-indexed: col 21 → index 20
    # Clear AI output columns (39-42) → pipeline writes fresh
    for ai_col in [38, 39, 40, 41]:  # 0-indexed: cols 39-42
        if ai_col < len(src_vals):
            src_vals[ai_col] = None
    for c_i, v in enumerate(src_vals, 1):
        ws_mini.cell(mini_r, c_i, v)
    mini_row_map.append(t)
    mini_r += 1

tmp_in = tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False, prefix="mini_input_")
tmp_in.close()
wb_mini.save(tmp_in.name)
print(f"  Saved mini-input: {tmp_in.name}")

tmp_out = tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False, prefix="mini_output_")
tmp_out.close()

# ── Step 3: Run pipeline ──────────────────────────────────────────────

print(f"\n{'='*60}")
print(f"🚀 Starting pipeline on {len(target_rows)} rows (mode=fill, code_base=eu)...")
print(f"{'='*60}\n")

import pipeline_runner

logs = []

def callback(event):
    if event.get("type") == "log":
        line = event["line"]
        logs.append(line)
        print(line)
    elif event.get("type") == "progress":
        pass  # skip progress ticks

t_start = time.time()
try:
    pipeline_runner.run_pipeline_with_callbacks(
        input_path=tmp_in.name,
        output_path=tmp_out.name,
        callback=callback,
        mode="fill",
        code_base="eu",
    )
except Exception as e:
    print(f"\n❌ Pipeline error: {e}")
    import traceback
    traceback.print_exc()
    sys.exit(1)

elapsed = time.time() - t_start
print(f"\n✅ Pipeline done in {elapsed/60:.1f}m")

# ── Step 4: Read output and compare ──────────────────────────────────

print(f"\nReading pipeline output...")
wb_out = openpyxl.load_workbook(tmp_out.name, data_only=True)
ws_out = wb_out.worksheets[0]
out_n_cols = ws_out.max_column

results_details = []
by_cluster: dict[str, dict] = {}

for mini_pos, target in enumerate(mini_row_map):
    out_r = mini_pos + 2  # row 1 = headers
    new_name_ru = _str(ws_out.cell(out_r, 20).value)
    new_code = _norm_code(ws_out.cell(out_r, 21).value)
    comment  = _str(ws_out.cell(out_r, 39).value) if out_n_cols >= 39 else ""
    cls_rsn  = _str(ws_out.cell(out_r, 40).value) if out_n_cols >= 40 else ""
    ver_rsn  = _str(ws_out.cell(out_r, 41).value) if out_n_cols >= 41 else ""
    dec_rsn  = _str(ws_out.cell(out_r, 42).value) if out_n_cols >= 42 else ""

    igor_code = target["igor_code"]
    cluster   = target["cluster"]

    if new_code == igor_code:
        status = "closed"
    elif new_code == target["old_ai_code"]:
        status = "unchanged"
    else:
        status = "wrong_diff"  # changed but still not igor

    detail = {
        "name":             target["name"],
        "new_name_ru":      new_name_ru,
        "url":              target["url"],
        "cluster":          cluster,
        "old_ai_code":      target["old_ai_code"],
        "new_ai_code":      new_code,
        "igor_code":        igor_code,
        "status":           status,
        "comment":          comment,
        "classifier_reasoning": cls_rsn,
        "verifier_reasoning":   ver_rsn,
        "decider_reasoning":    dec_rsn,
    }
    results_details.append(detail)

    if cluster not in by_cluster:
        by_cluster[cluster] = {"total": 0, "closed": 0, "remaining": []}
    by_cluster[cluster]["total"] += 1
    if status == "closed":
        by_cluster[cluster]["closed"] += 1
    else:
        by_cluster[cluster]["remaining"].append({
            "name": target["name"][:80],
            "old_ai_code": target["old_ai_code"],
            "new_ai_code": new_code,
            "igor_code": igor_code,
            "status": status,
            "classifier_reasoning": cls_rsn[:300] if cls_rsn else "",
            "verifier_reasoning":   ver_rsn[:300] if ver_rsn else "",
        })

wb_out.close()

total = len(results_details)
closed = sum(1 for d in results_details if d["status"] == "closed")

# ── Step 5: Save JSON ─────────────────────────────────────────────────

output_json = {
    "run_started":      datetime.utcnow().isoformat(),
    "elapsed_seconds":  round(elapsed),
    "total_target_rows": total,
    "closed":           closed,
    "pct_closed":       round(closed / total * 100, 1) if total else 0,
    "by_cluster":       by_cluster,
    "details":          results_details,
}

json_path = os.path.join(BASE_DIR, "mini_test_phase5_results.json")
with open(json_path, "w", encoding="utf-8") as f:
    json.dump(output_json, f, ensure_ascii=False, indent=2)
print(f"\n💾 Results saved: {json_path}")

# ── Step 6: Print report ──────────────────────────────────────────────

print(f"\n{'='*55}")
print(f"=== Phase 5 Mini-Test Results ===")
print(f"{'='*55}")
print(f"{'Cluster':<28} {'Closed / Total':<18} {'%'}")
print(f"{'-'*55}")

for cl in sorted(by_cluster):
    bc = by_cluster[cl]
    pct = bc["closed"] / bc["total"] * 100 if bc["total"] else 0
    print(f"{cl:<28} {bc['closed']}/{bc['total']:<16} {pct:.1f}%")

print(f"{'─'*55}")
pct_total = closed / total * 100 if total else 0
marker = "✅" if pct_total >= 75.0 else "❌"
print(f"{'ИТОГО':<28} {closed}/{total:<16} {pct_total:.1f}%  {marker}")
print(f"\nВремя прогона: {elapsed/60:.1f} мин")
print(f"{'='*55}")

# Print reasoning for remaining (unclosed) rows
remaining_all = [d for d in results_details if d["status"] != "closed"]
if remaining_all:
    print(f"\n{'='*55}")
    print(f"=== Незакрытые ({len(remaining_all)}) — reasoning ===")
    for d in remaining_all:
        print(f"\n[{d['cluster']}] {d['name'][:70]}")
        print(f"  old={d['old_ai_code']}  new={d['new_ai_code']}  igor={d['igor_code']}  status={d['status']}")
        if d["classifier_reasoning"]:
            print(f"  [Cls] {d['classifier_reasoning'][:300]}")
        if d["verifier_reasoning"]:
            print(f"  [Ver] {d['verifier_reasoning'][:300]}")
        if d["decider_reasoning"]:
            print(f"  [Dec] {d['decider_reasoning'][:200]}")

# ── Enrichment analysis ───────────────────────────────────────────────

CONCRETE_MARKERS = [
    "полиамид", "polyamide", "полиэстер", "polyester", "акрил", "acrylic",
    "нейлон", "nylon", "эластан", "elastane", "спандекс", "spandex",
    "модал", "modal", "лиоцелл", "lyocell", "tencel",
    "вискоза", "viscose", "rayon", "ацетат", "acetate",
    "кашемир", "cashmere", "мерино", "merino", "шёлк", "шелк", "silk",
    "лён", "лен", "linen", "конопля", "hemp", "ангора", "angora",
    "мохер", "mohair",
]
GENERAL_MARKERS = ["синтетика", "хлопок", "шерсть"]

concrete_examples = []
general_examples  = []
no_material       = []

for d in results_details:
    nr = d.get("new_name_ru", "").lower()
    cls = d.get("classifier_reasoning", "").lower()
    combined = nr + " " + cls[:200]

    has_concrete = any(m in combined for m in CONCRETE_MARKERS)
    has_general  = any(m in nr for m in GENERAL_MARKERS)

    if has_concrete:
        concrete_examples.append(d)
    elif has_general:
        general_examples.append(d)
    else:
        no_material.append(d)

print(f"\n{'='*55}")
print(f"=== Phase 3-prep enrichment results ===")
print(f"{'='*55}")
print(f"Всего товаров:                    {total}")
print(f"С конкретным материалом:          {len(concrete_examples)} / {total} = {len(concrete_examples)/total*100:.0f}%")
print(f"Только общим (синтетика/хлопок):  {len(general_examples)} / {total} = {len(general_examples)/total*100:.0f}%")
print(f"Без материала:                    {len(no_material)} / {total} = {len(no_material)/total*100:.0f}%")

print(f"\nПримеры конкретных (до 5):")
for d in concrete_examples[:5]:
    print(f"  ✓ {d['new_name_ru'][:80]}")

print(f"\nПримеры обобщённых (до 5):")
for d in general_examples[:5]:
    print(f"  ~ {d['new_name_ru'][:80]}")
    orig = d.get("name", "")[:60]
    if orig:
        print(f"    (orig: {orig})")

if no_material:
    print(f"\nБез материала (до 5):")
    for d in no_material[:5]:
        print(f"  - {d['new_name_ru'][:80]}")

print(f"{'='*55}")

# Cleanup temp files
try:
    os.unlink(tmp_in.name)
    os.unlink(tmp_out.name)
except Exception:
    pass
