"""Generate the sample PDFs used by the demo, the evaluation dataset and the tests.

Everything here is synthetic company policy text written for this project, so the
repository ships no third-party document.  Requires PyMuPDF (``pip install pymupdf``).

    python scripts/make_sample_pdf.py
    python scripts/make_sample_pdf.py --out samples
"""
from __future__ import annotations

import argparse
from pathlib import Path

HANDBOOK_PAGES = [
    (
        "Employee Handbook 2026 — Working Arrangements",
        [
            "1. Remote work",
            "Employees may work remotely up to three days per week, subject to manager approval.",
            "Remote days must be recorded in the scheduling tool by the Thursday of the previous week.",
            "Employees on probation (the first 90 days) work on site unless the manager agrees otherwise.",
            "",
            "2. Core hours",
            "Core collaboration hours are 10:00 to 16:00 India Standard Time. Meetings are scheduled",
            "inside these hours unless every attendee agrees to an exception.",
        ],
    ),
    (
        "Employee Handbook 2026 — Expenses and Equipment",
        [
            "3. Home internet reimbursement",
            "The reimbursement limit for home internet is 1500 rupees per month.",
            "Claims are submitted monthly with a copy of the bill and are paid with the next payroll.",
            "",
            "4. Equipment",
            "New joiners receive a laptop, a monitor and a headset. Replacement is approved after",
            "three years of service, or earlier if the device is faulty and out of warranty.",
            "Lost equipment must be reported to the IT desk within 24 hours.",
        ],
    ),
    (
        "Employee Handbook 2026 — Leave",
        [
            "5. Annual leave",
            "Annual leave entitlement is 24 days per calendar year.",
            "Up to 10 unused days may be carried over to the following year; anything above that lapses.",
            "",
            "6. Sick leave",
            "Sick leave is 12 days per calendar year and does not require a medical certificate for",
            "absences of two days or fewer. Longer absences need a certificate from a registered practitioner.",
            "",
            "7. Parental leave",
            "Primary carers receive 26 weeks of paid parental leave. Secondary carers receive 8 weeks.",
        ],
    ),
    (
        "Employee Handbook 2026 — Security and Conduct",
        [
            "8. Data handling",
            "Customer data may only be stored in approved systems. Personal cloud storage is prohibited.",
            "Any suspected data breach must be reported to the security team within one hour of discovery.",
            "",
            "9. Passwords and devices",
            "Multi-factor authentication is mandatory on every company account.",
            "Passwords must be at least 14 characters and are rotated every 180 days.",
            "",
            "10. Acceptable use",
            "Company devices are for work use. Incidental personal use is permitted but must not",
            "install unapproved software or disable endpoint protection.",
        ],
    ),
]

VENDOR_PAGES = [
    (
        "Vendor Agreement — Brightline Analytics (Extract)",
        [
            "1. Scope",
            "Brightline Analytics provides quarterly reporting services for the retail division.",
            "",
            "2. Fees",
            "The annual fee is 4,80,000 rupees, invoiced quarterly in advance.",
            "Late payment attracts interest of 1.5 percent per month on the outstanding amount.",
            "",
            "3. Term",
            "The agreement runs for 24 months from 1 April 2026 and renews automatically for",
            "12 months unless either party gives 60 days written notice.",
        ],
    ),
    (
        "Vendor Agreement — Brightline Analytics (Extract)",
        [
            "4. Data protection",
            "The vendor processes personal data only on documented instructions from the company.",
            "Any sub-processor must be approved in writing, and a list is maintained in Appendix B.",
            "",
            "5. Service levels",
            "Quarterly reports are due within 10 working days of quarter end.",
            "If a report is more than 5 working days late, the company may withhold 10 percent of that",
            "quarter's fee.",
            "",
            "6. Termination for cause",
            "Either party may terminate immediately on a material breach that is not remedied within",
            "30 days of written notice.",
        ],
    ),
]

DOCUMENTS = {
    "employee_handbook_2026.pdf": HANDBOOK_PAGES,
    "vendor_agreement_brightline.pdf": VENDOR_PAGES,
}


def build_pdf(pages: list[tuple[str, list[str]]], destination: Path) -> Path:
    try:
        import fitz  # PyMuPDF
    except ImportError as exc:  # pragma: no cover
        raise SystemExit("PyMuPDF is required: pip install pymupdf") from exc

    document = fitz.open()
    for title, lines in pages:
        page = document.new_page()
        margin, top = 60, 70
        page.insert_text((margin, top), title, fontsize=15, fontname="helv")
        y = top + 34
        for line in lines:
            if line:
                page.insert_text((margin, y), line, fontsize=10.5, fontname="helv")
            y += 18
            if y > 760:
                page = document.new_page()
                y = top

    destination.parent.mkdir(parents=True, exist_ok=True)
    document.save(str(destination))
    document.close()
    return destination


def main() -> None:
    parser = argparse.ArgumentParser(description="Create the sample PDFs")
    parser.add_argument("--out", default="samples", help="output directory")
    args = parser.parse_args()

    target = Path(args.out)
    for name, pages in DOCUMENTS.items():
        path = build_pdf(pages, target / name)
        print(f"wrote {path} ({path.stat().st_size} bytes, {len(pages)} pages)")


if __name__ == "__main__":
    main()
