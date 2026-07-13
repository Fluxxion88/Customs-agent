"""Configuration settings."""

import os
from dotenv import load_dotenv

load_dotenv()

OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")
PORT = int(os.environ.get("PORT", 8000))

# xAI (Grok) API — Phase 4 verification
XAI_API_KEY = os.environ.get("XAI_API_KEY", "")
XAI_BASE_URL = "https://api.x.ai/v1"

# Anthropic API — Phase 4.5 arbiter
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")

# Exa.ai — Phase 1.6 enrichment (fallback when Playwright + Phase 1.5 left key fields empty)
EXA_API_KEY = os.environ.get("EXA_API_KEY", "")
EXA_ENABLED = os.environ.get("EXA_ENABLED", "false").lower() in ("true", "1", "yes")

# LLM tier: "pro" = powerful models, "mini" = cheap models (default)
LLM_TIER = os.environ.get("LLM_TIER", "mini")

if LLM_TIER == "pro":
    OPENAI_MODEL = "gpt-5.4"
    XAI_MODEL = "grok-4-1-fast"
    ANTHROPIC_MODEL = "claude-opus-4-6"
else:
    OPENAI_MODEL = "gpt-5.4-mini"
    XAI_MODEL = "grok-4-1-fast"
    ANTHROPIC_MODEL = "claude-sonnet-4-6"


FETCH_CONCURRENCY = 10
FETCH_TIMEOUT = 10
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36"
)

BATCH_SIZE = 15  # items per LLM batch (15 = shorter prompts, fewer empty responses from GPT)

# Domain substitutions for URL fetching
DOMAIN_SUBS = {
    "gomez.moda/it/": "gomez.pl/en/",
}

PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(PROJECT_DIR, "data")
PROMPTS_DIR = os.path.join(PROJECT_DIR, "prompts")
SPECS_DIR = os.path.join(PROJECT_DIR, "specs")
EXAMPLES_DIR = os.path.join(PROJECT_DIR, "examples")

TNVED_DB_PATH = os.path.join(DATA_DIR, "tnved_active.json")
COLUMN_MAPPING_PATH = os.path.join(SPECS_DIR, "column_mapping.json")
CLASSIFICATION_EXAMPLES_PATH = os.path.join(EXAMPLES_DIR, "classification_examples.json")

CLASSIFY_PROMPT_PATH = os.path.join(PROMPTS_DIR, "classify.txt")

# Code base variants (RU = ТН ВЭД ЕАЭС, EU = EU Combined Nomenclature)
CODES_DB_RU = os.path.join(DATA_DIR, "tnved_active.json")
CODES_DB_EU = os.path.join(DATA_DIR, "tnved_active_eu.json")
PROMPT_RU = os.path.join(PROMPTS_DIR, "classify.txt")
PROMPT_EU = os.path.join(PROMPTS_DIR, "classify_eu.txt")

CONFLICT_FILL_COLOR = "FFCCCC"

MATERIAL_KEYWORDS = {
    "faux leather": "искусственная кожа",
    "vegan leather": "искусственная кожа",
    "eco leather": "искусственная кожа",
    "pu leather": "искусственная кожа",
    "genuine leather": "натуральная кожа",
    "real leather": "натуральная кожа",
    "100% leather": "натуральная кожа",
    "leather": "кожа",
    "fabric": "текстиль",
    "textile": "текстиль",
    "cotton": "хлопок",
    "wool": "шерсть",
    "merino wool": "шерсть",
    "merino": "шерсть",
    "silk": "шёлк",
    "polyester": "полиэстер",
    "synthetic": "синтетика",
    "nylon": "нейлон",
    "canvas": "текстиль",
    "suede": "замша",
    "cashmere": "кашемир",
}
