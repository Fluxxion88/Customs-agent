#!/usr/bin/env python3
"""
wipe_prod_corrections.py — удаляет ТОЛЬКО RAG-копилку: corrections + correction_uploads.
НЕ трогает runs, items, эталоны. Требует ручного подтверждения YES.

ЗАПУСК:
    DATABASE_URL="<PROD_PUBLIC_URL>" python3 wipe_prod_corrections.py
"""
import os
from sqlalchemy import create_engine, text

db = os.environ.get("DATABASE_URL", "")
assert db, "Нужен DATABASE_URL (прод)"
eng = create_engine(db)

with eng.connect() as cx:
    n_corr = cx.execute(text("SELECT count(*) FROM corrections")).scalar()
    n_upl = cx.execute(text("SELECT count(*) FROM correction_uploads")).scalar()
    # контроль, что не заденем лишнего
    n_runs = cx.execute(text("SELECT count(*) FROM runs")).scalar()
    n_items = cx.execute(text("SELECT count(*) FROM items")).scalar()

print("=" * 60)
print("УДАЛЕНИЕ RAG-КОПИЛКИ (прод)")
print(f"  corrections:         {n_corr}  <- будет удалено")
print(f"  correction_uploads:  {n_upl}  <- будет удалено")
print(f"  runs:                {n_runs}  (НЕ трогаю)")
print(f"  items:               {n_items}  (НЕ трогаю)")
print("=" * 60)
print("Сделал бэкап (backup_corrections.py)? Это необратимо.")
ans = input('Впиши большими буквами YES для удаления: ').strip()

if ans != "YES":
    print("Отменено. Ничего не удалено.")
    raise SystemExit(0)

with eng.begin() as cx:
    cx.execute(text("TRUNCATE TABLE corrections, correction_uploads RESTART IDENTITY"))

print(f"✅ Удалено: corrections ({n_corr}) и correction_uploads ({n_upl}).")
print("   runs/items нетронуты. RAG-копилка пустая, готова копиться заново.")
