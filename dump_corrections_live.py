#!/usr/bin/env python3
"""
dump_corrections_live.py — честный дамп правок из ЖИВОЙ БД для оценки RAG.

ЗАЧЕМ: CSV-экспорт "скачать все данные" оказался недостоверным (igor_code в
corrections.csv перемешан относительно item_id + выкинуты денорм-поля). Этот
скрипт читает corrections напрямую из БД с FK-джойном по item_id — ничего не
перемешивается — и тянет реальные коды агентов (cls/ver/dec), код Игоря,
embedding_status и признаки товара (состав/тип/knit/пол).

Только SELECT. В БД ничего не пишет.

ЗАПУСК:
    DATABASE_URL="postgresql://postgres:...@tramway.proxy.rlwy.net:19212/railway" \
    python3 dump_corrections_live.py

ОПЦИИ (env):
    OUT=path.xlsx   — куда писать (по умолчанию corrections_live.xlsx)
    ONLY_CHANGED=1  — только was_changed=true (как фильтр в UI)

Зависимости: sqlalchemy, psycopg2-binary, openpyxl.
"""

import os
import re
import json
import math
from collections import Counter, defaultdict

from sqlalchemy import create_engine, text
from openpyxl import Workbook


def norm(x):
    if x is None:
        return ""
    if isinstance(x, float):
        if math.isnan(x):
            return ""
        return str(int(x))
    s = str(x).strip()
    return s[:-2] if s.endswith(".0") else s


def as_dict(v):
    if isinstance(v, dict):
        return v
    if isinstance(v, str) and v.strip():
        try:
            d = json.loads(v)
            return d if isinstance(d, dict) else {}
        except Exception:
            return {}
    return {}


# Категории товара по ключевым словам названия -> ожидаемые главы кода.
# Нужно ТОЛЬКО для пометки «правдоподобно ли» (не меняет данные).
CATS = [
    ("одежда", r"футбол|блуз|рубаш|сорочк|шорт|брюк|штан|плать|юбк|костюм|пижам|свитер|джемпер|кофт|худи|толстов|джинс|лонгслив|поло|боди|комбинез|майк|\bтоп\b|кардиган|жилет|свитш|лосины|леггинс|носк|колгот|бель[её]|трус|бюстгальтер|халат|шарф|перчатк|комплект.*одежд|набор.*пижам|набор.*футбол", {"61", "62", "63", "65"}),
    ("космет/масло/парфюм", r"масл|духи|парфюм|\bкрем|мазь|бальзам|сыворотк|шампун|\bгель|лосьон|дезинфек|космет|туалетная вода|одеколон|спрей|скраб|дезодор|помад|молочко для тела", {"33", "34", "30", "38"}),
    ("бад/витамины", r"\bбад\b|добавк|капсул|витамин|таблетк|пищев", {"21", "30", "29", "22"}),
    ("обувь", r"обувь|ботин|кроссов|туфл|сандал|\bкед|сапог|босонож|шл[её]п|тапоч|\bугг", {"64"}),
    ("сумки/кожгал", r"сумк|рюкзак|кошел|клатч|портмоне|\bремень|\bпояс\b|чемодан", {"42"}),
    ("бижутерия/ювелир", r"бижутер|серьг|кольц|цепочк|браслет|кулон|подвеск|колье|брош|ювелир", {"71"}),
    ("игрушки", r"игрушк|кукл|конструктор|пазл|плюшев", {"95"}),
    ("часы", r"\bчасы\b", {"91"}),
]


def cat_of(name):
    n = str(name or "")
    for cname, rx, ok in CATS:
        if re.search(rx, n, re.I):
            return cname, ok
    return "", None


COLS = [
    "correction_id", "item_id", "run_id", "shipment_id", "product_name", "brand",
    "category", "igor_code", "agent_best", "cls_code", "ver_code", "dec_code",
    "code_agent", "was_changed", "chapter_change", "agent_chap", "igor_chap",
    "implausible", "agent_color", "agent_confidence", "embedding_status",
    "corrected_filename", "corrected_at",
    "composition", "product_type", "knit_or_woven", "gender", "has_site_text",
    "is_latest_for_item",
]


