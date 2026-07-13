#!/usr/bin/env python3
"""
analyze_igor_belostok.py — диагностика правок Игоря по реестру Белосток.

ЧТО ДЕЛАЕТ (только SELECT, ничего не пишет в БД):
  1. Читает финальный xlsx Игоря (колонка "Код ТН ВЭД" = его итог).
  2. Находит соответствующий прогон в prod-БД по пересечению номеров отправления.
  3. Матчит каждую строку файла с товаром (items) той же логикой, что db_writer:
     (shipment_id + url) -> fallback shipment_id -> добивка по наименованию, used-set.
  4. Сравнивает код агента (phase3/phase4/phase4.5 + raw_data) с кодом Игоря.
  5. Подтягивает признаки товара (состав, тип, knit/woven, пол...) и наличие
     текста страницы — чтобы делить ошибки на "данные были / данных не было".
  6. Подтягивает corrections прогона — сверяет corr.igor_code с кодом из файла
     (контроль привязки правки к товару) и оценивает пригодность для RAG.
  7. Пишет один файл belostok_analysis.xlsx (3 листа) + печатает сводку.

ЗАПУСК (мак Андрея):
    DATABASE_URL="postgresql://postgres:...@tramway.proxy.rlwy.net:19212/railway" \
    FILE="/путь/к/classified_4799daed_Реестр_Польша_20_05_2026.xlsx" \
    python3 analyze_igor_belostok.py

ОПЦИИ (env):
    RUN_ID=123     — форсировать конкретный прогон (иначе берётся лучший по пересечению).
    OUT=path.xlsx  — путь результата (по умолчанию belostok_analysis.xlsx рядом).

Зависимости: sqlalchemy, psycopg2-binary, openpyxl (уже стоят в проекте).
"""

import os
import sys
import json
import math
from collections import defaultdict, Counter

from sqlalchemy import create_engine, text
from openpyxl import load_workbook, Workbook


# ── helpers ───────────────────────────────────────────────────────────

def norm_code(code) -> str:
    """Точная копия pipeline_runner.normalize_code — чтобы сравнивать как система."""
    if code is None:
        return ""
    if isinstance(code, float):
        if math.isnan(code):
            return ""
        return str(int(code))
    s = str(code).strip()
    if s.endswith(".0"):
        s = s[:-2]
    return s


def norm_name(s) -> str:
    return " ".join(str(s or "").lower().split())


def norm_url(s) -> str:
    return str(s or "").strip().rstrip("/").lower()


def as_dict(v):
    """JSON-колонка может прийти dict (jsonb) или str — приводим к dict."""
    if isinstance(v, dict):
        return v
    if isinstance(v, str) and v.strip():
        try:
            d = json.loads(v)
            return d if isinstance(d, dict) else {}
        except Exception:
            return {}
    return {}


def as_list(v):
    if isinstance(v, list):
        return v
    if isinstance(v, str) and v.strip():
        try:
            d = json.loads(v)
            return d if isinstance(d, list) else []
        except Exception:
            return []
    return []


def trunc(s, n=2000):
    s = "" if s is None else str(s)
    return s if len(s) <= n else s[:n] + "…"


# ── чтение файла Игоря ────────────────────────────────────────────────

def read_igor_file(path):
    """Возвращает (file_rows, code_col_idx, headers).
    file_rows: list of dict(row_idx, shipment_id, url, name, igor_code)."""
    wb = load_workbook(path, read_only=True)
    ws = wb[wb.sheetnames[0]]
    rows = list(ws.iter_rows(values_only=True))
    headers = list(rows[0])

    def find_col(needle):
        for i, h in enumerate(headers):
            if h and needle in str(h).lower().strip():
                return i
        return None

    c_ship = find_col("номер отправления")
    c_url = find_col("ссылка на товар")
    c_name = find_col("наименование товара")
    c_code = find_col("код тн вэд")
    if None in (c_ship, c_code):
        raise SystemExit(f"Не нашёл обязательные колонки в файле: ship={c_ship} code={c_code}")

    file_rows = []
    for ri, r in enumerate(rows[1:], start=2):
        file_rows.append({
            "row_idx": ri,
            "shipment_id": (str(r[c_ship]).strip() if c_ship is not None and r[c_ship] is not None else None),
            "url": (r[c_url] if c_url is not None else None),
            "name": (r[c_name] if c_name is not None else None),
            "igor_code": norm_code(r[c_code]) if c_code is not None else "",
        })
    return file_rows, c_code, headers


