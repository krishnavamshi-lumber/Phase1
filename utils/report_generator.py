"""
HTML report generator for comparison results.
"""

from __future__ import annotations

import io
import re
from datetime import datetime
from pathlib import Path

try:
    import fitz  # PyMuPDF
except ImportError:
    raise ImportError("Missing dependency. Run: pip install pymupdf")

try:
    import pandas as pd
except ImportError:
    raise ImportError("Missing dependency. Run: pip install pandas openpyxl")


# ── PDF Pass/Fail Extraction ───────────────────────────────────────────────────

def extract_pdf_status(pdf_bytes: bytes) -> dict:
    try:
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")

        if len(doc) == 0:
            raise ValueError("PDF has no pages")

        first_page = doc[0]
        text = first_page.get_text()

        words_added_match   = re.search(r"Words\s+added\s*:\s*\+?(\d+)", text, re.IGNORECASE)
        words_removed_match = re.search(r"Words\s+removed\s*:\s*-?(\d+)", text, re.IGNORECASE)
        percent_match       = re.search(r"(?:Percentage\s+changed|%\s*changed)\s*:\s*([\d.]+)", text, re.IGNORECASE)
        pages_match         = re.search(r"Pages\s+compared\s*:\s*(\d+)", text, re.IGNORECASE)

        words_added     = int(words_added_match.group(1))   if words_added_match   else 0
        words_removed   = int(words_removed_match.group(1)) if words_removed_match else 0
        percent_changed = float(percent_match.group(1))     if percent_match       else 0.0
        pages_compared  = int(pages_match.group(1))         if pages_match         else 1

        is_pass = words_added == 0 and words_removed == 0
        status  = "PASS" if is_pass else "FAIL"

        details = (
            f"Added: +{words_added}, "
            f"Removed: -{words_removed}, "
            f"Changed: {percent_changed}%"
        )

        return {
            "status":          status,
            "words_added":     words_added,
            "words_removed":   words_removed,
            "percent_changed": percent_changed,
            "pages_compared":  pages_compared,
            "details":         details,
        }

    except Exception as e:
        return {
            "status":          "ERROR",
            "words_added":     0,
            "words_removed":   0,
            "percent_changed": 0.0,
            "pages_compared":  1,
            "details":         f"Error reading PDF: {str(e)}",
        }


# ── CSV/Excel Pass/Fail Extraction ────────────────────────────────────────────

def extract_excel_status(excel_bytes: bytes) -> dict:
    try:
        xls = pd.ExcelFile(io.BytesIO(excel_bytes))
        sheets_checked      = 0
        total_different     = 0
        total_changed       = 0
        total_added         = 0
        total_removed       = 0
        sheets_with_status  = 0
        changed_details     = []

        for sheet_name in xls.sheet_names:
            df = pd.read_excel(io.BytesIO(excel_bytes), sheet_name=sheet_name, dtype=str)
            sheets_checked += 1

            if "Status" in df.columns:
                sheets_with_status += 1
                statuses             = df["Status"].fillna("").str.upper().str.strip()
                changed_in_sheet     = int((statuses == "CHANGED").sum())
                added_in_sheet       = int((statuses == "ADDED").sum())
                removed_in_sheet     = int((statuses == "REMOVED").sum())
                different_in_sheet   = changed_in_sheet + added_in_sheet + removed_in_sheet
                if different_in_sheet > 0:
                    total_different += different_in_sheet
                    total_changed   += changed_in_sheet
                    total_added     += added_in_sheet
                    total_removed   += removed_in_sheet
                    changed_details.append(
                        f"{sheet_name}: {changed_in_sheet} changed, "
                        f"{added_in_sheet} added, {removed_in_sheet} removed rows"
                    )

        if sheets_checked > 0 and sheets_with_status == 0:
            raise ValueError("No Status column found in any sheet")

        is_pass = total_different == 0
        status  = "PASS" if is_pass else "FAIL"

        if changed_details:
            details = ", ".join(changed_details)
        else:
            details = f"No changes detected across {sheets_checked} sheet(s)"

        return {
            "status":          status,
            "sheets_checked":  sheets_checked,
            "rows_changed":    total_changed,
            "rows_added":      total_added,
            "rows_removed":    total_removed,
            "rows_different":  total_different,
            "details":         details,
        }

    except Exception as e:
        return {
            "status":         "ERROR",
            "sheets_checked": 0,
            "rows_changed":   0,
            "rows_added":     0,
            "rows_removed":   0,
            "rows_different": 0,
            "details":        f"Error reading Excel: {str(e)}",
        }


