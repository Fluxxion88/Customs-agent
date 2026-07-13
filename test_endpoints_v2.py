"""Smoke test for new editable endpoints."""
import sys
sys.path.insert(0, ".")

from fastapi.testclient import TestClient
from app import app
from database import SessionLocal
from models import Run, Item, Correction

client = TestClient(app)

# Use latest existing run from DB (must have one from real pipeline run)
with SessionLocal() as s:
    run = s.query(Run).order_by(Run.id.desc()).first()
    if not run:
        print("[test] ❌ No runs in DB — run a real pipeline first!")
        sys.exit(1)
    if not run.headers:
        print(f"[test] ⚠️ Run {run.id} has no headers (old run before storage v2). Re-run pipeline.")
        sys.exit(1)
    item = s.query(Item).filter_by(run_id=run.id).order_by(Item.item_idx).first()
    if not item:
        print("[test] ❌ Run has no items")
        sys.exit(1)

    run_id = run.id
    item_id = item.id
    headers_count = len(run.headers)
    print(f"[test] Using run_id={run_id} item_id={item_id} headers={headers_count}")

# Test 1: GET /api/runs/{id}
r = client.get(f"/api/runs/{run_id}")
print(f"[test] GET /api/runs/{run_id}: {r.status_code}")
assert r.status_code == 200, r.text
data = r.json()
assert data["id"] == run_id
assert "code_column_index" in data
print(f"[test]   code_column_index={data['code_column_index']}")
code_col = data["code_column_index"]

# Test 2: GET /api/runs/{id}/items
r = client.get(f"/api/runs/{run_id}/items")
print(f"[test] GET items: {r.status_code}")
assert r.status_code == 200, r.text
items = r.json()["items"]
print(f"[test]   {len(items)} items")
assert len(items) > 0

# Test 3: PATCH cell — non-code column
non_code_col = 0 if code_col != 0 else 1
r = client.patch(f"/api/items/{item_id}/cell", json={"column_index": non_code_col, "value": "TEST_EDIT_123"})
print(f"[test] PATCH non-code cell: {r.status_code}")
assert r.status_code == 200, r.text
assert r.json()["is_code_column"] is False

# Test 4: PATCH cell — code column with VALID code
if code_col is not None:
    r = client.patch(f"/api/items/{item_id}/cell", json={"column_index": code_col, "value": "9999999999"})
    print(f"[test] PATCH code cell (valid): {r.status_code}")
    assert r.status_code == 200, r.text
    assert r.json()["is_code_column"] is True
    print(f"[test]   was_changed={r.json()['was_changed']}")

    # Test 5: PATCH cell — code column with INVALID code
    r = client.patch(f"/api/items/{item_id}/cell", json={"column_index": code_col, "value": "abc123"})
    print(f"[test] PATCH code cell (invalid): {r.status_code}")
    assert r.status_code == 400, r.text

    # Test 6: Reset code
    r = client.post(f"/api/items/{item_id}/reset-code")
    print(f"[test] POST reset-code: {r.status_code}")
    assert r.status_code == 200, r.text

# Test 7: Download edited
r = client.get(f"/api/runs/{run_id}/download/edited")
print(f"[test] GET download/edited: {r.status_code}, size={len(r.content)} bytes")
assert r.status_code == 200, r.text
assert len(r.content) > 1000
assert r.headers["content-type"].startswith("application/vnd")

# Test 8: Download original
r = client.get(f"/api/runs/{run_id}/download/original")
print(f"[test] GET download/original: {r.status_code}")
assert r.status_code in (200, 404)

# Test 9: Latest run
r = client.get("/api/runs/latest")
print(f"[test] GET latest: {r.status_code}, body={r.json()}")
assert r.status_code == 200, r.text
assert r.json()["run_id"] == run_id

print("[test] ✅ All assertions passed")

# Cleanup
with SessionLocal() as s:
    deleted = s.query(Correction).filter(
        Correction.corrected_filename.in_(["in-app edit", "in-app reset"])
    ).delete(synchronize_session=False)
    s.commit()
    print(f"[test] ✅ Cleanup: deleted {deleted} test corrections")