# ── поиск прогона ─────────────────────────────────────────────────────

def find_run(engine, ships):
    ships = [s for s in ships if s]
    with engine.connect() as cx:
        rows = cx.execute(text("""
            SELECT i.run_id, r.source_filename, r.created_at, r.items_count,
                   COUNT(DISTINCT i.shipment_id) AS overlap
            FROM items i JOIN runs r ON r.id = i.run_id
            WHERE i.shipment_id = ANY(:ships)
            GROUP BY i.run_id, r.source_filename, r.created_at, r.items_count
            ORDER BY overlap DESC, i.run_id DESC
            LIMIT 8
        """), {"ships": ships}).fetchall()
    return rows


# ── загрузка прогона ──────────────────────────────────────────────────

def load_run(engine, run_id):
    with engine.connect() as cx:
        hdr = cx.execute(text("SELECT headers FROM runs WHERE id=:r"), {"r": run_id}).scalar()
        items = cx.execute(text("""
            SELECT id, item_idx, shipment_id, product_name, product_brand, product_attrs,
                   site_url, site_summary, agent_code, agent_confidence, agent_color,
                   phase3_data, phase4_data, phase45_used, phase45_data, raw_data,
                   is_reviewed, last_edited_at
            FROM items WHERE run_id=:r ORDER BY id DESC
        """), {"r": run_id}).mappings().all()
        corrs = cx.execute(text("""
            SELECT id, item_id, igor_code, was_changed, corrected_filename, upload_id,
                   code_agent, cls_code, ver_code, dec_code, agent_color,
                   embedding_status, corrected_at, item_name, item_url
            FROM corrections WHERE run_id=:r
        """), {"r": run_id}).mappings().all()
    return as_list(hdr), [dict(x) for x in items], [dict(x) for x in corrs]


# ── матчинг файл -> item (как db_writer) ──────────────────────────────

def match(file_rows, items):
    items_by_key = defaultdict(list)
    items_by_ship = defaultdict(list)
    for it in items:  # items уже отсортированы id DESC
        items_by_key[(it["shipment_id"], norm_url(it["site_url"]))].append(it)
        items_by_ship[it["shipment_id"]].append(it)

    used = set()
    out = []
    for fr in file_rows:
        ship = fr["shipment_id"]
        tname = norm_name(fr["name"])
        unorm = norm_url(fr["url"])
        method = ""
        cands = [it for it in items_by_key.get((ship, unorm), []) if it["id"] not in used]
        if cands:
            method = "ship+url"
        else:
            cands = [it for it in items_by_ship.get(ship, []) if it["id"] not in used]
            if cands:
                method = "ship"
        item = None
        if cands:
            if tname:
                for it in cands:
                    if norm_name(it["product_name"]) == tname:
                        item = it
                        method += "+name"
                        break
            if item is None:
                item = cands[0]
                method += "+first"
        if item is not None:
            used.add(item["id"])
        out.append((fr, item, method))
    return out


# ── сборка результата ─────────────────────────────────────────────────

ATTR_KEYS = [
    ("composition", "composition"),
    ("product_type", "product_type_extracted"),
    ("knit_or_woven", "knit_or_woven"),
    ("gender", "gender_extracted"),
    ("age_group", "age_group"),
    ("upper_material", "upper_material"),
    ("key_features", "key_features"),
]