# ── Unified Pass/Fail Extractor ────────────────────────────────────────────────

def extract_comparison_status(diff_file_bytes: bytes, filename: str) -> dict:
    if diff_file_bytes is None:
        return {
            "status":    "MISSING",
            "file_type": "unknown",
            "details":   "Diff file not found",
        }

    ext = Path(filename).suffix.lower()

    if ext == ".pdf":
        result = extract_pdf_status(diff_file_bytes)
        result["file_type"] = "pdf"
        return result
    elif ext in (".xlsx", ".xls"):
        result = extract_excel_status(diff_file_bytes)
        result["file_type"] = "excel"
        return result
    else:
        return {
            "status":    "ERROR",
            "file_type": "unknown",
            "details":   f"Unsupported file type: {ext}",
        }


# ── HTML Report Generator ──────────────────────────────────────────────────────

def generate_html_report(comparison_results: list[dict], timestamp: str = None) -> str:
    if timestamp is None:
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    total_comparisons = len(comparison_results)
    passed_count  = sum(1 for r in comparison_results if r.get("status") == "PASS")
    failed_count  = sum(1 for r in comparison_results if r.get("status") == "FAIL")
    missing_count = sum(1 for r in comparison_results if r.get("status") == "MISSING")
    error_count   = sum(1 for r in comparison_results if r.get("status") == "ERROR")

    rows_html = ""
    for result in comparison_results:
        company     = result.get("company_name", "N/A")
        report_type = result.get("report_type", "N/A")
        payperiod   = result.get("base_period", "N/A")
        status      = result.get("status", "UNKNOWN")
        details     = result.get("details", "")

        if status == "PASS":
            status_html = '<span style="color:#28a745;font-weight:bold;">&#10003; PASS</span>'
        elif status == "FAIL":
            status_html = '<span style="color:#dc3545;font-weight:bold;">&#10007; FAIL</span>'
        elif status == "MISSING":
            status_html = '<span style="color:#ffc107;font-weight:bold;">&#9888; MISSING</span>'
        else:
            status_html = f'<span style="color:#6c757d;font-weight:bold;">? {status}</span>'

        detail_text = str(details) if details else ""

        rows_html += f"""
        <tr>
            <td style="border:1px solid #ddd;padding:10px;">{company}</td>
            <td style="border:1px solid #ddd;padding:10px;">{report_type}</td>
            <td style="border:1px solid #ddd;padding:10px;">{payperiod}</td>
            <td style="border:1px solid #ddd;padding:10px;text-align:center;">{status_html}</td>
            <td style="border:1px solid #ddd;padding:10px;font-size:0.9em;">{detail_text}</td>
        </tr>
        """

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Payroll Comparison Report</title>
    <style>
        body {{
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            margin: 0; padding: 20px; background-color: #f5f5f5;
        }}
        .container {{
            max-width: 1200px; margin: 0 auto; background-color: white;
            padding: 20px; border-radius: 8px; box-shadow: 0 2px 4px rgba(0,0,0,0.1);
        }}
        h1 {{ color: #333; text-align: center; border-bottom: 3px solid #007bff; padding-bottom: 10px; }}
        .summary {{
            display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
            gap: 15px; margin-bottom: 30px;
        }}
        .summary-card {{
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white; padding: 20px; border-radius: 8px; text-align: center;
        }}
        .summary-card h3 {{ margin: 0; font-size: 0.9em; opacity: 0.9; }}
        .summary-card .number {{ font-size: 2.5em; font-weight: bold; margin-top: 10px; }}
        .summary-card.passed {{ background: linear-gradient(135deg, #11998e 0%, #38ef7d 100%); }}
        .summary-card.failed {{ background: linear-gradient(135deg, #ee0979 0%, #ff6a00 100%); }}
        .summary-card.missing {{ background: linear-gradient(135deg, #f093fb 0%, #f5576c 100%); }}
        .summary-card.error {{ background: linear-gradient(135deg, #4facfe 0%, #00f2fe 100%); }}
        .timestamp {{ text-align: right; color: #666; font-size: 0.9em; margin-bottom: 20px; }}
        table {{ width: 100%; border-collapse: collapse; margin-top: 20px; }}
        th {{ background-color: #007bff; color: white; padding: 12px; text-align: left; font-weight: 600; }}
        td {{ border: 1px solid #ddd; padding: 10px; }}
        tr:nth-child(even) {{ background-color: #f9f9f9; }}
        tr:hover {{ background-color: #f0f0f0; }}
        .footer {{
            text-align: center; margin-top: 30px; padding-top: 20px;
            border-top: 1px solid #ddd; color: #666; font-size: 0.9em;
        }}
    </style>
</head>
<body>
    <div class="container">
        <h1>Payroll Comparison Report</h1>
        <div class="timestamp">Generated: {timestamp}</div>
        <div class="summary">
            <div class="summary-card">
                <h3>Total Comparisons</h3>
                <div class="number">{total_comparisons}</div>
            </div>
            <div class="summary-card passed">
                <h3>Passed</h3>
                <div class="number">{passed_count}</div>
            </div>
            <div class="summary-card failed">
                <h3>Failed</h3>
                <div class="number">{failed_count}</div>
            </div>
            <div class="summary-card missing">
                <h3>Missing Files</h3>
                <div class="number">{missing_count}</div>
            </div>
            <div class="summary-card error">
                <h3>Errors</h3>
                <div class="number">{error_count}</div>
            </div>
        </div>
        <table>
            <thead>
                <tr>
                    <th>Company</th>
                    <th>Report Type</th>
                    <th>Pay Period</th>
                    <th>Status</th>
                    <th>Details</th>
                </tr>
            </thead>
            <tbody>
                {rows_html}
            </tbody>
        </table>
        <div class="footer">
            <p>Automated payroll QA comparison report. Current week vs previous week.</p>
        </div>
    </div>
</body>
</html>"""

    return html


def _launch_chromium(playwright):
    launch_attempts = ({}, {"channel": "chrome"}, {"channel": "msedge"})
    last_error = None
    for launch_options in launch_attempts:
        try:
            return playwright.chromium.launch(headless=True, **launch_options)
        except Exception as exc:
            last_error = exc
    raise RuntimeError(
        "Unable to launch Chromium for report rendering. "
        "Run 'playwright install chromium' or install Chrome/Edge."
    ) from last_error


def render_html_report(html_content: str, output_format: str = "pdf") -> tuple[bytes, str, str]:
    output_format = output_format.lower()
    if output_format not in ("pdf", "png"):
        raise ValueError(f"Unsupported output format '{output_format}'. Use 'pdf' or 'png'.")

    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise ImportError("Missing dependency. Run: pip install playwright") from exc

    extension = output_format
    mime_type = "application/pdf" if output_format == "pdf" else "image/png"

    with sync_playwright() as playwright:
        browser = _launch_chromium(playwright)
        try:
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.set_content(html_content, wait_until="networkidle")

            if output_format == "pdf":
                page.add_style_tag(content="""
                    @page { size: A4 landscape; margin: 10mm; }
                    @media print {
                        body { background: #fff; padding: 0; }
                        .container { max-width: none; box-shadow: none; }
                        table { font-size: 10px; table-layout: fixed; }
                        th, td { word-break: break-word; }
                    }
                """)
                rendered_bytes = page.pdf(
                    format="A4",
                    landscape=True,
                    print_background=True,
                    margin={"top": "12mm", "right": "10mm", "bottom": "12mm", "left": "10mm"},
                )
            else:
                rendered_bytes = page.screenshot(full_page=True, type="png")
        finally:
            browser.close()

    return rendered_bytes, extension, mime_type
