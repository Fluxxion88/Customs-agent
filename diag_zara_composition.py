"""
diag_zara_composition.py — READ-ONLY диагностика извлечения состава.

Прогоняет РЕАЛЬНЫЙ Phase 1 (phase1_fetch.run_phase1) на нескольких URL и
показывает, попадает ли СОСТАВ в site_summary, который видят модели.

Ничего не пишет в БД, не трогает прод, не меняет файлы проекта.
Запускать в папке ФОРКА.

Использование:
    python diag_zara_composition.py "URL1" "URL2" ...
Если URL не передать — возьмутся дефолтные примеры (замени на свои из реестра).

Цель: отделить две гипотезы —
  H1 (извлечение): в тексте НЕТ состава  → чинить фетч (phase1_fetch).
  H2 (модель):      в тексте ЕСТЬ состав, но ИИ игнорит → чинить промпт.
"""

import re
import sys

from phase1_fetch import run_phase1

# Маркеры состава на разных языках (Zara/MD — испанский/английский/польский и т.д.)
FIBER_WORDS = [
    "cotton", "algod", "polyester", "poliéster", "poliester", "polyamide",
    "poliamida", "elastane", "elastano", "elastan", "viscose", "viscosa",
    "wool", "lana", "linen", "lino", "len", "silk", "seda", "cashmere",
    "cachemir", "modal", "lyocell", "acrylic", "acrilico", "spandex",
    "хлопок", "полиэстер", "полиамид", "эластан", "вискоза", "шерсть",
    "лён", "лен", "шёлк", "шелк", "кашемир", "модал", "лиоцелл",
]
COMPOSITION_HEADERS = [
    "composition", "composición", "composicion", "skład", "skł", "состав",
    "materiały", "material", "fabric", "care & origin", "care, & origin",
]
PCT = re.compile(r"\b\d{1,3}\s*%")


def scan(text: str):
    low = (text or "").lower()
    fibers = sorted({w for w in FIBER_WORDS if w in low})
    headers = sorted({h for h in COMPOSITION_HEADERS if h in low})
    pcts = PCT.findall(text or "")
    return fibers, headers, pcts


def snippet_around(text: str, needle: str, pad: int = 160) -> str:
    low = (text or "").lower()
    pos = low.find(needle.lower())
    if pos < 0:
        return ""
    a = max(0, pos - pad)
    b = min(len(text), pos + len(needle) + pad)
    return "…" + text[a:b].replace("\n", " ").strip() + "…"


DEFAULT_URLS = [
    # ЗАМЕНИ на реальные ссылки из реестра (Zara/Massimo Dutti/H&M):
    "https://www.zara.com/pl/en/",
    "https://www.massimodutti.com/pl/en/",
]


def main():
    urls = sys.argv[1:] or DEFAULT_URLS
    print(f"Диагностика извлечения состава на {len(urls)} URL\n" + "=" * 70)

    results = run_phase1(urls)

    verdict_counts = {"H1_no_composition": 0, "H2_composition_present": 0, "no_data": 0}

    for i, (url, sd) in enumerate(zip(urls, results), 1):
        print(f"\n[{i}] {url[:90]}")
        print(f"    url_status = {sd.url_status}")
        print(f"    jsonld     = {'есть' if sd.jsonld else 'нет'}", end="")
        if sd.jsonld:
            jl_mat = sd.get_material()
            print(f" (material из JSON-LD: {jl_mat!r})")
        else:
            print()

        summary = sd.get_summary_for_llm()
        print(f"    site_summary длина = {len(summary)} символов")

        if sd.url_status != "ok" or summary.strip() == "SITE: unavailable":
            print("    ⚠️  данных нет — этот URL не годится для теста (страница не открылась)")
            verdict_counts["no_data"] += 1
            continue

        fibers, headers, pcts = scan(summary)
        print(f"    найдены волокна:    {fibers if fibers else '— НЕТ'}")
        print(f"    заголовки состава:  {headers if headers else '— НЕТ'}")
        print(f"    проценты (NN%):     {pcts[:8] if pcts else '— НЕТ'}")

        has_composition = bool(fibers) and (bool(pcts) or bool(headers))
        if has_composition:
            print("    ➜ ВЕРДИКТ: состав В ТЕКСТЕ ЕСТЬ → склоняемся к H2 (модель игнорит/пишет ерунду)")
            verdict_counts["H2_composition_present"] += 1
            for h in headers[:1]:
                s = snippet_around(summary, h)
                if s:
                    print(f"      контекст: {s[:260]}")
        else:
            print("    ➜ ВЕРДИКТ: состава в тексте НЕТ → H1 (фетч не раскрывает аккордеон)")
            verdict_counts["H1_no_composition"] += 1

    print("\n" + "=" * 70)
    print("ИТОГ:")
    print(f"  H1 (нет состава в тексте, чинить фетч):       {verdict_counts['H1_no_composition']}")
    print(f"  H2 (состав есть, чинить промпт/логику):       {verdict_counts['H2_composition_present']}")
    print(f"  страница не открылась (не считается):         {verdict_counts['no_data']}")
    print("\nПришли этот вывод штурману целиком.")


if __name__ == "__main__":
    main()
