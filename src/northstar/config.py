"""Paths and settings. Everything can be overridden with environment variables (see .env.example)."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

try:  # read .env (NEO4J_*, ANTHROPIC_API_KEY, NORTHSTAR_*) if python-dotenv is installed
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
except ImportError:
    pass
CLIENT_DATA = Path(os.getenv("NORTHSTAR_CLIENT_DATA", ROOT / "client_data"))
ONTOLOGY_DIR = ROOT / "ontology"
TRACE_DIR = Path(os.getenv("NORTHSTAR_TRACE_DIR", ROOT / "traces"))
ERP_STATE = Path(os.getenv("NORTHSTAR_ERP_STATE", ROOT / "traces" / "mock_erp_state.json"))

# Snapshot reference date of all exports (00_DATA_HANDOVER_NOTE.txt).
TODAY = os.getenv("NORTHSTAR_TODAY", "2026-12-01")

# Optional LLM layer (the "black box" at the bottom of the governance stack).
# With no credentials the pilot runs fully deterministic and the eval is reproducible.
USE_LLM = os.getenv("NORTHSTAR_USE_LLM", "0") == "1"
FAST_MODEL = os.getenv("NORTHSTAR_FAST_MODEL", "claude-haiku-5-5")      # extraction + simple replies
COMPLEX_MODEL = os.getenv("NORTHSTAR_COMPLEX_MODEL", "claude-opus-5-5")  # multi-intent / escalation summaries

NEO4J_URI = os.getenv("NEO4J_URI", "")
NEO4J_USER = os.getenv("NEO4J_USER", "neo4j")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD", "")
