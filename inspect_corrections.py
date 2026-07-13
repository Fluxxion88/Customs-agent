"""Состояние таблиц corrections / correction_uploads. Только SELECT.

Usage:
    DATABASE_URL="..." python3 inspect_corrections.py
"""
import os
from sqlalchemy import create_engine, text

engine = create_engine(os.environ["DATABASE_URL"])

with engine.connect() as conn:
    print("=== correction_uploads ===")
    rows = list(conn.execute(text("""
        SELECT id, filename, rows_total, rows_matched, rows_changed,
               (xlsx_data IS NOT NULL) AS has_blob, xlsx_size, uploaded_at
        FROM correction_uploads
        ORDER BY id
    """)).mappings())
    if not rows:
        print("  (пусто)")
    for r in rows:
        print(f"  #{r['id']} | {str(r['filename'])[:45]:45} | total={r['rows_total']} "
              f"matched={r['rows_matched']} changed={r['rows_changed']} "
              f"blob={'YES' if r['has_blob'] else 'no'} size={r['xlsx_size']} | {r['uploaded_at']}")

    print("\n=== corrections (totals) ===")
    total = conn.execute(text("SELECT COUNT(*) FROM corrections")).scalar()
    changed = conn.execute(text("SELECT COUNT(*) FROM corrections WHERE was_changed = true")).scalar()
    print(f"  всего: {total},  was_changed=true: {changed}")

    print("\n  по embedding_status:")
    for r in conn.execute(text("""
        SELECT embedding_status, COUNT(*) AS n
        FROM corrections GROUP BY embedding_status ORDER BY n DESC
    """)).mappings():
        print(f"    {r['embedding_status']}: {r['n']}")

    print("\n  по upload_id:")
    for r in conn.execute(text("""
        SELECT upload_id, COUNT(*) AS n,
               SUM(CASE WHEN was_changed THEN 1 ELSE 0 END) AS changed
        FROM corrections GROUP BY upload_id ORDER BY upload_id
    """)).mappings():
        print(f"    upload {r['upload_id']}: {r['n']} строк, {r['changed']} changed")

    print("\n=== items (totals) ===")
    n_items = conn.execute(text("SELECT COUNT(*) FROM items")).scalar()
    n_runs = conn.execute(text("SELECT COUNT(DISTINCT run_id) FROM items")).scalar()
    print(f"  items: {n_items},  runs: {n_runs}")
