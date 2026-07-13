#!/usr/bin/env python3
"""
wipe_demo.py — очистка ДАННЫХ demo2 (TRUNCATE). Схема и alembic_version остаются.

ЗАПУСК (demo2!):
    DATABASE_URL="postgresql://postgres:IuuTgLvgCeZOInRrQholHvWgkitSEDXB@switchback.proxy.rlwy.net:27683/railway" python3 wipe_demo.py
"""
import os
from sqlalchemy import create_engine, text

db = os.environ.get("DATABASE_URL", "")
# Защита от случайного сноса прода: разрешаем только demo2-хост.
assert "switchback.proxy.rlwy.net" in db, (
    "СТОП: DATABASE_URL не похож на demo2 (нет 'switchback.proxy.rlwy.net'). "
    "Очистка прервана, чтобы не задеть прод."
)

eng = create_engine(db)
with eng.begin() as cx:
    cx.execute(text("""
        TRUNCATE TABLE
            corrections, correction_uploads, items, analysis_reports,
            expert_feedback, expert_feedback_files, exa_cache, runs
        RESTART IDENTITY CASCADE
    """))

print("✅ demo очищен: все данные удалены, схема и alembic_version на месте.")
