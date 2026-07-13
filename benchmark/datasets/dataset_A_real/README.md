# Dataset A — Real reestrs

Source: 5 corrected xlsx files from Igor (Belostok, pal_92, SH_MUC1, 0415, report_1504).
~1100-1200 items in EU mode after filtering RU-only codes.

## Files

- `source_files/` — original xlsx files from Igor (NOT committed; place locally)
- `ground_truth.json` — extracted (name_ru, expected_code) pairs for EU mode
- `excluded_ru_only.json` — items with RU-only codes, pending Igor's confirmation
- `build_from_corrected.py` — one-shot script to regenerate JSON files

## Item schema

```json
{
  "id": "a_00001",
  "name_ru": "БАД витамин D растительный Young Living, ...",
  "expected_code": "2106909803",
  "expected_chapter": "21",
  "expected_heading": "2106",
  "url": "https://...",
  "source_file": "Belostok",
  "source_row": 2
}
```

## Important notes

- `name_ru` is taken from col 20 of the corrected file. This is the AGENT'S enriched name from the first pass (e.g. "Брюки синтетика женские Zara"). This is NOT the raw operator input — it's already an interpretation. Means: this benchmark measures classification quality given good name interpretation. It does NOT measure name-enrichment quality.
- `url` is preserved for future Mode A2 (with Playwright site fetch).
- `expected_code` is the human-corrected code in col 21 — Igor's ground truth.
- 17+ items per file may use RU-only codes (e.g. 2106909803 БАДы) that don't exist in EU base. These go to excluded_ru_only.json and will be re-included after we obtain EU equivalents from Igor.

## Modes

- **Mode A1** — classification only, no website fetch. site_summary = "SITE: unavailable" for all items. Tests Phase 2 + Phase 3 + Phase 4 + Phase 4.5. Faster, isolates classification from parsing errors. ~1.5-2 hours full run.
- **Mode A2** — full pipeline including Phase 1 (Playwright). Tests end-to-end including site parsing. Slower (~3-4 hours), more fragile.

## Regenerating

If source files change:

```bash
python benchmark/datasets/dataset_A_real/build_from_corrected.py
```
