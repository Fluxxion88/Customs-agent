"""Configuration settings."""

import os
from dotenv import load_dotenv

load_dotenv()

OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")
PORT = int(os.environ.get("PORT", 8000))

# xAI (Grok) API — Phase 4 verification
XAI_API_KEY = os.environ.get("XAI_API_KEY", "")
XAI_BASE_URL = "https://api.x.ai/v1"

# Nebius Token Factory — OpenAI-compatible, powers Classifier (Phase 2+3) and Verifier (Phase 4)
NEBIUS_API_KEY = os.environ.get("NEBIUS_API_KEY", "")
NEBIUS_BASE_URL = os.environ.get("NEBIUS_BASE_URL", "https://api.tokenfactory.nebius.com/v1/")
NEBIUS_CLASSIFY_MODEL = os.environ.get("NEBIUS_CLASSIFY_MODEL", "Qwen/Qwen3-235B-A22B-Instruct-2507")
NEBIUS_VERIFY_MODEL = os.environ.get("NEBIUS_VERIFY_MODEL", "meta-llama/Llama-3.3-70B-Instruct")

# Anthropic API — Phase 4.5 arbiter
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")

# Exa.ai — Phase 1.6 enrichment (fallback when Playwright + Phase 1.5 left key fields empty)
EXA_API_KEY = os.environ.get("EXA_API_KEY", "")
EXA_ENABLED = os.environ.get("EXA_ENABLED", "false").lower() in ("true", "1", "yes")

# Web step provider — "youcom" (You.com Search API) or "playwright" (fallback)
WEB_PROVIDER = os.environ.get("WEB_PROVIDER", "youcom")
YDC_API_KEY = os.environ.get("YDC_API_KEY", "")
YDC_SEARCH_URL = os.environ.get("YDC_SEARCH_URL", "https://api.ydc-index.io/v1/search")
YDC_COUNT = int(os.environ.get("YDC_COUNT", "5"))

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

# Code base variants (RU = EAEU HS, EU = EU Combined Nomenclature, US = US HTS)
CODES_DB_RU = os.path.join(DATA_DIR, "tnved_active.json")
CODES_DB_EU = os.path.join(DATA_DIR, "tnved_active_eu.json")
CODES_DB_US = os.path.join(DATA_DIR, "hts_us.json")
PROMPT_RU = os.path.join(PROMPTS_DIR, "classify.txt")
PROMPT_EU = os.path.join(PROMPTS_DIR, "classify_eu.txt")
PROMPT_US = os.path.join(PROMPTS_DIR, "classify_us.txt")

CONFLICT_FILL_COLOR = "FFCCCC"

MATERIAL_KEYWORDS = {
    "faux leather": "artificial leather",
    "vegan leather": "artificial leather",
    "eco leather": "artificial leather",
    "pu leather": "artificial leather",
    "genuine leather": "genuine leather",
    "real leather": "genuine leather",
    "100% leather": "genuine leather",
    "leather": "leather",
    "fabric": "textile",
    "textile": "textile",
    "cotton": "cotton",
    "wool": "wool",
    "merino wool": "wool",
    "merino": "wool",
    "silk": "silk",
    "polyester": "polyester",
    "synthetic": "synthetic",
    "nylon": "nylon",
    "canvas": "textile",
    "suede": "suede",
    "cashmere": "cashmere",
}
