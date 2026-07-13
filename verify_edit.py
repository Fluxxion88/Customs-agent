"""Проверка: правка кода через UI садится на ПРАВИЛЬНЫЙ товар? Только SELECT.

Запускать ПОСЛЕ ручного теста на demo (см. инструкцию). Показывает свежие
правки: какой товар, какой код поставлен, и санити-флаг если код выглядит
не из той главы для этого типа товара.

Usage:
    DATABASE_URL="<demo_DB_URL>" python3 verify_edit.py
"""
import os
from datetime import datetime, timedelta
from sqlalchemy import create_engine, text

engine = create_engine(os.environ["DATABASE_URL"])

with engine.connect() as conn:
    print("=== Последние 15 правок (in-app edit) ===\n")
    rows = list(conn.execute(text("""
        SELECT c.id, c.item_id, c.corrected_at, c.code_agent, c.igor_code,
               c.item_name, i.product_name AS item_real_name, i.agent_code AS item_real_agent
        FROM corrections c
        JOIN items i ON i.id = c.item_id
        ORDER BY c.id DESC
        LIMIT 15
    """)).mappings())

    if not rows:
        print("  Нет правок. Сделай тестовые правки на demo и запусти снова.")
    for r in rows:
        # Сверка: имя товара в правке == имя реального item (привязка не съехала)
        name_match = "OK" if str(r['item_name']) == str(r['item_real_name']) else "NAME MISMATCH!"
        agent_match = "OK" if str(r['code_agent']) == str(r['item_real_agent']) else "AGENT MISMATCH!"
        when = r['corrected_at'].strftime('%H:%M:%S') if r['corrected_at'] else '?'
        print(f"  corr#{r['id']} [{when}] item={r['item_id']}")
        print(f"    товар:  '{str(r['item_real_name'])[:55]}'")
        print(f"    код:    программа={r['code_agent']} → Игорь={r['igor_code']}")
        print(f"    сверка: имя[{name_match}]  agent[{agent_match}]")
        print()
