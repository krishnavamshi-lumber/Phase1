"""
generate_report.py
==================
Uses Claude API to generate a professional payroll comparison Word document.

Usage:
    python generate_report.py <current_paystub.pdf> <previous_paystub.pdf> <company_day> <output.docx>

Example:
    python generate_report.py paystub_monday.pdf paystub_monday_prev.pdf Monday report_monday.docx

Company → Reviewer name mapping:
    Monday    → Pranav
    Tuesday   → Neelima
    Wednesday → Pradeep
    Thursday  → Niharika
    Friday    → Shubham
"""

import json
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from paystub_validator import (
    parse_all_paystubs,
    validate_stub,
    compare_stubs,
    Paystub,
)
from union_report_validator import (
    compare_union_reports,
    extract_union_report,
    UnionReport,
)

# ── Company → Reviewer name ────────────────────────────────────────────────────
REVIEWERS = {
    "Monday":    "Pranav",
    "Tuesday":   "Neelima",
    "Wednesday": "Pradeep",
    "Thursday":  "Niharika",
    "Friday":    "Shubham",
}

# ── Anthropic model ────────────────────────────────────────────────────────────
CLAUDE_MODEL = "claude-haiku-4-5-20251001"


# ── Helpers ────────────────────────────────────────────────────────────────────

def _stub_to_dict(stub: Paystub) -> dict:
    """Convert a Paystub dataclass to a plain dict for JSON serialisation."""
    return {
        "employee_name":    stub.employee_name,
        "employee_id":      stub.employee_id,
        "employment_type":  stub.employment_type,
        "company_name":     stub.company_name,
        "pay_period_start": stub.pay_period_start,
        "pay_period_end":   stub.pay_period_end,
        "pay_day":          stub.pay_day,
        "gross_pay":        stub.gross_pay,
        "total_hours":      stub.total_hours,
        "net_pay":          stub.net_pay,
        "total_employee_taxes_period": stub.total_employee_taxes_period,
        "total_employer_taxes_period": stub.total_employer_taxes_period,
        "earnings": [
            {
                "description": e.description,
                "taxable":     e.taxable,
                "hours":       e.hours,
                "hourly_rate": e.hourly_rate,
                "amount":      e.amount,
            }
            for e in stub.earnings
        ],
        "employee_taxes": [
            {"description": t.description, "period_amount": t.period_amount, "ytd_amount": t.ytd_amount}
            for t in stub.employee_taxes
        ],
        "employee_deductions": [
            {"description": t.description, "period_amount": t.period_amount, "ytd_amount": t.ytd_amount}
            for t in stub.employee_deductions
        ],
        "employer_contributions": [
            {"description": t.description, "period_amount": t.period_amount, "ytd_amount": t.ytd_amount}
            for t in stub.employer_contributions
        ],
        "employer_taxes": [
            {"description": t.description, "period_amount": t.period_amount, "ytd_amount": t.ytd_amount}
            for t in stub.employer_taxes
        ],
        "summary": {
            "gross":           stub.summary_gross,
            "reimbursements":  stub.summary_reimbursements,
            "taxes":           stub.summary_taxes,
            "deductions":      stub.summary_deductions,
            "net_pay":         stub.summary_net_pay,
        },
    }


