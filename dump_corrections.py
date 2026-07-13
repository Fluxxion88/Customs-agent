"""Выгрузка правок Игоря с расхождением по главе (первые 2 цифры code)."""
import os
import csv
from sqlalchemy import create_engine, text

DATABASE_URL = os.environ["DATABASE_URL"]
engine = create_engine(DATABASE_URL)

sql = text("""
    SELECT
        id,
        corrected_at,
        item_name,
        item_url,
        code_agent,
        igor_code,
        cls_code,
        ver_code,
        dec_code,
        agent_color,
        run_id
    FROM corrections
    WHERE was_changed = true
      AND code_agent IS NOT NULL
      AND igor_code IS NOT NULL
      AND LENGTH(code_agent) >= 2
      AND LENGTH(igor_code) >= 2
      AND SUBSTRING(code_agent, 1, 2) != SUBSTRING(igor_code, 1, 2)
    ORDER BY corrected_at DESC
""")

with engine.connect() as conn:
    rows = conn.execute(sql).mappings().all()

print(f"Found {len(rows)} corrections with chapter mismatch")

if rows:
    with open('suspicious_corrections.csv', 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        for r in rows:
            writer.writerow(dict(r))
    print("Wrote suspicious_corrections.csv")
else:
    print("No rows — nothing to dump.")