def build(matched, corrs, code_col):
    corr_by_item = defaultdict(list)
    for c in corrs:
        corr_by_item[c["item_id"]].append(c)

    results = []
    for fr, item, method in matched:
        rec = {
            "file_row": fr["row_idx"],
            "shipment_id": fr["shipment_id"],
            "name_file": fr["name"],
            "url_file": fr["url"],
            "igor_code": fr["igor_code"],
            "matched": item is not None,
            "match_method": method,
        }
        if item is None:
            results.append(rec)
            continue

        p3 = as_dict(item["phase3_data"])
        p4 = as_dict(item["phase4_data"])
        p45 = as_dict(item["phase45_data"])
        attrs = as_dict(item["product_attrs"])
        raw = as_list(item["raw_data"])

        cls = norm_code(p3.get("code"))
        ver = norm_code(p4.get("verify_code") or p4.get("code"))
        dec = norm_code(p45.get("code")) if item.get("phase45_used") else ""
        raw_code = norm_code(raw[code_col]) if (code_col is not None and code_col < len(raw)) else ""
        # «лучшая оценка кода агента ДО Игоря»: арбитр > верификатор > классификатор
        agent_best = dec or ver or cls or norm_code(item.get("agent_code"))

        cs = corr_by_item.get(item["id"], [])
        corr = cs[0] if cs else None
        corr_igor = norm_code(corr["igor_code"]) if corr else ""

        ig = fr["igor_code"]
        changed = bool(ig) and (ig != agent_best)
        ch_change = bool(ig) and bool(agent_best) and ig[:2] != agent_best[:2]

        site_sum = item.get("site_summary") or ""
        rec.update({
            "item_id": item["id"],
            "item_idx": item["item_idx"],
            "name_db": item["product_name"],
            "brand": item["product_brand"],
            "agent_best": agent_best,
            "cls_code": cls,
            "ver_code": ver,
            "dec_code": dec,
            "phase45_used": bool(item.get("phase45_used")),
            "raw_code_now": raw_code,          # код в БД сейчас (для правленых == Игорь)
            "agent_color": item.get("agent_color"),
            "agent_confidence": item.get("agent_confidence"),
            "changed": changed,
            "chapter_change": ch_change,
            "agent_chap": agent_best[:2],
            "igor_chap": ig[:2],
            "has_site_text": bool(site_sum.strip()),
            "site_len": len(site_sum),
            "has_correction": corr is not None,
            "corr_igor_code": corr_igor,
            "corr_matches_file": (corr_igor == ig) if corr else None,
            "corr_filename": corr["corrected_filename"] if corr else "",
            "embedding_status": corr["embedding_status"] if corr else "",
            "is_reviewed": bool(item.get("is_reviewed")),
        })
        for ak, ik in ATTR_KEYS:
            rec[ak] = attrs.get(ik) or ""
        # для листа reasoning
        rec["_p3"] = trunc(json.dumps(p3, ensure_ascii=False), 1800)
        rec["_p4"] = trunc(json.dumps(p4, ensure_ascii=False), 1800)
        rec["_p45"] = trunc(json.dumps(p45, ensure_ascii=False), 1800)
        results.append(rec)
    return results


# ── сводка ────────────────────────────────────────────────────────────