def _build_report_data(
    current_pdf: str,
    previous_pdf: str,
    company_day: str,
) -> dict:
    """
    Parse both PDFs, run validation and comparison, and return a structured
    dict with everything Claude needs to write the report.
    """
    reviewer = REVIEWERS.get(company_day, company_day)

    current_stubs  = parse_all_paystubs(current_pdf)
    previous_stubs = parse_all_paystubs(previous_pdf) if previous_pdf else []

    map_curr = {s.employee_id: s for s in current_stubs  if s.employee_id}
    map_prev = {s.employee_id: s for s in previous_stubs if s.employee_id}

    all_ids = sorted(set(map_curr) | set(map_prev))

    employees = []
    for emp_id in all_ids:
        curr = map_curr.get(emp_id)
        prev = map_prev.get(emp_id)

        val_warns = []
        diffs     = []
        cmp_warns = []

        if curr:
            val_warns += validate_stub(curr, f"Current/{emp_id}")
        if prev:
            val_warns += validate_stub(prev, f"Previous/{emp_id}")
        if curr and prev:
            diffs, cmp_warns = compare_stubs(curr, prev)

        employees.append({
            "employee_id":      emp_id,
            "employee_name":    (curr or prev).employee_name,
            "current_stub":     _stub_to_dict(curr) if curr else None,
            "previous_stub":    _stub_to_dict(prev) if prev else None,
            "differences":      diffs,
            "validation_warnings": val_warns,
            "comparison_warnings": cmp_warns,
            "status": (
                "NEW"     if not prev else
                "MISSING" if not curr else
                "OK"      if not diffs else
                "CHANGED"
            ),
        })

    total_current_gross = sum(s.gross_pay for s in map_curr.values())
    total_current_net   = sum(s.net_pay   for s in map_curr.values())
    total_prev_gross    = sum(s.gross_pay for s in map_prev.values())
    total_prev_net      = sum(s.net_pay   for s in map_prev.values())

    return {
        "company_day":      company_day,
        "reviewer":         reviewer,
        "generated_at":     datetime.now().strftime("%B %d, %Y %I:%M %p"),
        "current_period":   f"{current_stubs[0].pay_period_start} – {current_stubs[0].pay_period_end}" if current_stubs else "Unknown",
        "previous_period":  f"{previous_stubs[0].pay_period_start} – {previous_stubs[0].pay_period_end}" if previous_stubs else "No previous paystub",
        "total_employees":  len(all_ids),
        "employees":        employees,
        "totals": {
            "current_gross": total_current_gross,
            "current_net":   total_current_net,
            "previous_gross": total_prev_gross,
            "previous_net":   total_prev_net,
            "gross_delta":   total_current_gross - total_prev_gross,
            "net_delta":     total_current_net   - total_prev_net,
        },
        "has_previous": bool(previous_stubs),
    }


def _build_union_report_data(
    current_union_reports: dict[str, str],
    previous_union_reports: dict[str, str],
    company_day: str,
    current_period: str,
    previous_period: str | None,
) -> dict:
    reviewer = REVIEWERS.get(company_day, company_day)
    comparisons = []

    for union_name in sorted(current_union_reports):
        current_path = current_union_reports[union_name]
        previous_path = previous_union_reports.get(union_name)

        try:
            current_report = extract_union_report(current_path)
        except Exception as e:
            comparisons.append({
                "union_name": union_name,
                "current_present": True,
                "previous_present": bool(previous_path),
                "status": "ERROR",
                "error": f"Failed to parse current report: {e}",
                "diffs": [],
                "warnings": [f"Could not parse current union report for '{union_name}'"],
            })
            continue

        if previous_path:
            try:
                previous_report = extract_union_report(previous_path)
                diffs, warnings = compare_union_reports(current_report, previous_report)
                status = "CHANGED" if diffs else "OK"
            except Exception as e:
                diffs = []
                warnings = [f"Failed to parse previous report: {e}"]
                status = "ERROR"
        else:
            diffs = []
            warnings = [f"Previous union report missing for '{union_name}'."]
            status = "NEW"

        comparisons.append({
            "union_name": union_name,
            "current_present": True,
            "previous_present": bool(previous_path),
            "status": status,
            "current_employees": len(current_report.employees),
            "current_reg_hours": current_report.total_reg_hours,
            "current_reg_earnings": current_report.total_reg_earnings,
            "current_ot_hours": current_report.total_ot_hours,
            "current_ot_earnings": current_report.total_ot_earnings,
            "current_dot_hours": current_report.total_dot_hours,
            "current_dot_earnings": current_report.total_dot_earnings,
            "diffs": diffs,
            "warnings": warnings,
        })

    for union_name in sorted(previous_union_reports):
        if union_name in current_union_reports:
            continue
        try:
            previous_report = extract_union_report(previous_union_reports[union_name])
            comparisons.append({
                "union_name": union_name,
                "current_present": False,
                "previous_present": True,
                "status": "MISSING",
                "previous_employees": len(previous_report.employees),
                "previous_reg_hours": previous_report.total_reg_hours,
                "previous_reg_earnings": previous_report.total_reg_earnings,
                "previous_ot_hours": previous_report.total_ot_hours,
                "previous_ot_earnings": previous_report.total_ot_earnings,
                "previous_dot_hours": previous_report.total_dot_hours,
                "previous_dot_earnings": previous_report.total_dot_earnings,
                "diffs": [],
                "warnings": [f"Current union report missing for '{union_name}'."],
            })
        except Exception as e:
            comparisons.append({
                "union_name": union_name,
                "current_present": False,
                "previous_present": True,
                "status": "ERROR",
                "error": f"Failed to parse previous report: {e}",
                "diffs": [],
                "warnings": [f"Could not parse previous union report for '{union_name}'"],
            })

    return {
        "report_type": "union",
        "company_day": company_day,
        "reviewer": reviewer,
        "generated_at": datetime.now().strftime("%B %d, %Y %I:%M %p"),
        "current_period": current_period,
        "previous_period": previous_period or "No previous union week",
        "total_unions_current": len(current_union_reports),
        "total_unions_previous": len(previous_union_reports),
        "comparisons": comparisons,
        "has_previous": bool(previous_union_reports),
    }


