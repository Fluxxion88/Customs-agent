"""Dry-run диагностика матчинга правок Игоря на РЕАЛЬНЫХ загруженных файлах.

Берёт сохранённые xlsx из таблицы correction_uploads (блобы), прогоняет СТАРЫЙ
и НОВЫЙ матчинг вхолостую и показывает разницу. ТОЛЬКО ЧИТАЕТ из БД (SELECT),
ничего не пишет — безопасно запускать против prod.

Usage:
    DATABASE_URL="postgresql://..." python3 diagnose_matching.py
"""

import io
import os
from collections import defaultdict

import openpyxl
from sqlalchemy import create_engine, text

DATABASE_URL = os.environ["DATABASE_URL"]
engine = create_engine(DATABASE_URL)


# ── helpers (автономные, без импортов из проекта) ──────────────────────

def normalize_code(code) -> str:
    """Только цифры. '4202229000.0' -> '4202229000'."""
    if code is None:
        return ""
    s = str(code).strip()
    return "".join(c for c in s if c.isdigit())


def norm_name(s) -> str:
    return " ".join(str(s or "").lower().split())


def norm_url(s) -> str:
    return str(s or "").strip().rstrip("/").lower()


def find_col(headers, *substrings, exact=None):
    """Индекс колонки (0-based) по заголовку. exact — точное совпадение (lower)."""
    low = [str(h or "").lower().strip() for h in headers]
    if exact:
        for i, h in enumerate(low):
            if h == exact:
                return i
    for sub in substrings:
        for i, h in enumerate(low):
            if sub in h:
                return i
    return None


def parse_blob(xlsx_bytes):
    """Возвращает (rows, sheet_name) или (None, None) если лист не найден.
    rows = [{ship, code, url, name, row_idx}]"""
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes), data_only=True)
    for ws in wb.worksheets:
        headers = [ws.cell(1, c).value for c in range(1, ws.max_column + 1)]
        ci_ship = find_col(headers, "номер отправления", "номер им")
        ci_code = find_col(headers, "код тн вэд")
        if ci_ship is None or ci_code is None:
            continue
        ci_url = find_col(headers, "ссылка на товар", "ссылка")
        ci_name = find_col(headers, exact="наименование товара") or find_col(headers, "наименование товара", "наименование")

        rows = []
        for r in range(2, ws.max_row + 1):
            vals = [ws.cell(r, c).value for c in range(1, ws.max_column + 1)]
            if all(v is None or (isinstance(v, str) and not v.strip()) for v in vals):
                continue
            def cell(ci):
                return vals[ci] if (ci is not None and ci < len(vals)) else None
            ship = str(cell(ci_ship)).strip() if cell(ci_ship) is not None else None
            code = str(cell(ci_code)).strip() if cell(ci_code) is not None else None
            url = str(cell(ci_url)).strip() if cell(ci_url) is not None else None
            name = str(cell(ci_name)).strip() if cell(ci_name) is not None else None
            rows.append({"ship": ship or None, "code": code, "url": url, "name": name, "row_idx": r})
        wb.close()
        return rows, ws.title
    wb.close()
    return None, None


def load_items(conn, ship_ids):
    """Item-ы по shipment_id, отсортированы по id убыв (свежий прогон первым)."""
    if not ship_ids:
        return []
    q = text("""
        SELECT id, shipment_id, site_url, product_name, agent_code
        FROM items
        WHERE shipment_id = ANY(:ships)
        ORDER BY id DESC
    """)
    return list(conn.execute(q, {"ships": list(ship_ids)}).mappings())


# ── матчинг: старый и новый ────────────────────────────────────────────

def match_old(rows, items):
    """Старый способ: по shipment_id, .first() (последний по id)."""
    by_ship_first = {}
    for it in items:  # items уже DESC by id → первый встреченный = последний прогон
        by_ship_first.setdefault(it["shipment_id"], it)
    out = []
    for r in rows:
        if not r["ship"]:
            out.append((r, None)); continue
        out.append((r, by_ship_first.get(r["ship"])))
    return out