def summarize(results, corrs):
    matched = [r for r in results if r.get("matched")]
    changed = [r for r in matched if r.get("changed")]
    chch = [r for r in changed if r.get("chapter_change")]

    s = {}
    s["file_rows"] = len(results)
    s["matched"] = len(matched)
    s["unmatched"] = len(results) - len(matched)
    s["changed"] = len(changed)
    s["chapter_changes"] = len(chch)
    s["within_chapter"] = len(changed) - len(chch)

    # топ переходов глав на сменах главы
    trans = Counter((r["agent_chap"], r["igor_chap"]) for r in chch)
    s["top_transitions"] = trans.most_common(20)

    # данные были / не было среди changed
    had_comp = sum(1 for r in changed if str(r.get("composition", "")).strip())
    had_type = sum(1 for r in changed if str(r.get("product_type", "")).strip())
    had_site = sum(1 for r in changed if r.get("has_site_text"))
    s["changed_had_composition"] = had_comp
    s["changed_had_product_type"] = had_type
    s["changed_had_site_text"] = had_site
    s["changed_no_data"] = sum(
        1 for r in changed
        if not str(r.get("composition", "")).strip()
        and not str(r.get("product_type", "")).strip()
        and not r.get("has_site_text")
    )

    # цвет/уверенность на ошибках (агент был «уверен» и всё равно ошибся?)
    s["changed_by_color"] = Counter(str(r.get("agent_color")) for r in changed).most_common()

    # контроль привязки: corr.igor_code != код из файла
    with_corr = [r for r in matched if r.get("has_correction")]
    s["items_with_correction"] = len(with_corr)
    s["corr_mismatch_file"] = sum(1 for r in with_corr if r.get("corr_matches_file") is False)

    # corrections прогона: источники
    s["corr_total"] = len(corrs)
    s["corr_inapp"] = sum(1 for c in corrs if (c.get("corrected_filename") or "") == "in-app edit")
    s["corr_was_changed"] = sum(1 for c in corrs if c.get("was_changed"))
    return s


def print_summary(run_meta, s):
    p = print
    p("\n" + "=" * 60)
    p("СВОДКА — реестр Белосток")
    p("=" * 60)
    p(f"Прогон: run_id={run_meta['run_id']}  файл={run_meta['source_filename']!r}")
    p(f"        создан={run_meta['created_at']}  items={run_meta['items_count']}")
    p("-" * 60)
    p(f"Строк в файле:        {s['file_rows']}")
    p(f"Сматчено с БД:        {s['matched']}   не сматчено: {s['unmatched']}")
    p(f"Игорь изменил код:    {s['changed']}")
    p(f"  из них смена главы: {s['chapter_changes']}")
    p(f"  внутри главы:       {s['within_chapter']}")
    p("-" * 60)
    p("Среди изменённых — были ли данные у агента:")
    p(f"  был состав:         {s['changed_had_composition']}")
    p(f"  был тип товара:     {s['changed_had_product_type']}")
    p(f"  был текст страницы: {s['changed_had_site_text']}")
    p(f"  совсем без данных:  {s['changed_no_data']}")
    p("-" * 60)
    p("Цвет агента на изменённых (был ли «уверен»):")
    for col, n in s["changed_by_color"]:
        p(f"  {col:10}: {n}")
    p("-" * 60)
    p("Топ переходов глав (агент -> Игорь) на сменах главы:")
    for (a, b), n in s["top_transitions"]:
        p(f"  гл.{a} -> гл.{b}: {n}")
    p("-" * 60)
    p("Контроль привязки правок:")
    p(f"  items с correction:        {s['items_with_correction']}")
    p(f"  corr.igor != код в файле:  {s['corr_mismatch_file']}  (в идеале 0)")
    p(f"  corrections всего у run:   {s['corr_total']}  (in-app: {s['corr_inapp']}, was_changed: {s['corr_was_changed']})")
    p("=" * 60 + "\n")


# ── запись xlsx ───────────────────────────────────────────────────────

ROW_COLS = [
    "file_row", "shipment_id", "item_id", "item_idx", "matched", "match_method",
    "name_db", "brand", "url_file",
    "igor_code", "agent_best", "cls_code", "ver_code", "dec_code", "phase45_used",
    "raw_code_now", "changed", "chapter_change", "agent_chap", "igor_chap",
    "agent_color", "agent_confidence",
    "composition", "product_type", "knit_or_woven", "gender", "age_group",
    "upper_material", "key_features",
    "has_site_text", "site_len",
    "has_correction", "corr_igor_code", "corr_matches_file", "embedding_status", "is_reviewed",
]


