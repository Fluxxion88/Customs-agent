# TNVED Agent — Benchmark Infrastructure

This directory contains tooling to measure classification quality of the TNVED agent over time.

## Goals

- **External metric**: how well agent matches Igor's corrections (commercial KPI).
- **Internal diagnostic**: where Igor's corrections diverge from his own reference code-list (Лист1 in `Коды_ТНВЭД_-1.xlsx`). Surfaces inconsistencies for clarification.
- **Regression safety**: every code/prompt change must be verified against baseline before merging.

## Datasets

- **Dataset B (synthetic)** — 119 reference codes from Igor's `Коды_ТНВЭД_-1.xlsx` Лист1 (EU-base only, 17 RU-only codes excluded pending clarification). Tests Phase 2 + Phase 3 + Phase 4 + Phase 4.5 with synthetic descriptions, no website fetch.
- **Dataset A (real)** — ~1200 rows extracted from 5 corrected reestrs (Belostok, pal_92, SH_MUC1, 0415, report_1504). End-to-end test including Phase 1 site parsing.

Both datasets are EU-base focused. RU-base is currently out of scope.

## Metrics

Headline: `exact_match_10digit` — % of rows where agent code equals Igor's expected code at full 10-digit precision.

Decomposed:
- `match_chapter_2digit` — first 2 digits match (correct category)
- `match_heading_4digit` — first 4 digits match (correct product type)
- `match_subheading_6digit` — first 6 digits match
- `match_full_10digit` — same as headline

Per-pattern (auto-computed by chapter or keyword):
- `baby_clothing` — accuracy on rows containing "детск/baby/kids" or sized 56-152
- `watches` — accuracy on rows in chapter 91
- `footwear` — accuracy on rows in chapter 64
- `jewelry` — accuracy on rows in chapter 71
- `swimwear` — accuracy on rows starting with 6112
- `hats` — accuracy on chapters 6504/6505
- `food_supplements` — accuracy on rows starting with 210690

System health:
- `green_false_positive_rate` — % of agent-VERIFIED rows that don't match expected code
- `yellow_precision` — % of agent-CONFLICT rows that genuinely needed correction
- `api_error_rate` — % of rows where any model returned no code
- `invalid_code_rate` — % of rows where returned code is not in EU base

## Workflow

1. Edit code or prompts.
2. Run Dataset B (~5 min, ~$0.50): `python -m benchmark.runners.run_classification_only --dataset B`
3. Compare with baseline: `python -m benchmark.evaluators.score --run latest --baseline baselines/2026-04-27_initial.json`
4. If green across all metrics → optionally run Dataset A (~30-60 min, ~$5): `python -m benchmark.runners.run_full_pipeline --dataset A`
5. If both show no regressions → merge.

## Layout

- `datasets/` — ground truth JSONs (per-dataset subfolder)
- `runners/` — scripts that execute the pipeline against a dataset
- `evaluators/` — metric computation and reporting
- `baselines/` — committed snapshot files (one per major version)
- `runs/` — per-run output (gitignored, regenerated locally)

## Notes on determinism

LLM outputs are not 100% reproducible even with `temperature=0`. Realistic between-run variance on identical code is 1-2%. Treat improvements ≥3% as signal, smaller deltas as noise. For tight comparisons, run 3× and average.

### Per-model determinism status

- **xAI (Grok)** — `temperature=0`, classification and extraction calls. Deterministic.
- **Anthropic (Sonnet)** — `temperature=0`. Deterministic.
- **OpenAI (gpt-5.4-mini)** — reasoning model, does not accept `temperature` parameter. Determinism is internal to the model's reasoning process and cannot be controlled by us. This is the main remaining source of stochasticity in the pipeline.
