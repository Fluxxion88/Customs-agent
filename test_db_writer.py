"""Sanity check db_writer без полного пайплайна — мокаем входы."""
import sys
sys.path.insert(0, ".")

from db_writer import persist_run

# Минимальный мок fmt — нужен только метод extract
class FakeFmt:
    def extract(self, row, field):
        return row[0] if row else None
    def has(self, field):
        return False

raw_rows = [["IM12345", "Nike Air"], ["IM67890", "Zara dress"]]
row_dicts = [
    {"type": "shoes", "brand": "Nike", "color_size": "white, 42", "name_ru": "Кроссовки", "name_en": "Sneakers"},
    {"type": "dress", "brand": "Zara", "color_size": "black, M", "name_ru": "Платье", "name_en": "Dress"},
]
phase3_results = [
    {"code": "6404199000", "confidence": "high", "reasoning": "Спортивная обувь"},
    {"code": "6204430000", "confidence": "medium", "reasoning": "Платье синтетика"},
]
phase4_results = [
    {"status": "VERIFIED", "comment": "ok"},
    {"status": "CONFLICT", "comment": "verifier disagrees"},
]
arbiter_results = {1: {"code": "6204499000", "confidence": "medium", "reasoning": "арбитр: прочие"}}
row_statuses = [
    {"status": "verified", "new_code": "6404199000", "comment": "ok"},
    {"status": "flagged", "new_code": "6204430000", "comment": "review"},
]

run_id = persist_run(
    input_path="test_fake.xlsx",
    items_count=2,
    prompt_version_str="testabc12345",
    code_base="ru",
    raw_rows=raw_rows,
    fmt=FakeFmt(),
    row_dicts=row_dicts,
    site_data=[None, None],
    phase3_results=phase3_results,
    phase4_results=phase4_results,
    arbiter_results=arbiter_results,
    row_statuses=row_statuses,
)
print(f"[test] persist_run returned run_id={run_id}")
assert run_id is not None, "Expected run_id, got None"

from database import SessionLocal
from models import Run, Item
with SessionLocal() as s:
    run = s.get(Run, run_id)
    items = s.query(Item).filter_by(run_id=run_id).all()
    print(f"[test] Run: id={run.id}, items_count={run.items_count}, prompt_version={run.prompt_version}")
    print(f"[test] Items: {len(items)}")
    for it in items:
        print(f"  - idx={it.item_idx}, shipment_id={it.shipment_id}, code={it.agent_code}, conf={it.agent_confidence}, color={it.agent_color}, ph45_used={it.phase45_used}")
    assert len(items) == 2
    assert items[1].phase45_used is True
    assert items[1].phase45_data is not None
print("[test] ✅ All assertions passed")
