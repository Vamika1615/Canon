"""Plain constants. Edit here; no config system on purpose."""
import os
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
LOW_MEMORY = os.getenv("CANON_LOW_MEMORY") == "1"
RAW_OSM = DATA / "raw" / "osm"
BASE = DATA / "base"
BUILD = DATA / "build"
BLIND = DATA / "blind"          # blind test set: only canon.eval may read this
IMAGES = DATA / "images"
LLM_CACHE = DATA / "llm_cache"
MODELS = DATA / "models"        # sentence-transformers cache
FRONTEND_DIST = ROOT / "frontend" / "dist"
DB_PATH = BUILD / "canon.duckdb"
REMIX_APPROVALS_PATH = BUILD / "remix_approvals.jsonl"   # product-team decisions on Remixes (append-only, reversible)
IMPORTS = DATA / "imports"          # supplier-sheet imports people upload: originals, results, decisions
NEGOTIATIONS = DATA / "negotiations"  # supplier rate-review rounds: the rates each supplier sent back (negotiation.py)
INTELLIGENCE = DATA / "intelligence"  # Canon Intelligence: chats, attachments and generated reports
LABELS_PATH = BUILD / "review_labels.jsonl"   # human review labels: training feedback for the matcher

SEED = 20261104
from canon import city as _city  # noqa: E402

CITY = _city.NAME


def raw_osm(cid: str | None = None) -> Path:
    """A city's OpenStreetMap snapshot: the home city's at data/raw/osm, others under data/raw/osm/<id>."""
    cid = cid or _city.ID
    return RAW_OSM if cid == "dubai" else RAW_OSM / cid
CURRENCY = "INR"

# LLM is optional. No key -> offline mode (rules + templates + human queue).
LLM_MODEL = os.environ.get("LLM_MODEL", "anthropic/claude-haiku-5-5")
LLM_API_KEY = os.environ.get("LLM_API_KEY", "")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
if GROQ_API_KEY is None:
    GROQ_API_KEY = dotenv_values(ROOT / ".env", interpolate=False).get("GROQ_API_KEY")
GROQ_API_KEY = (GROQ_API_KEY or "").strip()
if GROQ_API_KEY:
    LLM_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
LLM_ENABLED = bool(GROQ_API_KEY or LLM_API_KEY)
USD_INR = 88.0                  # used to report LLM cost in rupees; assumption, update before demo

# True Price assumptions (each one is shown next to its term in the UI)
DEFAULT_AGENT_CANCEL_RATE = 0.09
COST_OF_CAPITAL_ANNUAL = 0.12   # agency working-capital rate
FAILOVER_FRICTION_INR = 500     # agent time + client friction when a booking must be redone
PICKUP_PP_INR = 450             # taxi to a meeting point and back, per person (activities without hotel pickup)

# Matching hard constraints
NEVER_MERGE_DISTANCE_M = 1500


def mode() -> dict:
    return {"llm": LLM_ENABLED, "llm_model": LLM_MODEL if LLM_ENABLED else None, "data": "synthetic"}

# Held-out partition: ~15% of brand families (or single hotels) and attractions. The matcher never trains or
# tunes on them, the generator applies one extra corruption family only to them, and the evaluation set is
# sampled only from them. Decided by a hash, so no code needs to read the evaluation files to respect it.
HOLDOUT_PCT = 15
EMBED_MODEL = "sentence-transformers/all-MiniLM-L6-v2"


def is_holdout(key: str) -> bool:
    import hashlib
    return int(hashlib.md5(f"holdout:{key}".encode()).hexdigest()[:8], 16) % 100 < HOLDOUT_PCT

# Once MiniLM is in the local cache, never ask the Hugging Face Hub again: on a slow or captive network that
# check hangs a sheet import for minutes, and the demo must work offline. (huggingface_hub reads these at import.)
if (MODELS / ("models--" + EMBED_MODEL.replace("/", "--"))).exists():
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