def main():
    db = os.environ.get("DATABASE_URL")
    if not db:
        raise SystemExit("Нужен env DATABASE_URL")
    out = os.environ.get("OUT", "corrections_live.xlsx")
    only_changed = os.environ.get("ONLY_CHANGED", "0") in ("1", "true", "yes")

    engine = create_engine(db)
    where = "WHERE c.was_changed = true" if only_changed else ""
    sql = text(f"""
        SELECT c.id AS correction_id, c.item_id, c.run_id, c.igor_code, c.was_changed,
               c.corrected_filename, c.corrected_at, c.code_agent, c.cls_code,
               c.ver_code, c.dec_code, c.embedding_status,
               i.shipment_id, i.product_name, i.product_brand, i.agent_code,
               i.agent_color, i.agent_confidence, i.product_attrs, i.site_summary,
               i.phase3_data, i.phase4_data, i.phase45_used, i.phase45_data
        FROM corrections c
        LEFT JOIN items i ON i.id = c.item_id
        {where}
        ORDER BY c.item_id, c.corrected_at, c.id
    """)
    with engine.connect() as cx:
        rows = [dict(r) for r in cx.execute(sql).mappings().all()]

    # отметить последнюю правку на товар
    last_id_for_item = {}
    for r in rows:
        last_id_for_item[r["item_id"]] = r["correction_id"]

    out_rows = []
    for r in rows:
        p3 = as_dict(r["phase3_data"]); p4 = as_dict(r["phase4_data"]); p45 = as_dict(r["phase45_data"])
        attrs = as_dict(r["product_attrs"])
        cls = norm(p3.get("code") or r["cls_code"])
        ver = norm(p4.get("verify_code") or p4.get("code") or r["ver_code"])
        dec = norm(p45.get("code") or r["dec_code"]) if r["phase45_used"] else norm(r["dec_code"])
        agent_best = dec or ver or cls or norm(r["code_agent"]) or norm(r["agent_code"])
        ig = norm(r["igor_code"])
        cat, ok = cat_of(r["product_name"])
        implausible = bool(ig) and ok is not None and ig[:2] not in ok
        site = r["site_summary"] or ""
        out_rows.append({
            "correction_id": r["correction_id"], "item_id": r["item_id"], "run_id": r["run_id"],
            "shipment_id": r["shipment_id"], "product_name": r["product_name"],
            "brand": r["product_brand"], "category": cat,
            "igor_code": ig, "agent_best": agent_best, "cls_code": cls, "ver_code": ver,
            "dec_code": dec, "code_agent": norm(r["code_agent"]),
            "was_changed": r["was_changed"],
            "chapter_change": bool(ig) and bool(agent_best) and ig[:2] != agent_best[:2],
            "agent_chap": agent_best[:2], "igor_chap": ig[:2],
            "implausible": implausible,
            "agent_color": r["agent_color"], "agent_confidence": r["agent_confidence"],
            "embedding_status": r["embedding_status"],
            "corrected_filename": r["corrected_filename"], "corrected_at": r["corrected_at"],
            "composition": attrs.get("composition", ""),
            "product_type": attrs.get("product_type_extracted", ""),
            "knit_or_woven": attrs.get("knit_or_woven", ""),
            "gender": attrs.get("gender_extracted", ""),
            "has_site_text": bool(str(site).strip()),
            "is_latest_for_item": last_id_for_item.get(r["item_id"]) == r["correction_id"],
        })

    # сводка
    latest = [r for r in out_rows if r["is_latest_for_item"]]
    changed = [r for r in latest if r["was_changed"]]
    print("=" * 56)
    print("CORRECTIONS (живая БД, FK-джойн — достоверно)")
    print("=" * 56)
    print(f"всего записей правок:        {len(out_rows)}")
    print(f"уникальных товаров:          {len(latest)}")
    print(f"  из них was_changed:        {len(changed)}")
    print(f"  смена главы:               {sum(1 for r in changed if r['chapter_change'])}")
    print(f"  НЕПРАВДОПОДОБНЫХ (флаг):    {sum(1 for r in latest if r['implausible'])}")
    print("-" * 56)
    print("embedding_status (последние на товар):")
    for k, v in Counter(r["embedding_status"] for r in latest).most_common():
        print(f"  {k}: {v}")
    print("-" * 56)
    print("цвет агента на изменённых:")
    for k, v in Counter(str(r["agent_color"]) for r in changed).most_common():
        print(f"  {k}: {v}")
    print("-" * 56)
    impl = [r for r in latest if r["implausible"]]
    if impl:
        print(f"НЕПРАВДОПОДОБНЫЕ правки ({len(impl)}) — глянуть глазами:")
        for r in impl:
            print(f"  [{r['category']:16}] {str(r['product_name'])[:38]:38} агент {r['agent_best']} -> Игорь {r['igor_code']} [{r['agent_color']}]")
    print("=" * 56)

    wb = Workbook(); ws = wb.active; ws.title = "corrections"
    ws.append(COLS)
    for r in out_rows:
        ws.append([r.get(c, "") for c in COLS])
    wb.save(out)
    print(f"Готово: {out}")


if __name__ == "__main__":
    main()