def generate_union_report(
    current_union_reports: dict[str, str],
    previous_union_reports: dict[str, str],
    company_day: str,
    current_period: str,
    previous_period: str | None,
    output_docx: str,
) -> str:
    report_data = _build_union_report_data(
        current_union_reports,
        previous_union_reports,
        company_day,
        current_period,
        previous_period,
    )

    markdown_report = _call_claude(report_data)
    _markdown_to_docx(markdown_report, output_docx, company_day)
    return output_docx


def _call_claude(report_data: dict) -> str:
    """
    Call Claude API with the full report data.
    Returns the generated report as a markdown string.
    """
    import anthropic

    from dotenv import load_dotenv
    load_dotenv()
    client = anthropic.Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY"))

    if report_data.get("report_type") == "union":
        system_prompt = """You are a payroll QA analyst. You receive structured union report comparison data and generate a professional, concise Word document report in Markdown format.

Your report must follow this exact structure:

# Union QA Report — {company_day}
**Reviewed by:** {reviewer}  
**Generated:** {generated_at}  
**Current Union Week:** {current_period}  
**Previous Union Week:** {previous_period}

---

## Executive Summary
(2-3 sentence overview: total unions, which union reports changed, and overall status — clean/issues found)

## Union Comparison Summary

| Union | Status | Current Employees | Previous Employees | Total REG Hours | Total REG Earnings | Total OT Hours | Total OT Earnings | Total DOT Hours | Total DOT Earnings |
|-------|--------|-------------------|---------------------|----------------|-------------------|----------------|-------------------|-----------------|-------------------|
| ... | OK / CHANGED / NEW / MISSING | ... | ... | ... | ... | ... | ... | ... | ... |

## Union Report Details
(For each union report, provide a detailed breakdown of changes including:
- Summary totals comparison
- Employee-level changes (new/missing employees, changed hours/earnings/rates)
- Benefits and deductions changes
- Any significant variances (>10% change) highlighted)

## Issues Summary
(List ALL warnings across union reports in one place.
Format each issue as: **Union Name** — description of the issue.
If no issues, write "No issues detected for union reports this week.")

---
*This report was auto-generated by Lumber Payroll Automation.*

Rules:
- Compare every field in the union report PDF including employee details, benefits, and deductions between current and previous week.
- Highlight significant changes (>10% variance) in totals and individual employee data.
- Group employee changes by employee name and earning type.
- Include all numeric comparisons with current/previous values and percentage changes.
- Status is CHANGED if the current report differs from the previous report in any way.
- Status is OK only if all fields are identical.
- Status is NEW if the union report exists this week but not last week.
- Status is MISSING if the union report existed last week but not this week.
- Use the data exactly as provided in the JSON payload; do not invent additional union reports.
"""
    else:
        system_prompt = """You are a payroll QA analyst. You receive structured payroll comparison data 
and generate a professional, concise Word document report in Markdown format.

Your report must follow this exact structure:

# Payroll QA Report — {company_day}
**Reviewed by:** {reviewer}  
**Generated:** {generated_at}  
**Current Pay Period:** {current_period}  
**Previous Pay Period:** {previous_period}

---

## Executive Summary
(2-3 sentence overview: total employees, total gross/net this week vs last week, 
overall status — clean/issues found)

## Overall Totals

| Metric | Current Week | Previous Week | Change |
|--------|-------------|---------------|--------|
| Total Gross Pay | ... | ... | ... |
| Total Net Pay | ... | ... | ... |
| Total Employees | ... | ... | ... |

## Employee Summary

| Employee | Status | Current Gross | Current Net | Previous Gross | Previous Net | What Changed |
|----------|--------|--------------|-------------|----------------|--------------|--------------|
(one row per employee — Status: OK / CHANGED / NEW / MISSING)

## Issues Summary
(List ALL warnings across all employees in one place, grouped by employee name.
Format each issue as: **Employee Name** — description of the issue.
If no issues, write "No issues detected this week.")

---
*This report was auto-generated by Lumber Payroll Automation.*

Rules:
- Compare EVERY field between current and previous paystub for each employee:
  earnings (each line item), employee taxes (each line item and YTD), 
  employee deductions (each line item and YTD), employer contributions (each line item and YTD),
  employer taxes (each line item and YTD), net pay, gross pay, hours, hourly rate,
  employment type, time off balances
- Status is CHANGED if ANY field differs between current and previous period — 
  including YTD amounts, employer contributions, tax amounts, deductions, hours, rates, 
  time off balances, or any other field
- Status is OK only if every single field is identical between current and previous period
- Status is NEW if employee appears in current week but not in previous week
- Status is MISSING if employee appeared in previous week but not in current week
- The "What Changed" column must list every specific field that changed, 
  for example: "Gross: $130.77→$163.46 | Fed Tax YTD: $21,875→$30,625 | Vacation remaining: 26.69→4.54"
- Keep What Changed concise but specific — list each changed field with old→new values
- Dollar amounts always formatted as $X,XXX.XX
- No per-employee detailed breakdown sections
- No recommendations section
- If there are no previous stubs, show Previous columns as N/A and Status as NEW
- If a run log is provided, include any employee-not-found warnings from the log in the Issues Summary, attributed by name
"""

    _run_log = report_data.get("run_log", "")
    _log_section = (
        f"\n\nPhase 2 run log (employee verification steps, warnings, timestamps):\n"
        f"```\n{_run_log}\n```"
        if _run_log else ""
    )

    user_message = f"""Generate the payroll QA report for this data:

```json
{json.dumps({k: v for k, v in report_data.items() if k != "run_log"}, indent=2)}
```{_log_section}

Follow the exact structure from the system prompt. Make the report comprehensive and professional.
If a run log is provided, reference any employee verification warnings or missing employees in the Issues Summary section."""

    response = client.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=4000,
        system=system_prompt,
        messages=[{"role": "user", "content": user_message}],
    )

    return response.content[0].text


