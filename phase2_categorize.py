"""Phase 2: LLM-based product categorization into TNVED chapter groups.

Returns top-5 most likely 2-digit groups per product.
"""

import json

from config import BATCH_SIZE
from llm_client import LLMClient

PHASE2_SYSTEM_PROMPT = """You are a customs classification expert. For each product, determine the top 5 most likely 2-digit HS chapter codes (ТН ВЭД ЕАЭС).

Available chapters for consumer goods:
21 - food supplements, 33 - perfumery/cosmetics, 34 - soap/wax, 39 - plastics, 42 - leather goods/bags,
44 - wood products, 48 - paper, 61 - knitted clothing, 62 - woven clothing, 63 - textile furnishings (bed linen, curtains, towels),
64 - footwear, 65 - headwear, 69 - ceramics, 70 - glass, 71 - jewelry/watches, 73 - steel articles,
76 - aluminum, 82 - tools/cutlery, 83 - metal fittings, 84 - machinery/appliances, 85 - electronics/lamps,
87 - vehicles/bicycles, 91 - clocks, 94 - furniture/bedding/mattresses/pillows/lamps, 95 - toys/sports, 96 - misc manufactured

CRITICAL RULES:
- Furniture (tables, chairs, shelves, cabinets, drawers, doors for furniture) = 94, even if made of glass/metal/wood
- Pillows and cushions for sleeping = 94 (specifically 9404)
- Bed linen (sheets, pillowcases, duvet covers) = 63
- Cutlery sets (forks, knives, spoons) = 82, NOT 94
- Plastic household articles (trays, containers, bins) = 39
- Glass articles that are NOT furniture = 70
- The product TYPE matters more than the MATERIAL for choosing the chapter

Return a JSON object: {"items": [{"idx": 0, "groups": ["94", "73", "83", "39", "63"]}, ...]}
Give exactly 5 groups per item, ordered by likelihood. First = most likely. Include even less obvious chapters as 4th-5th candidates as a safety net."""


def _format_item_for_prompt(idx: int, row: dict, site_summary: str, max_site_len: int = 500) -> str:
    """Format a single item for the categorization prompt."""
    parts = [f"idx={idx}"]
    for key in ["type", "brand", "color_size", "name_ru", "name_en"]:
        val = row.get(key)
        if val:
            parts.append(f"{key}={val}")
    header = ", ".join(parts)

    if len(site_summary) > max_site_len:
        site_summary = site_summary[:max_site_len] + "..."

    return f"{header}\n    {site_summary}"


def run_phase2(row_dicts: list[dict], site_data: list, client: LLMClient) -> list[list[str]]:
    """Categorize products using LLM. Returns list of top-3 group candidates per item."""
    total = len(row_dicts)
    print(f"Phase 2: Categorizing {total} products via LLM...")

    categories: list[list[str]] = [["unknown"] * 5] * total

    for batch_start in range(0, total, BATCH_SIZE):
        batch_end = min(batch_start + BATCH_SIZE, total)
        batch_indices = list(range(batch_start, batch_end))

        # Build user prompt
        item_texts = []
        for i in batch_indices:
            site_summary = site_data[i].get_summary_for_llm() if site_data[i] else "SITE: unavailable"
            item_texts.append(_format_item_for_prompt(i, row_dicts[i], site_summary))
        user_prompt = "\n\n".join(item_texts)

        try:
            results = client.call(user_prompt, PHASE2_SYSTEM_PROMPT)
        except Exception as e:
            print(f"  Phase 2 batch {batch_start}-{batch_end} failed: {e}")
            continue  # leave as ["unknown", "unknown", "unknown"]

        for res in results:
            idx = res.get("idx")
            groups = res.get("groups", [])
            if idx is None or not isinstance(idx, int) or idx < 0 or idx >= total:
                continue
            # Ensure exactly 3 valid groups
            valid_groups = [str(g).strip() for g in groups if str(g).strip().isdigit() and len(str(g).strip()) == 2]
            while len(valid_groups) < 5:
                valid_groups.append("unknown")
            categories[idx] = valid_groups[:5]

    from collections import Counter
    primary_counts = Counter(cats[0] for cats in categories)
    for cat, cnt in sorted(primary_counts.items()):
        print(f"  Primary group {cat}: {cnt} items")
    print("Phase 2 done")
    return categories
