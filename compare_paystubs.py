"""
Paystub Comparison Tool
Compares two paystub PDFs using Claude AI and reports differences and warnings.

Usage:
    python compare_paystubs.py <pdf1> <pdf2>
    python compare_paystubs.py  (uses default download paths)
"""

import base64
import sys
from pathlib import Path

import anthropic

# ── Default paths (from the automation downloads) ─────────────────────────────
DOWNLOADS_DIR = Path(__file__).parent / "data-driven-files" / "timesheets" / "downloads"

SYSTEM_PROMPT = """You are a payroll auditor with deep expertise in reading paystubs and payroll reports.
You analyze documents with precision, catching numerical discrepancies, missing items, and unusual patterns.
Always be specific — cite exact figures, line items, and field names from the documents."""

COMPARISON_PROMPT = """I have two paystub PDFs to compare. Analyze both thoroughly and provide your response in the following format:

---
## PAYSTUB 1 SUMMARY
- Employee: [name, ID if shown]
- Pay Period: [dates]
- Pay Type: [regular/off-cycle/etc]
- Gross Pay: $[amount]
- Total Deductions: $[amount]
- Net Pay: $[amount]
- Hours / Earnings breakdown: [list each earnings code with hours and amount]
- Deductions breakdown: [list each deduction with amount]
- Any other notable fields

---
## PAYSTUB 2 SUMMARY
[same structure as above]

---
## DIFFERENCES
List every field that differs between the two paystubs. For each difference:
- Field: [field name]
  - Paystub 1: [value]
  - Paystub 2: [value]
  - Change: [+/- amount or % if numeric]

If no differences found, state: "No differences detected."

---
## ⚠️ WARNINGS
Flag any of the following (leave section blank if none apply):
- Numerical changes greater than 10% in any pay component
- Missing earnings codes or deductions that appear in one but not the other
- Different pay periods or unexpected date ranges
- Net pay changes greater than $100
- Any field that looks incorrect or unusual
- Different employee names or IDs

If no warnings, state: "No warnings."
---"""


def encode_pdf(path: Path) -> str:
    with open(path, "rb") as f:
        return base64.standard_b64encode(f.read()).decode("utf-8")


def compare_paystubs(pdf1_path: Path, pdf2_path: Path) -> str:
    print(f"Comparing:\n  [1] {pdf1_path}\n  [2] {pdf2_path}\n")

    pdf1_data = encode_pdf(pdf1_path)
    pdf2_data = encode_pdf(pdf2_path)

    client = anthropic.Anthropic()

    with client.messages.stream(
        model="claude-opus-4-6",
        max_tokens=4096,
        thinking={"type": "adaptive"},
        system=SYSTEM_PROMPT,
        messages=[
            {
                "role": "user",
                "content": [
                    {
                        "type": "document",
                        "source": {
                            "type": "base64",
                            "media_type": "application/pdf",
                            "data": pdf1_data,
                        },
                        "title": f"Paystub 1 — {pdf1_path.name}",
                    },
                    {
                        "type": "document",
                        "source": {
                            "type": "base64",
                            "media_type": "application/pdf",
                            "data": pdf2_data,
                        },
                        "title": f"Paystub 2 — {pdf2_path.name}",
                    },
                    {
                        "type": "text",
                        "text": COMPARISON_PROMPT,
                    },
                ],
            }
        ],
    ) as stream:
        result = ""
        for text in stream.text_stream:
            print(text, end="", flush=True)
            result += text

    print()  # newline after streaming
    return result


def main():
    if len(sys.argv) == 3:
        pdf1 = Path(sys.argv[1])
        pdf2 = Path(sys.argv[2])
    elif len(sys.argv) == 1:
        # Default: compare the two most recent paystub.pdf files in downloads
        pdf1 = DOWNLOADS_DIR / "paystub.pdf"
        pdf2 = DOWNLOADS_DIR / "paystub.pdf"
        print("No arguments provided. Pass two PDF paths:")
        print("  python compare_paystubs.py <pdf_week1> <pdf_week2>")
        sys.exit(1)
    else:
        print("Usage: python compare_paystubs.py <pdf1> <pdf2>")
        sys.exit(1)

    for path in (pdf1, pdf2):
        if not path.exists():
            print(f"Error: File not found: {path}")
            sys.exit(1)

    compare_paystubs(pdf1, pdf2)


if __name__ == "__main__":
    main()