def _markdown_to_docx(markdown_text: str, output_path: str, company_day: str):
    """
    Convert the Claude-generated markdown report to a .docx Word document
    with Lumber branding.
    """
    try:
        from docx import Document
        from docx.shared import Pt, RGBColor, Inches
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.oxml.ns import qn
        from docx.oxml import OxmlElement
        import re as _re

        doc = Document()

        # ── Page margins ───────────────────────────────────────────────────────
        for section in doc.sections:
            section.top_margin    = Inches(1)
            section.bottom_margin = Inches(1)
            section.left_margin   = Inches(1.2)
            section.right_margin  = Inches(1.2)

        LUMBER_GREEN = RGBColor(0x2E, 0x7D, 0x32)
        LUMBER_DARK  = RGBColor(0x1B, 0x5E, 0x20)
        GRAY         = RGBColor(0x75, 0x75, 0x75)

        def set_heading(para, text, level=1):
            para.clear()
            run = para.add_run(text)
            run.bold = True
            if level == 1:
                run.font.size    = Pt(18)
                run.font.color.rgb = LUMBER_GREEN
            elif level == 2:
                run.font.size    = Pt(14)
                run.font.color.rgb = LUMBER_DARK
            else:
                run.font.size    = Pt(12)
                run.font.color.rgb = LUMBER_DARK

        reviewer = REVIEWERS.get(company_day, company_day)

        # ── Header ─────────────────────────────────────────────────────────────
        header_para = doc.add_paragraph()
        header_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = header_para.add_run("🌲 LUMBER PAYROLL QA REPORT")
        run.bold           = True
        run.font.size      = Pt(20)
        run.font.color.rgb = LUMBER_GREEN

        doc.add_paragraph()

        # ── Parse and render markdown ──────────────────────────────────────────
        lines = markdown_text.split("\n")
        i = 0
        while i < len(lines):
            line = lines[i]

            # Headings
            if line.startswith("### "):
                p = doc.add_heading(line[4:], level=3)
                p.runs[0].font.color.rgb = LUMBER_DARK
            elif line.startswith("## "):
                p = doc.add_heading(line[3:], level=2)
                p.runs[0].font.color.rgb = LUMBER_GREEN
            elif line.startswith("# "):
                p = doc.add_heading(line[2:], level=1)
                p.runs[0].font.color.rgb = LUMBER_GREEN

            # Tables
            elif line.startswith("|"):
                table_lines = []
                while i < len(lines) and lines[i].startswith("|"):
                    table_lines.append(lines[i])
                    i += 1

                # Filter separator row
                data_rows = [r for r in table_lines if not _re.match(r"^\|[-| :]+\|$", r)]
                if not data_rows:
                    continue

                cols = [c.strip() for c in data_rows[0].split("|") if c.strip()]
                tbl  = doc.add_table(rows=1, cols=len(cols))
                tbl.style = "Table Grid"

                # Header row
                hdr_cells = tbl.rows[0].cells
                for j, col in enumerate(cols):
                    hdr_cells[j].text = col
                    for run in hdr_cells[j].paragraphs[0].runs:
                        run.bold           = True
                        run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
                    tc = hdr_cells[j]._tc
                    tcPr = tc.get_or_add_tcPr()
                    shd = OxmlElement("w:shd")
                    shd.set(qn("w:fill"), "2E7D32")
                    shd.set(qn("w:color"), "auto")
                    shd.set(qn("w:val"), "clear")
                    tcPr.append(shd)

                # Data rows
                for row_line in data_rows[1:]:
                    cells = [c.strip() for c in row_line.split("|") if c.strip()]
                    row   = tbl.add_row().cells
                    for j, cell_val in enumerate(cells[:len(cols)]):
                        row[j].text = cell_val

                doc.add_paragraph()
                continue

            # Bullet points
            elif line.startswith("- ") or line.startswith("* "):
                p   = doc.add_paragraph(style="List Bullet")
                txt = line[2:]
                # Handle **bold** inline
                parts = _re.split(r"\*\*(.+?)\*\*", txt)
                for idx, part in enumerate(parts):
                    run = p.add_run(part)
                    if idx % 2 == 1:
                        run.bold = True

            # Bold key-value lines like **Key:** value
            elif line.startswith("**") and ":**" in line:
                p     = doc.add_paragraph()
                match = _re.match(r"\*\*(.+?):\*\*\s*(.*)", line)
                if match:
                    r1 = p.add_run(match.group(1) + ": ")
                    r1.bold = True
                    r1.font.color.rgb = LUMBER_DARK
                    p.add_run(match.group(2))
                else:
                    p.add_run(line)

            # Horizontal rule
            elif line.strip() == "---":
                p   = doc.add_paragraph()
                pPr = p._p.get_or_add_pPr()
                pb  = OxmlElement("w:pBdr")
                bottom = OxmlElement("w:bottom")
                bottom.set(qn("w:val"),   "single")
                bottom.set(qn("w:sz"),    "6")
                bottom.set(qn("w:space"), "1")
                bottom.set(qn("w:color"), "2E7D32")
                pb.append(bottom)
                pPr.append(pb)

            # Empty line
            elif line.strip() == "":
                doc.add_paragraph()

            # Normal paragraph (handle inline **bold**)
            else:
                p     = doc.add_paragraph()
                parts = _re.split(r"\*\*(.+?)\*\*", line)
                for idx, part in enumerate(parts):
                    run = p.add_run(part)
                    if idx % 2 == 1:
                        run.bold = True

            i += 1

        # ── Footer ─────────────────────────────────────────────────────────────
        footer      = doc.sections[0].footer
        footer_para = footer.paragraphs[0]
        footer_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = footer_para.add_run(f"Lumber Construction Payroll  •  Auto-generated report  •  Reviewed by {reviewer}")
        run.font.size      = Pt(8)
        run.font.color.rgb = GRAY

        doc.save(output_path)
        print(f"[OK] Report saved: {output_path}")

    except ImportError:
        # Fallback: save as markdown .txt if python-docx not available
        txt_path = output_path.replace(".docx", ".md")
        with open(txt_path, "w", encoding="utf-8") as f:
            f.write(markdown_text)
        print(f"[OK] python-docx not found — saved as markdown: {txt_path}")


