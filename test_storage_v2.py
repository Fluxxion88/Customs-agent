"""Test that raw_data and headers are persisted correctly."""
import sys
sys.path.insert(0, ".")

from db_writer import persist_run
from database import SessionLocal
from models import Run, Item


class FakeFmt:
    def extract(self, row, field): return row[0] if row else None
    def has(self, field): return False


fake_headers = [f"col_{i}" for i in range(38)]
fake_output_rows = [
    [f"v{i}_row0" for i in range(38)],
    [f"v{i}_row1" for i in range(38)],
]
raw_rows = [["IM001"], ["IM002"]]
row_dicts = [{"name_ru": "Тест", "brand": "Brand"}, {"name_ru": "Тест2", "brand": "Brand2"}]
phase3 = [
    {"code": "1234567890", "confidence": "high", "reasoning": "test"},
    {"code": "0987654321", "confidence": "medium", "reasoning": "test2"},
]
phase4 = [{"status": "VERIFIED"}, {"status": "VERIFIED"}]

run_id = persist_run(
    input_path="storage_test.xlsx",
    items_count=2,
    prompt_version_str="storagev2test",
    code_base="ru",
    raw_rows=raw_rows,
    fmt=FakeFmt(),
    row_dicts=row_dicts,
    site_data=[None, None],
    phase3_results=phase3,
    phase4_results=phase4,
    arbiter_results={},
    row_statuses=[{"status": "verified"}, {"status": "verified"}],
    output_rows=fake_output_rows,
    output_headers=fake_headers,
    original_output_path="/tmp/storage_test_original.xlsx",
)
print(f"[test] run_id={run_id}")
assert run_id is not None

with SessionLocal() as s:
    run = s.get(Run, run_id)
    items = s.query(Item).filter_by(run_id=run_id).order_by(Item.item_idx).all()
    print(f"[test] Run.headers length: {len(run.headers) if run.headers else None}")
    print(f"[test] Run.original_output_path: {run.original_output_path}")
    print(f"[test] Item[0].raw_data length: {len(items[0].raw_data) if items[0].raw_data else None}")
    print(f"[test] Item[0].raw_data[0]: {items[0].raw_data[0] if items[0].raw_data else None}")
    print(f"[test] Item[1].raw_data[0]: {items[1].raw_data[0] if items[1].raw_data else None}")
    print(f"[test] Item[0].last_edited_at: {items[0].last_edited_at}")

    assert run.headers is not None and len(run.headers) == 38
    assert run.original_output_path == "/tmp/storage_test_original.xlsx"
    assert items[0].raw_data is not None and len(items[0].raw_data) == 38
    assert items[0].raw_data[0] == "v0_row0"
    assert items[1].raw_data[0] == "v0_row1"
    assert items[0].last_edited_at is None

print("[test] ✅ All assertions passed")

with SessionLocal() as s:
    s.query(Item).filter_by(run_id=run_id).delete()
    s.query(Run).filter_by(id=run_id).delete()
    s.commit()
print("[test] ✅ Cleanup done")
