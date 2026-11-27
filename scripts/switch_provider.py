"""Switch the LLM provider from the command line.

    python scripts/switch_provider.py                    # show the current one
    python scripts/switch_provider.py groq               # switch, keeping the key
    python scripts/switch_provider.py gemini --key AIza... --model gemini-3.8-flash
    python scripts/switch_provider.py list

This writes LLM_PROVIDER / LLM_MODEL / LLM_BASE_URL in .env. A key given with
--key is written too — that is the only time a key touches the file, and it is
never echoed back.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.llm.registry import PROVIDERS, get_spec  # noqa: E402

ENV_PATH = ROOT / ".env"


def read_env() -> dict[str, str]:
    values: dict[str, str] = {}
    if ENV_PATH.exists():
        for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.strip().startswith("#"):
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip()
    return values


def write_env(values: dict[str, str]) -> None:
    lines = ["# Updated by scripts/switch_provider.py"]
    lines += [f"{key}={value}" for key, value in values.items()]
    ENV_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Switch the LLM provider")
    parser.add_argument("provider", nargs="?", help="provider name, or 'list'")
    parser.add_argument("--key", help="API key to store in .env")
    parser.add_argument("--model", help="override the model")
    parser.add_argument("--base-url", help="override the base URL (custom providers)")
    args = parser.parse_args()

    if args.provider == "list":
        print(f"{'provider':<12} {'default model':<38} env var")
        for name, spec in PROVIDERS.items():
            print(f"{name:<12} {spec.default_model:<38} {spec.env_var}")
        return 0

    values = read_env()
    if not args.provider:
        print(f"provider : {values.get('LLM_PROVIDER', '(unset)')}")
        print(f"model    : {values.get('LLM_MODEL', '(provider default)')}")
        print(f"base url : {values.get('LLM_BASE_URL', '(provider default)')}")
        print(f"key      : {'set' if values.get('LLM_API_KEY') else 'not set'}")
        return 0

    name = args.provider.strip().lower()
    try:
        spec = get_spec(name)
    except Exception as exc:
        print(f"error: {exc}")
        return 2

    values["LLM_PROVIDER"] = name
    values["LLM_MODEL"] = args.model or ""
    values["LLM_BASE_URL"] = args.base_url or ""
    if args.key:
        values["LLM_API_KEY"] = args.key
    if spec.requires_base_url and not args.base_url:
        print("error: the custom provider needs --base-url")
        return 2

    write_env(values)
    print(f"provider switched to {name} ({spec.label})")
    print(f"default model: {args.model or spec.default_model}")
    if not values.get("LLM_API_KEY"):
        print("reminder: no key set. Add LLM_API_KEY or pass --key, then run "
              "python scripts/doctor.py --test")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
