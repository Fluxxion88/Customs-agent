#!/usr/bin/env python3
"""
check_demo_binding.py — РЕШАЮЩАЯ проверка: настоящий баг привязки или промах мышкой?

Логика:
  - Для каждой правки (correction) смотрим item, к которому она привязана.
  - Берём РЕАЛЬНЫЙ код в эталоне этого item — raw_data[код].
  - Сравниваем с correction.igor_code.

  Если raw_data == igor_code  -> правка и результат СОГЛАСОВАНЫ.
       (значит правка и в копилку, и в результат ушли на ОДИН item.
        Если это не тот товар, что хотели — это промах мышкой / клик по соседней
        строке, НЕ баг расхождения.)

  Если raw_data != igor_code  -> РАСХОЖДЕНИЕ. Копилка говорит одно, эталон другое.
       Это подпись НАСТОЯЩЕГО бага (как на проде): правка-запись и запись в
       результат ушли на РАЗНЫЕ товары. Промахом мышки это невозможно.

Только SELECT.

ЗАПУСК (demo!):
    DATABASE_URL="<DEMO_PUBLIC_DATABASE_URL>" python3 check_demo_binding.py
"""

import os
import math
from sqlalchemy import create_engine, text


def norm(x):
    if x is None:
        return ""
    if isinstance(x, float):
        if math.isnan(x):
            return ""
        return str(int(x))
    s = str(x).strip()
    return s[:-2] if s.endswith(".0") else s


def code_col_of(headers):
    if not headers:
        return None
    for i, h in enumerate(headers):
        if h and "код тн вэд" in str(h).lower().strip():
            return i
    return None


def main():
    db = os.environ.get("DATABASE_URL")
    if not db:
        raise SystemExit("Нужен env DATABASE_URL (demo!)")
    engine = create_engine(db)

    with engine.connect() as cx:
        rows = cx.execute(text("""
            SELECT c.id AS cid, c.item_id, c.run_id, c.igor_code,
                   i.product_name, i.raw_data, i.agent_code
            FROM corrections c
            LEFT JOIN items i ON i.id = c.item_id
            ORDER BY c.corrected_at, c.id
        """)).mappings().all()

        # headers по каждому прогону -> индекс колонки кода
        run_ids = sorted({r["run_id"] for r in rows if r["run_id"] is not None})
        code_cols = {}
        for rid in run_ids:
            hdr = cx.execute(text("SELECT headers FROM runs WHERE id=:r"), {"r": rid}).scalar()
            code_cols[rid] = code_col_of(hdr if isinstance(hdr, list) else [])

    print("=" * 78)
    print("ПРОВЕРКА ПРИВЯЗКИ (demo): копилка (correction) vs эталон (raw_data)")
    print("=" * 78)
    print(f"{'igor_code':12}{'raw_data':12}{'итог':10}товар (куда привязана правка)")
    print("-" * 78)

    diverge = 0
    consistent = 0
    for r in rows:
        ig = norm(r["igor_code"])
        cc = code_cols.get(r["run_id"])
        raw = r["raw_data"] if isinstance(r["raw_data"], list) else []
        rawcode = norm(raw[cc]) if (cc is not None and cc < len(raw)) else "?"
        if rawcode == "?":
            verdict = "нет raw"
        elif rawcode == ig:
            verdict = "согласов"
            consistent += 1
        else:
            verdict = "РАСХОЖД!"
            diverge += 1
        print(f"{ig:12}{rawcode:12}{verdict:10}{str(r['product_name'])[:40]}")

    print("-" * 78)
    print(f"Согласовано (raw == igor): {consistent}   |   РАСХОЖДЕНИЙ (raw != igor): {diverge}")
    print()
    if diverge > 0:
        print(">>> Есть РАСХОЖДЕНИЯ — воспроизведён НАСТОЯЩИЙ баг привязки (как на проде).")
        print(">>> Промахом мышки это невозможно. Копаем код пути сохранения.")
    else:
        print(">>> Расхождений НЕТ — копилка и эталон всегда согласованы.")
        print(">>> Значит 'сдвиги' в тесте = клики по соседним похожим строкам (промахи),")
        print(">>> а НЕ баг. Тогда настоящий баг на проде надо ловить иначе (см. чат).")
    print("=" * 78)


if __name__ == "__main__":
    main()
