"""Smoke test for corrections upload — requires existing run in DB."""
import sys
sys.path.insert(0, ".")

from database import SessionLocal
from models import Run, Item, Correction, CorrectionUpload
from db_writer import record_corrections_upload

with SessionLocal() as s:
    run = s.query(Run).order_by(Run.id.desc()).first()
    if not run:
        print("[test] ❌ No runs in DB — run a pipeline first")
        sys.exit(1)
    items = s.query(Item).filter_by(run_id=run.id).order_by(Item.item_idx).all()
    print(f"[test] Using run_id={run.id} with {len(items)} items")
    if not items:
        print("[test] ❌ No items in run")
        sys.exit(1)

    rows = []
    for it in items[:2]:
        rows.append({"shipment_id": it.shipment_id, "igor_code": "9999999999", "row_idx": it.item_idx})
    for it in items[2:]:
        rows.append({"shipment_id": it.shipment_id, "igor_code": it.agent_code, "row_idx": it.item_idx})
    rows.append({"shipment_id": "FAKE_NOT_EXISTS_123", "igor_code": "1234567890", "row_idx": 99})

result = record_corrections_upload(
    filename="test_corrections.xlsx",
    saved_path="/tmp/test_corrections.xlsx",
    rows=rows,
)
print(f"[test] Result: {result}")

assert result["rows_total"] == len(rows), f"rows_total mismatch: {result['rows_total']} != {len(rows)}"
assert result["matched"] == len(items), f"matched mismatch: {result['matched']} != {len(items)}"
assert result["changed"] == 2, f"changed mismatch: {result['changed']} != 2"
assert result["unmatched"] == 1, f"unmatched mismatch: {result['unmatched']} != 1"
print("[test] ✅ All assertions passed")

with SessionLocal() as s:
    upload = s.query(CorrectionUpload).filter_by(id=result["upload_id"]).first()
    if upload:
        s.query(Correction).filter_by(upload_id=upload.id).delete()
        s.delete(upload)
        s.commit()
        print("[test] ✅ Cleanup done")
