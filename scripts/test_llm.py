"""Checks the configured LLM end to end with one tiny, non-confidential prompt. Run from the repo root: python scripts/test_llm.py"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.envfile import load_env
load_env()
from app.llm_factory import llm_status, get_narrator

st = llm_status()
print("status:", st)
if not (st["enabled"] and st["has_key"]):
    sys.exit("LLM not configured: set IPO_LLM=gemini and GEMINI_API_KEY in .env")
c = get_narrator().client
try:
    r = c.messages.create(model=st["model"], max_tokens=200, messages=[{"role": "user", "content": "Reply with the single word: ready"}])
    print("reply:", r.content[0].text.strip())
    print("OK")
except Exception as e:
    sys.exit(f"FAILED: {type(e).__name__}: {e}")
