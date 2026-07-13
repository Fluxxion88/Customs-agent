"""Smoke test for analytics endpoints (skips actual OpenAI call)."""
import sys, base64
sys.path.insert(0, ".")

from fastapi.testclient import TestClient
from app import app

client = TestClient(app)
auth = {"Authorization": "Basic " + base64.b64encode(b"any:kololok10").decode()}
bad_auth = {"Authorization": "Basic " + base64.b64encode(b"any:wrong").decode()}

# 1. Page без auth → 401
r = client.get("/analyze-of-documents")
print(f"[test] Page no-auth: {r.status_code}")
assert r.status_code == 401, r.text

# 2. Page с неверным паролем → 401
r = client.get("/analyze-of-documents", headers=bad_auth)
print(f"[test] Page bad-auth: {r.status_code}")
assert r.status_code == 401, r.text

# 3. Page с правильным auth → 200
r = client.get("/analyze-of-documents", headers=auth)
print(f"[test] Page good-auth: {r.status_code}")
assert r.status_code == 200, r.text
assert "TNVED Analytics" in r.text

# 4. Overview
r = client.get("/api/analytics/overview", headers=auth)
print(f"[test] Overview: {r.status_code}")
assert r.status_code == 200, r.text
data = r.json()
print(f"[test]   total_runs={data['total_runs']} corrections={data['total_corrections']} openai_available={data['openai_available']}")
assert "openai_available" in data

# 5. Runs
r = client.get("/api/analytics/runs", headers=auth)
print(f"[test] Runs: {r.status_code}, count={len(r.json()['runs'])}")
assert r.status_code == 200, r.text

# 6. Patterns
r = client.get("/api/analytics/patterns", headers=auth)
print(f"[test] Patterns: {r.status_code}, count={len(r.json()['patterns'])}")
assert r.status_code == 200, r.text

# 7. Reports list
r = client.get("/api/analytics/reports", headers=auth)
print(f"[test] Reports list: {r.status_code}")
assert r.status_code == 200, r.text

# 8. Download ZIP
r = client.get("/api/analytics/download-all", headers=auth)
print(f"[test] Download ZIP: {r.status_code}, size={len(r.content)} bytes")
assert r.status_code == 200, r.text
assert r.content[:2] == b"PK", "Not a ZIP file"

print("[test] ✅ All assertions passed")
