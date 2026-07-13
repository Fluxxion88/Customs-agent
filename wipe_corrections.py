"""Чистка таблицы corrections под ноль.

БЕЗОПАСНОСТЬ: по умолчанию DRY-RUN — только показывает что будет удалено.
Реальное удаление только если задана переменная CONFIRM=DELETE.

Dry-run:
    DATABASE_URL="..." python3 wipe_corrections.py

Реальное удаление:
    DATABASE_URL="..." CONFIRM=DELETE python3 wipe_corrections.py
"""
import os
from sqlalchemy import create_engine, text

engine = create_engine(os.environ["DATABASE_URL"])
confirm = os.environ.get("CONFIRM", "")

with engine.begin() as conn:
    total = conn.execute(text("SELECT COUNT(*) FROM corrections")).scalar()
    changed = conn.execute(text("SELECT COUNT(*) FROM corrections WHERE was_changed = true")).scalar()
    uploads = conn.execute(text("SELECT COUNT(*) FROM correction_uploads")).scalar()

    print(f"corrections: {total} строк ({changed} was_changed)")
    print(f"correction_uploads: {uploads} строк")
    print()

    if confirm != "DELETE":
        print("DRY-RUN — ничего не удалено.")
        print("Чтобы удалить ВСЕ corrections, запусти с CONFIRM=DELETE:")
        print('  DATABASE_URL="..." CONFIRM=DELETE python3 wipe_corrections.py')
    else:
        n_corr = conn.execute(text("DELETE FROM corrections")).rowcount
        # correction_uploads пустая, но на всякий случай чистим и её (для полного нуля)
        n_up = conn.execute(text("DELETE FROM correction_uploads")).rowcount
        print(f"УДАЛЕНО: corrections={n_corr}, correction_uploads={n_up}")
        # Проверка
        left = conn.execute(text("SELECT COUNT(*) FROM corrections")).scalar()
        print(f"Осталось corrections: {left}")
        print("\nГотово. RAG-эмбеддинги жили в colonке corrections.embedding —")
        print("удалены вместе со строками. База правок чиста.")