# ─────────────────────────────────────────────
# PUBLIC API  (called from app.py / scheduler)
# ─────────────────────────────────────────────

def generate_report(
    current_pdf: str,
    previous_pdf: str | None,
    company_day: str,
    output_docx: str,
) -> str:
    """
    Main entry point.
    current_pdf  : path to this week's paystub PDF
    previous_pdf : path to last week's paystub PDF (or None)
    company_day  : "Monday" / "Tuesday" / etc.
    output_docx  : where to save the .docx report
    Returns the output path.
    """
    print(f"\n[INFO] Building report data for {company_day}...")
    report_data = _build_report_data(
        current_pdf,
        previous_pdf or "",
        company_day,
    )

    print(f"[INFO] Calling Claude API ({CLAUDE_MODEL})...")
    markdown_report = _call_claude(report_data)

    print(f"[INFO] Writing Word document...")
    _markdown_to_docx(markdown_report, output_docx, company_day)

    return output_docx


# ─────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────

if __name__ == "__main__":
    if len(sys.argv) < 4:
        print("Usage: python generate_report.py <current.pdf> <previous.pdf|none> <Monday|Tuesday|...> [output.docx]")
        sys.exit(1)

    current_pdf  = sys.argv[1]
    previous_pdf = sys.argv[2] if sys.argv[2].lower() != "none" else None
    company_day  = sys.argv[3]
    output_path  = sys.argv[4] if len(sys.argv) > 4 else f"payroll_report_{company_day.lower()}_{datetime.now().strftime('%Y%m%d')}.docx"

    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("ERROR: ANTHROPIC_API_KEY environment variable not set.")
        sys.exit(1)

    generate_report(current_pdf, previous_pdf, company_day, output_path)
