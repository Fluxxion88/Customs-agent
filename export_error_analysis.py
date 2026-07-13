#!/usr/bin/env python3
"""
export_error_analysis.py — READ-ONLY добор данных под задачу улучшения промпта (handoff §5.1).

Кнопочный экспорт "Download all data" НЕ содержит reasoning и кодов по отдельным моделям.
Этот скрипт достаёт их прямо из БД (только SELECT, ничего не пишет в БД) и кладёт в CSV:
для каждой правки Игоря — что предложила КАЖДАЯ модель (GPT / Grok / Sonnet), с какой
уверенностью и каким reasoning, плюс material/gender и site_summary. Это даёт ответ не только
на «ЧТО система спутала», но и на «ПОЧЕМУ» и «КАКАЯ модель чаще мажет».

Кладётся в корень проекта рядом с export_learning_data.py (untracked, не коммитить).

Запуск из корня проекта:
    DATABASE_URL="<public_url>" python3 export_error_analysis.py                  # все правки
    DATABASE_URL="<public_url>" python3 export_error_analysis.py --false-greens-only
    DATABASE_URL="<public_url>" python3 export_error_analysis.py --changed-only
    DATABASE_URL="<public_url>" python3 export_error_analysis.py --code-base eu

Вывод: error_analysis.csv  +  печатная сводка (какая модель чаще расходится с Игорем).
Приложи CSV к новому чату-штурману вместе с FINDINGS-2026-06-08-error-analysis.md.
"""
import argparse
import csv
import re

from database import SessionLocal
from models import Correction, Item, Run


def norm(v) -> str:
    return re.sub(r"\D", "", str(v or ""))


def jget(d, *keys):
    """Безопасно достать поле из JSON-колонки (dict | None)."""
    if not isinstance(d, dict):
        return ""
    for k in keys:
        if k in d and d[k] not in (None, ""):
            return d[k]
    return ""


def clip(s, n):
    s = str(s or "").replace("\n", " ").strip()
    return s if len(s) <= n else s[:n] + "…"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--changed-only", action="store_true",
                    help="только реально изменённые коды (was_changed=True)")
    ap.add_argument("--false-greens-only", action="store_true",
                    help="только ложнозелёные: agent_color=green И was_changed=True")
    ap.add_argument("--code-base", default=None, help="фильтр прогона: eu / ru")
    args = ap.parse_args()

    s = SessionLocal()
    try:
        q = (s.query(Correction, Item, Run.code_base, Run.source_filename)
               .join(Item, Correction.item_id == Item.id)
               .outerjoin(Run, Correction.run_id == Run.id))
        if args.code_base:
            q = q.filter(Run.code_base == args.code_base)
        rows = q.all()

        out = []
        # счётчики «какая модель разошлась с финальным кодом Игоря»
        miss = {"gpt": 0, "grok": 0, "sonnet": 0}
        seen_model = {"gpt": 0, "grok": 0, "sonnet": 0}

        for corr, it, code_base, src in rows:
            changed = bool(corr.was_changed)
            color = (it.agent_color or "")
            if args.changed_only and not changed:
                continue
            if args.false_greens_only and not (changed and color == "green"):
                continue

            p3 = it.phase3_data if isinstance(it.phase3_data, dict) else {}
            p4 = it.phase4_data if isinstance(it.phase4_data, dict) else {}
            p45 = it.phase45_data if isinstance(it.phase45_data, dict) else {}

            cls_code = norm(jget(p3, "code") or corr.cls_code)
            ver_code = norm(jget(p4, "verify_code", "code") or corr.ver_code)
            dec_used = bool(it.phase45_used)
            dec_code = norm(jget(p45, "code") or corr.dec_code) if dec_used else ""
            igor = norm(corr.igor_code)

            # учёт промахов по моделям (только где есть и код модели, и код Игоря)
            for tag, mc in (("gpt", cls_code), ("grok", ver_code), ("sonnet", dec_code)):
                if mc and igor:
                    seen_model[tag] += 1
                    if mc != igor:
                        miss[tag] += 1

            out.append({
                "item_id": it.id,
                "run_id": corr.run_id,
                "code_base": code_base or "",
                "source_file": src or "",
                "product_name": clip(it.product_name, 80),
                "brand": it.product_brand or "",
                "site_summary": clip(it.site_summary, 300),
                "agent_code": norm(it.agent_code),
                "agent_color": color,
                "agent_confidence": it.agent_confidence or "",
                "igor_code": igor,
                "was_changed": int(changed),
                "agent_g4": norm(it.agent_code)[:4],
                "igor_g4": igor[:4],
                "within_heading": int(norm(it.agent_code)[:4] == igor[:4]),
                # GPT (Classifier)
                "cls_code": cls_code,
                "cls_conf": jget(p3, "confidence"),
                "cls_material": jget(p3, "material"),
                "cls_gender": jget(p3, "gender"),
                "cls_missing": jget(p3, "missing_data"),
                "cls_reasoning": clip(jget(p3, "reasoning"), 400),
                # Grok (Verifier)
                "ver_code": ver_code,
                "ver_conf": jget(p4, "confidence"),
                "ver_reasoning": clip(jget(p4, "reasoning"), 400),
                # Sonnet (Decider)
                "dec_used": int(dec_used),
                "dec_code": dec_code,
                "dec_conf": jget(p45, "confidence"),
                "dec_reasoning": clip(jget(p45, "reasoning"), 400),
            })

        if not out:
            print("Нет строк под заданные фильтры.")
            return

        with open("error_analysis.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(out[0].keys()))
            w.writeheader()
            w.writerows(out)

        print("\n" + "=" * 60)
        print("  ДОБОР ДАННЫХ ПО ОШИБКАМ — error_analysis.csv")
        print("=" * 60)
        mode = ("ложнозелёные" if args.false_greens_only
                else "только изменённые" if args.changed_only
                else "все правки")
        print(f"  Режим: {mode}{', code_base='+args.code_base if args.code_base else ''}")
        print(f"  Строк выгружено: {len(out)}")
        print()
        print("  --- Как часто КАЖДАЯ модель разошлась с кодом Игоря ---")
        for tag in ("gpt", "grok", "sonnet"):
            n, m = seen_model[tag], miss[tag]
            rate = f"{100*m/n:.1f}%" if n else "—"
            label = {"gpt": "GPT (Classifier)", "grok": "Grok (Verifier)",
                     "sonnet": "Sonnet (Decider)"}[tag]
            print(f"  {label:<20} промахов {m:<4} из {n:<4} ({rate})")
        print()
        print("  CSV содержит per-model код+confidence+reasoning, material, gender,")
        print("  site_summary — этого нет в кнопочном экспорте. Приложи к новому чату.\n")

    finally:
        s.close()


if __name__ == "__main__":
    main()
