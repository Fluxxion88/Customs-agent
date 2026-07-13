"""Проверка гипотезы СДВИГА правок. Только SELECT.

Для каждой chapter-mismatch правки ищем: есть ли в том же run другой item,
чей agent_code == наш igor_code. Если да — смотрим разницу позиций (item_idx).
Систематический сдвиг на +1/-1 докажет рассинхрон строк в UI.
"""
import os
from collections import Counter
from sqlalchemy import create_engine, text

engine = create_engine(os.environ["DATABASE_URL"])

with engine.connect() as conn:
    # все chapter-mismatch правки с позицией их item
    corrs = list(conn.execute(text("""
        SELECT c.id, c.run_id, c.item_id, c.igor_code, c.code_agent,
               i.item_idx AS pos, i.product_name
        FROM corrections c
        JOIN items i ON i.id = c.item_id
        WHERE c.was_changed = true
          AND LENGTH(c.code_agent) >= 2 AND LENGTH(c.igor_code) >= 2
          AND SUBSTRING(c.code_agent,1,2) != SUBSTRING(c.igor_code,1,2)
        ORDER BY c.run_id, i.item_idx
    """)).mappings())

    print(f"Chapter-mismatch правок: {len(corrs)}\n")

    # индекс: (run_id, agent_code) -> list of item_idx (позиции где такой agent_code)
    run_ids = {c["run_id"] for c in corrs}
    idx_by_code = {}
    for rid in run_ids:
        items = conn.execute(text("""
            SELECT item_idx, agent_code FROM items WHERE run_id = :rid
        """), {"rid": rid}).mappings()
        d = {}
        for it in items:
            d.setdefault((rid, str(it["agent_code"])), []).append(it["item_idx"])
        idx_by_code.update(d)

    offsets = Counter()
    found = 0
    not_found = 0
    examples = []

    for c in corrs:
        key = (c["run_id"], str(c["igor_code"]))
        positions = idx_by_code.get(key, [])
        if positions:
            found += 1
            # ближайшая позиция к текущей
            nearest = min(positions, key=lambda p: abs(p - c["pos"]))
            off = nearest - c["pos"]
            offsets[off] += 1
            if len(examples) < 12:
                examples.append((c, nearest, off))
        else:
            not_found += 1

    print(f"igor_code НАЙДЕН как agent_code другого item в том же run: {found}/{len(corrs)}")
    print(f"НЕ найден (код ниоткуда):                                  {not_found}/{len(corrs)}\n")

    print("Распределение сдвигов (offset = позиция_источника - позиция_правки):")
    for off, n in sorted(offsets.items(), key=lambda x: -x[1]):
        bar = "█" * n
        print(f"  offset {off:+4}: {n:4}  {bar}")

    print("\nПримеры:")
    for c, nearest, off in examples:
        print(f"  run{c['run_id']} pos{c['pos']:3} '{str(c['product_name'])[:32]:32}' "
              f"agent={c['code_agent']} igor={c['igor_code']} | "
              f"источник кода на pos{nearest} (offset {off:+d})")
