# Dataset B — Synthetic ground truth

Source: Igor's reference code list (Коды_ТНВЭД_-1.xlsx, Лист1).

## Structure

- `ground_truth.json` — 119 items eligible for EU-mode benchmarking.
- `excluded_ru_only.json` — 17 items whose codes exist only in RU base. Pending Igor's confirmation of EU equivalents, then will be merged back.
- `build_from_reference.py` — one-shot script to regenerate JSON files from the source xlsx.

## Item schema

```json
{
  "id": "ref_001",
  "name_ru": "Духи",
  "expected_code": "3303001000",
  "expected_chapter": "33",
  "expected_heading": "3303",
  "source": "igor_reference_list1",
  "source_row": 2
}
```

## Notes

- This dataset tests Phase 2 (categorization) + Phase 3 (Classifier) + Phase 4 (Verifier) + Phase 4.5 (Arbiter) WITHOUT Phase 1 (site fetch). Each item is fed as `name_ru` only; `type`, `brand`, `name_en` are left empty.
- Description text is exactly as Igor wrote it (with original spacing/typos preserved). This reflects what the system encounters when an operator did not fill brand/type fields.
- Single-item-per-row — no duplicates.

## Regenerating

If the source xlsx changes:

```bash
python benchmark/datasets/dataset_B_synthetic/build_from_reference.py
```

Output files are committed to the repo. Never edit `ground_truth.json` by hand.