def match_new(rows, items):
    """Новый способ: ship+url, fallback ship, tie-break по name, used-set."""
    by_key = defaultdict(list)
    by_ship = defaultdict(list)
    for it in items:
        by_key[(it["shipment_id"], norm_url(it["site_url"]))].append(it)
        by_ship[it["shipment_id"]].append(it)

    used = set()
    out = []
    for r in rows:
        if not r["ship"]:
            out.append((r, None)); continue
        target = norm_name(r["name"])
        cand = [it for it in by_key.get((r["ship"], norm_url(r["url"])), []) if it["id"] not in used]
        if not cand:
            cand = [it for it in by_ship.get(r["ship"], []) if it["id"] not in used]
        chosen = None
        if cand:
            if target:
                for it in cand:
                    if norm_name(it["product_name"]) == target:
                        chosen = it; break
            if chosen is None:
                chosen = cand[0]
        if chosen:
            used.add(chosen["id"])
        out.append((r, chosen))
    return out


def stats(pairs):
    matched = changed = chapter = 0
    for r, it in pairs:
        if it is None:
            continue
        matched += 1
        a = normalize_code(it["agent_code"])
        i = normalize_code(r["code"])
        if i and a != i:
            changed += 1
            if len(a) >= 2 and len(i) >= 2 and a[:2] != i[:2]:
                chapter += 1
    return matched, changed, chapter


# ── main ───────────────────────────────────────────────────────────────

def main():
    with engine.connect() as conn:
        uploads = list(conn.execute(text("""
            SELECT id, filename, rows_total, xlsx_size
            FROM correction_uploads
            WHERE xlsx_data IS NOT NULL
            ORDER BY id
        """)).mappings())

        if not uploads:
            print("Нет загруженных файлов с блобами в correction_uploads.")
            return

        print(f"Найдено загрузок с блобами: {len(uploads)}\n")
        print(f"{'='*70}")

        tot_old_changed = tot_new_changed = 0
        tot_old_chapter = tot_new_chapter = 0

        for up in uploads:
            blob = conn.execute(
                text("SELECT xlsx_data FROM correction_uploads WHERE id = :id"),
                {"id": up["id"]},
            ).scalar()
            if blob is None:
                continue

            rows, sheet = parse_blob(bytes(blob))
            print(f"\nUpload #{up['id']}: {up['filename']}")
            if rows is None:
                print(f"  ⚠️ Не найден лист с колонками 'Номер отправления' + 'Код ТН ВЭД'")
                continue
            print(f"  Лист: '{sheet}', строк данных: {len(rows)}")

            ship_ids = {r["ship"] for r in rows if r["ship"]}
            items = load_items(conn, ship_ids)
            print(f"  Item в БД по этим посылкам: {len(items)}")

            om, oc, och = stats(match_old(rows, items))
            nm, nc, nch = stats(match_new(rows, items))

            print(f"  СТАРЫЙ матчинг:  matched={om:4}  was_changed={oc:4}  chapter_mismatch={och:4}")
            print(f"  НОВЫЙ  матчинг:  matched={nm:4}  was_changed={nc:4}  chapter_mismatch={nch:4}")

            tot_old_changed += oc; tot_new_changed += nc
            tot_old_chapter += och; tot_new_chapter += nch

        print(f"\n{'='*70}")
        print("ИТОГО по всем загрузкам:")
        print(f"  was_changed:       старый={tot_old_changed}  →  новый={tot_new_changed}")
        print(f"  chapter_mismatch:  старый={tot_old_chapter}  →  новый={tot_new_chapter}")
        print(f"{'='*70}")
        print("\n(скрипт ничего не записал в БД — только чтение)")


if __name__ == "__main__":
    main()
