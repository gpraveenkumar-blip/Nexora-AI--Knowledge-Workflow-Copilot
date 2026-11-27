"""End-to-end smoke test against a running backend.

    python scripts/smoke.py
    python scripts/smoke.py --url http://127.0.0.1:8000/api/v1

Registers a throwaway account, uploads the sample PDFs, asks a question, runs an
evaluation case and prints what actually happened. Exit code 1 if a step fails.
"""
from __future__ import annotations

import argparse
import uuid
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]


def step(label: str, ok: bool, detail: str = "") -> bool:
    print(f"[{'PASS' if ok else 'FAIL'}] {label}{(' — ' + detail) if detail else ''}")
    return ok


def main() -> int:
    parser = argparse.ArgumentParser(description="Smoke-test a running NEXORA AI backend")
    parser.add_argument("--url", default="http://127.0.0.1:8000/api/v1")
    args = parser.parse_args()

    base = args.url.rstrip("/")
    failures = 0
    with httpx.Client(timeout=120) as client:
        try:
            health = client.get(f"{base}/health")
        except httpx.ConnectError:
            print(f"Cannot reach {base}. Start the backend first.")
            return 1
        failures += 0 if step("health", health.status_code == 200,
                              health.json().get("status", "")) else 1
        ready = client.get(f"{base}/ready")
        failures += 0 if step("ready", ready.status_code == 200) else 1

        email = f"smoke-{uuid.uuid4().hex[:8]}@example.com"
        register = client.post(f"{base}/auth/register",
                               json={"email": email, "password": "SmokePassword123",
                                     "full_name": "Smoke Test"})
        if not step("register", register.status_code in (200, 201), register.text[:120]):
            return 1
        token = register.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        documents = []
        for pdf in sorted((ROOT / "samples").glob("*.pdf")):
            with pdf.open("rb") as handle:
                response = client.post(f"{base}/documents/upload", headers=headers,
                                       files={"files": (pdf.name, handle.read(), "application/pdf")})
            if step(f"upload {pdf.name}", response.status_code == 201, response.text[:160]):
                documents += response.json().get("documents", [])
            else:
                failures += 1

        if documents:
            ask = client.post(f"{base}/chat/ask", headers=headers,
                              json={"question": "What is the annual leave entitlement?"})
            payload = ask.json() if ask.status_code == 200 else {}
            citations = payload.get("citations", [])
            step("ask", ask.status_code == 200,
                 f"mode={payload.get('generation_mode')} citations={len(citations)}")
            if citations:
                print(f"       cited: {citations[0]['filename']} page {citations[0]['page']}")
            failures += 0 if ask.status_code == 200 else 1

            search = client.post(f"{base}/search", headers=headers,
                                 json={"query": "remote work", "top_k": 5})
            failures += 0 if step("search explorer", search.status_code == 200) else 1

            report = client.get(f"{base}/evaluation/report", headers=headers)
            failures += 0 if step("evaluation report", report.status_code == 200) else 1

            metrics = client.get(f"{base}/observability/metrics", headers=headers)
            failures += 0 if step("observability", metrics.status_code == 200) else 1

        tools = client.get(f"{base}/tools", headers=headers)
        failures += 0 if step("tool registry", tools.status_code == 200,
                              f"{len(tools.json().get('tools', []))} tools") else 1

    print("\nAll steps passed." if not failures else f"\n{failures} step(s) failed.")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
