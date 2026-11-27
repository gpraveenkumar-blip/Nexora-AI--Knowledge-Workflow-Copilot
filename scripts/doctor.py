"""Check this installation before you demo it.

    python scripts/doctor.py             # configuration and capabilities
    python scripts/doctor.py --test      # also make one real provider call

Prints what is configured, what is missing, and exactly how to fix each gap. It
never prints a key.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

OK = "  OK   "
WARN = "  WARN "
FAIL = "  FAIL "
INFO = "  ..   "


def check_configuration() -> list[str]:
    from app.core.config import settings

    problems: list[str] = []
    print("\nConfiguration")
    print(f"{INFO} environment        {settings.environment}")
    print(f"{INFO} database           {settings.database_url.split('@')[-1]}")

    if settings.jwt_secret_key:
        print(f"{OK} JWT_SECRET_KEY      set ({len(settings.jwt_secret_key)} chars)")
    else:
        print(f"{FAIL} JWT_SECRET_KEY      missing — generate one:")
        print('       python -c "import secrets;print(secrets.token_urlsafe(48))"')
        problems.append("JWT_SECRET_KEY is not set; tokens are signed with an ephemeral key")

    if settings.llm_configured:
        print(f"{OK} LLM provider        {settings.llm_provider} "
              f"(model {settings.llm_model or 'provider default'})")
    else:
        print(f"{FAIL} LLM provider        no key configured for '{settings.llm_provider}'")
        print("       Add one in the UI (Settings → LLM configuration) or set LLM_API_KEY in .env.")
        problems.append("No LLM provider key: answers will be refused or labelled extractive")

    if settings.allow_extractive_fallback:
        print(f"{WARN} extractive fallback enabled (fine for a demo, disable in production)")
    return problems


def check_capabilities() -> list[str]:
    problems: list[str] = []
    print("\nCapabilities")
    try:
        import faiss  # noqa: F401
        print(f"{OK} vector index        FAISS")
    except ImportError:
        print(f"{WARN} vector index        NumPy fallback (pip install faiss-cpu)")

    try:
        import sentence_transformers  # noqa: F401
        print(f"{OK} embeddings          sentence-transformers")
    except ImportError:
        print(f"{WARN} embeddings          hashing fallback (pip install sentence-transformers)")
        print("       Weaker semantic recall; citations still work.")

    try:
        import rank_bm25  # noqa: F401
        print(f"{OK} BM25                rank-bm25")
    except ImportError:
        print(f"{WARN} BM25                term-frequency fallback (pip install rank-bm25)")

    try:
        from langgraph.graph import StateGraph  # noqa: F401
        print(f"{OK} agent engine        LangGraph")
    except ImportError:
        print(f"{WARN} agent engine        built-in async loop (pip install langgraph)")

    try:
        import pymupdf  # noqa: F401
        print(f"{OK} sample PDFs         PyMuPDF available")
    except ImportError:
        print(f"{INFO} sample PDFs         PyMuPDF not installed (pip install pymupdf)")
    return problems


def check_database() -> list[str]:
    print("\nDatabase")
    from app.db.database import database_health, init_db

    try:
        init_db()
        health = database_health()
        if health.get("ok"):
            print(f"{OK} reachable           {health['dialect']} ({health['url']})")
        else:
            print(f"{FAIL} unreachable         {health.get('error')}")
            return ["Database is not reachable"]
    except Exception as exc:
        print(f"{FAIL} error               {type(exc).__name__}: {exc}")
        return ["Database initialisation failed"]
    return []


def check_files() -> list[str]:
    print("\nFiles")
    problems: list[str] = []
    dataset = ROOT / "datasets" / "eval_cases.jsonl"
    print(f"{OK if dataset.exists() else WARN} evaluation dataset  {dataset.name}")
    env = ROOT / ".env"
    if env.exists():
        print(f"{OK} .env                present")
    else:
        print(f"{WARN} .env                missing (copy .env.example to .env)")
    samples = ROOT / "samples"
    if samples.exists() and any(samples.glob("*.pdf")):
        print(f"{OK} sample PDFs         {len(list(samples.glob('*.pdf')))} file(s)")
    else:
        print(f"{INFO} sample PDFs         run: python scripts/make_sample_pdf.py")
    return problems


async def test_provider() -> list[str]:
    print("\nProvider test (one real call)")
    from app.core.config import settings
    from app.llm.factory import create_from_settings

    if not settings.llm_configured:
        print(f"{FAIL} skipped             no key configured")
        return ["Provider test skipped: no key"]

    provider = create_from_settings()
    result = await provider.test_connection()
    await provider.aclose()
    if result.ok:
        print(f"{OK} {result.provider:<18} {result.latency_ms:.0f} ms · sample “{result.sample}”")
        return []
    print(f"{FAIL} {result.provider:<18} {result.message}")
    return [f"Provider test failed: {result.message}"]


def main() -> int:
    parser = argparse.ArgumentParser(description="Check the NEXORA AI installation")
    parser.add_argument("--test", action="store_true", help="make one real provider call")
    args = parser.parse_args()

    print("=" * 74)
    print("NEXORA AI — installation check")
    print("=" * 74)

    problems = []
    problems += check_configuration()
    problems += check_capabilities()
    problems += check_database()
    problems += check_files()
    if args.test:
        problems += asyncio.run(test_provider())

    print("\n" + "=" * 74)
    if problems:
        print(f"{len(problems)} item(s) need attention:")
        for problem in problems:
            print(f"  - {problem}")
        print("=" * 74)
        return 1
    print("Everything needed for a demo is in place.")
    print("=" * 74)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
