"""Откуда взялись corrections: filename, примеры расхождений. Только SELECT."""
import os
from sqlalchemy import create_engine, text

engine = create_engine(os.environ["DATABASE_URL"])

with engine.connect() as conn:
    print("=== corrections по corrected_filename ===")
    for r in conn.execute(text("""
        SELECT corrected_filename, COUNT(*) AS n,
               SUM(CASE WHEN was_changed THEN 1 ELSE 0 END) AS changed
        FROM corrections
        GROUP BY corrected_filename ORDER BY n DESC
    """)).mappings():
        print(f"  {str(r['corrected_filename'])[:40]:40} | всего={r['n']:4} changed={r['changed']:4}")

    print("\n=== примеры chapter-mismatch (10 шт) ===")
    rows = list(conn.execute(text("""
        SELECT id, run_id, item_id, corrected_filename,
               code_agent, igor_code, cls_code, ver_code, dec_code, item_name
        FROM corrections
        WHERE was_changed = true
          AND code_agent IS NOT NULL AND igor_code IS NOT NULL
          AND LENGTH(code_agent) >= 2 AND LENGTH(igor_code) >= 2
          AND SUBSTRING(code_agent,1,2) != SUBSTRING(igor_code,1,2)
        ORDER BY id DESC LIMIT 10
    """)).mappings())
    for r in rows:
        print(f"\n  corr#{r['id']} run={r['run_id']} item={r['item_id']} src='{r['corrected_filename']}'")
        print(f"    {str(r['item_name'])[:55]}")
        print(f"    agent={r['code_agent']} → igor={r['igor_code']} | cls={r['cls_code']} ver={r['ver_code']} dec={r['dec_code']}")

    # Сверка: совпадает ли igor_code с item.agent_code/raw для ЭТОГО же item_id
    print("\n=== сверка: igor_code vs то что реально в item ===")
    rows2 = list(conn.execute(text("""
        SELECT c.id AS corr_id, c.item_id, c.code_agent AS corr_agent,
               c.igor_code, i.agent_code AS item_agent, i.product_name
        FROM corrections c
        JOIN items i ON i.id = c.item_id
        WHERE c.was_changed = true
          AND LENGTH(c.code_agent) >= 2 AND LENGTH(c.igor_code) >= 2
          AND SUBSTRING(c.code_agent,1,2) != SUBSTRING(c.igor_code,1,2)
        ORDER BY c.id DESC LIMIT 10
    """)).mappings())
    for r in rows2:
        match = "OK" if str(r['corr_agent']) == str(r['item_agent']) else "MISMATCH!"
        print(f"  corr#{r['corr_id']} item={r['item_id']}: corr.code_agent={r['corr_agent']} "
              f"vs item.agent_code={r['item_agent']} [{match}]  '{str(r['product_name'])[:35]}'")