def write_xlsx(results, s, run_meta, out_path):
    wb = Workbook()

    ws = wb.active
    ws.title = "rows"
    ws.append(ROW_COLS)
    for r in results:
        ws.append([r.get(c, "") for c in ROW_COLS])

    wr = wb.create_sheet("reasoning")
    wr.append(["item_id", "shipment_id", "name", "agent_best", "igor_code",
               "chapter_change", "phase3", "phase4", "phase45"])
    for r in results:
        if r.get("matched") and r.get("changed"):
            wr.append([r.get("item_id"), r.get("shipment_id"), r.get("name_db"),
                       r.get("agent_best"), r.get("igor_code"), r.get("chapter_change"),
                       r.get("_p3", ""), r.get("_p4", ""), r.get("_p45", "")])

    wsum = wb.create_sheet("summary")
    wsum.append(["metric", "value"])
    wsum.append(["run_id", run_meta["run_id"]])
    wsum.append(["source_filename", str(run_meta["source_filename"])])
    wsum.append(["created_at", str(run_meta["created_at"])])
    for k in ["file_rows", "matched", "unmatched", "changed", "chapter_changes",
              "within_chapter", "changed_had_composition", "changed_had_product_type",
              "changed_had_site_text", "changed_no_data", "items_with_correction",
              "corr_mismatch_file", "corr_total", "corr_inapp", "corr_was_changed"]:
        wsum.append([k, s[k]])
    wsum.append([])
    wsum.append(["transition agent->igor", "count"])
    for (a, b), n in s["top_transitions"]:
        wsum.append([f"гл.{a} -> гл.{b}", n])
    wsum.append([])
    wsum.append(["agent_color on changed", "count"])
    for col, n in s["changed_by_color"]:
        wsum.append([str(col), n])

    wb.save(out_path)


# ── main ──────────────────────────────────────────────────────────────

def main():
    db = os.environ.get("DATABASE_URL")
    fpath = os.environ.get("FILE")
    if not db or not fpath:
        raise SystemExit("Нужны env: DATABASE_URL и FILE")
    out_path = os.environ.get("OUT", "belostok_analysis.xlsx")

    file_rows, code_col_file, _ = read_igor_file(fpath)
    print(f"Файл: {len(file_rows)} строк, колонка кода #{code_col_file}")

    engine = create_engine(db)

    ships = {r["shipment_id"] for r in file_rows if r["shipment_id"]}
    cands = find_run(engine, list(ships))
    if not cands:
        raise SystemExit("Не нашёл ни одного прогона с пересечением по номерам отправления")

    print("\nКандидаты-прогоны (по пересечению номеров отправления):")
    for c in cands:
        print(f"  run_id={c.run_id}  overlap={c.overlap}/{len(ships)}  "
              f"items={c.items_count}  file={c.source_filename!r}  created={c.created_at}")

    forced = os.environ.get("RUN_ID")
    run_id = int(forced) if forced else int(cands[0].run_id)
    best = next((c for c in cands if int(c.run_id) == run_id), cands[0])
    run_meta = {"run_id": run_id, "source_filename": best.source_filename,
                "created_at": best.created_at, "items_count": best.items_count}
    print(f"\nБеру run_id={run_id}\n")

    headers, items, corrs = load_run(engine, run_id)
    # колонка кода в raw_data берётся из headers прогона (не из файла)
    code_col = None
    for i, h in enumerate(headers):
        if h and "код тн вэд" in str(h).lower().strip():
            code_col = i
            break

    matched = match(file_rows, items)
    results = build(matched, corrs, code_col)
    s = summarize(results, corrs)
    print_summary(run_meta, s)
    write_xlsx(results, s, run_meta, out_path)
    print(f"Готово: {out_path}")


if __name__ == "__main__":
    main()
