# """
# Paystub PDF Validator & Comparator
# ====================================
# Extracts and validates two paystub PDFs, then compares every section.

# Install dependencies:
#     pip install pdfplumber pandas
# """

# import re
# import sys
# import pdfplumber
# import pandas as pd
# from dataclasses import dataclass, field
# from typing import Optional


# # ─────────────────────────────────────────────
# # DATA MODEL
# # ─────────────────────────────────────────────

# @dataclass
# class EarningsLine:
#     description: str
#     taxable: str
#     hours: Optional[float]
#     hourly_rate: Optional[float]
#     amount: float


# @dataclass
# class TaxLine:
#     description: str
#     period_amount: float
#     ytd_amount: float


# @dataclass
# class Paystub:
#     # Header
#     pay_period_start: str = ""
#     pay_period_end: str = ""
#     pay_day: str = ""
#     net_pay: float = 0.0

#     # Employee
#     employee_name: str = ""
#     employee_id: str = ""
#     employment_type: str = ""
#     employee_address: str = ""

#     # Company
#     company_name: str = ""

#     # Earnings
#     earnings: list[EarningsLine] = field(default_factory=list)
#     total_hours: float = 0.0
#     gross_pay: float = 0.0

#     # Taxes & Deductions
#     employee_taxes: list[TaxLine] = field(default_factory=list)
#     total_employee_taxes_period: float = 0.0
#     total_employee_taxes_ytd: float = 0.0

#     employee_deductions: list[TaxLine] = field(default_factory=list)
#     employer_contributions: list[TaxLine] = field(default_factory=list)

#     employer_taxes: list[TaxLine] = field(default_factory=list)
#     total_employer_taxes_period: float = 0.0

#     # Summary
#     summary_gross: float = 0.0
#     summary_reimbursements: float = 0.0
#     summary_taxes: float = 0.0
#     summary_deductions: float = 0.0
#     summary_net_pay: float = 0.0


# # ─────────────────────────────────────────────
# # PDF TEXT EXTRACTION
# # ─────────────────────────────────────────────

# def extract_pages(pdf_path: str) -> list[str]:
#     """Extract text from each page of a PDF separately."""
#     pages = []
#     with pdfplumber.open(pdf_path) as pdf:
#         for page in pdf.pages:
#             text = page.extract_text()
#             if text and text.strip():
#                 pages.append(text)
#     return pages


# # ─────────────────────────────────────────────
# # PARSING HELPERS
# # ─────────────────────────────────────────────

# def parse_money(val: str) -> float:
#     """Convert '$1,234.56' or '1234.56' to float."""
#     return float(val.replace("$", "").replace(",", "").strip())


# def find_value(pattern: str, text: str, group: int = 1, default: str = "") -> str:
#     """Return first regex match or default."""
#     m = re.search(pattern, text)
#     return m.group(group).strip() if m else default


# # ─────────────────────────────────────────────
# # SECTION PARSERS
# # ─────────────────────────────────────────────

# def parse_header(text: str, stub: Paystub):
#     # Pay Period: search for the date range pattern directly in the text.
#     # The header is a multi-column layout so "Pay Period" label and its value
#     # may not be on adjacent lines — match the pattern itself instead.
#     # Handles: "Mar 13 - Mar 19, 2026", "Apr 02 - Apr 08, 2026", etc.
#     m = re.search(
#         r"([A-Za-z]+\s+\d{1,2})\s*[-–]\s*([A-Za-z]+\s+\d{1,2},\s*\d{4})",
#         text
#     )
#     if m:
#         stub.pay_period_start = m.group(1).strip()
#         stub.pay_period_end = m.group(2).strip()

#     # Pay Day: search for MM/DD/YYYY pattern directly — label may not be adjacent.
#     stub.pay_day = find_value(r"\b(\d{2}/\d{2}/\d{4})\b", text)

#     net = find_value(r"Net Pay\s+\$?([\d,]+\.\d{2})", text)
#     stub.net_pay = parse_money(net) if net else 0.0


# def parse_employee(text: str, stub: Paystub):
#     stub.employee_name = find_value(r"Employee\s+([A-Za-z]+,\s*[A-Za-z]+)", text)
#     stub.employee_id = find_value(r"Employee ID\s+(\d+)", text)
#     stub.employment_type = find_value(r"Employment Type\s+(\w+)", text)
#     stub.company_name = find_value(r"Company\s+(.+)", text)


# def parse_earnings(text: str, stub: Paystub):
#     """
#     Parse lines like:
#       REG - Compensation Project Yes 50.00 31.00 $1,550.00
#       OT - Compensation Project Yes 14.00 46.50 $651.00
#     Also handles salaried lump-sum lines (no hours/rate):
#       Salaried Yes $19,230.77
#       REG Yes $0.00
#     And travel lines without hours/rate:
#       Project: ... Yes $300.00
#     """
#     # Standard earnings lines: description, taxable, hours, rate, amount
#     pattern = re.compile(
#         r"(REG|OT|DOT)\s*-\s*(.+?)\s+(Yes|No)\s+([\d.]+)\s+([\d.]+)\s+\$([\d,]+\.\d{2})"
#     )
#     for m in pattern.finditer(text):
#         stub.earnings.append(EarningsLine(
#             description=f"{m.group(1)} - {m.group(2).strip()}",
#             taxable=m.group(3),
#             hours=float(m.group(4)),
#             hourly_rate=float(m.group(5)),
#             amount=parse_money(m.group(6)),
#         ))

#     # Salaried / lump-sum lines: "Salaried Yes $19,230.77" or "REG Yes $0.00"
#     # (no dash+project, no hours, no rate — must not already be captured above)
#     salaried_pattern = re.compile(
#         r"^(Salaried|REG)\s+(Yes|No)\s+\$([\d,]+\.\d{2})",
#         re.MULTILINE,
#     )
#     for m in salaried_pattern.finditer(text):
#         amt = parse_money(m.group(3))
#         if amt == 0.0:
#             continue  # skip zero-value placeholder lines (payroll system artifact)
#         stub.earnings.append(EarningsLine(
#             description=m.group(1).strip(),
#             taxable=m.group(2),
#             hours=None,
#             hourly_rate=None,
#             amount=amt,
#         ))

#     # Travel / mileage lines (no hours/rate columns)
#     travel_pattern = re.compile(
#         r"(Project:.+?)\s+(Yes|No)\s+\$([\d,]+\.\d{2})"
#     )
#     for m in travel_pattern.finditer(text):
#         stub.earnings.append(EarningsLine(
#             description=m.group(1).strip(),
#             taxable=m.group(2),
#             hours=None,
#             hourly_rate=None,
#             amount=parse_money(m.group(3)),
#         ))

#     # Totals
#     total_m = re.search(r"^Total\s+([\d.]+)\s+\$([\d,]+\.\d{2})", text, re.MULTILINE)
#     if total_m:
#         stub.total_hours = float(total_m.group(1))
#         stub.gross_pay = parse_money(total_m.group(2))


# def parse_tax_section(text: str, section_header: str) -> list[TaxLine]:
#     """
#     Parse a tax/deduction block into a list of TaxLines.
#     Looks for lines after the given header until 'Total'.
#     """
#     lines = []
#     in_section = False
#     for line in text.splitlines():
#         line = line.strip()
#         if section_header in line:
#             in_section = True
#             continue
#         if in_section:
#             if line.startswith("Total"):
#                 break
#             # Match: Description $period $ytd
#             m = re.match(r"(.+?)\s+\$([\d,]+\.\d{2})\s+\$([\d,]+\.\d{2})", line)
#             if m:
#                 lines.append(TaxLine(
#                     description=m.group(1).strip(),
#                     period_amount=parse_money(m.group(2)),
#                     ytd_amount=parse_money(m.group(3)),
#                 ))
#     return lines


# def parse_taxes(text: str, stub: Paystub):
#     stub.employee_taxes        = parse_tax_section(text, "Employee Taxes Withheld")
#     stub.employee_deductions   = parse_tax_section(text, "Employee Deductions")
#     stub.employer_contributions = parse_tax_section(text, "Employer Contributions")
#     stub.employer_taxes        = parse_tax_section(text, "Employer Taxes Paid")

#     # Totals from Employee Taxes block
#     emp_totals = re.findall(
#         r"(?:Employee Taxes Withheld.*?Total|Total\s+\$([\d,]+\.\d{2})\s+\$([\d,]+\.\d{2}))",
#         text, re.DOTALL
#     )
#     # Simpler: find Total lines near the tax sections
#     total_matches = re.findall(r"^Total\s+\$([\d,]+\.\d{2})\s+\$([\d,]+\.\d{2})", text, re.MULTILINE)
#     if len(total_matches) >= 1:
#         stub.total_employee_taxes_period = parse_money(total_matches[0][0])
#         stub.total_employee_taxes_ytd = parse_money(total_matches[0][1])
#     if len(total_matches) >= 3:  # Earnings Total, EmpTax Total, EmprTax Total
#         stub.total_employer_taxes_period = parse_money(total_matches[2][0])


# def parse_summary(text: str, stub: Paystub):
#     fields = {
#         "summary_gross":          r"Gross Earnings\s+\$([\d,]+\.\d{2})",
#         "summary_reimbursements": r"Reimbursements\s+\$([\d,]+\.\d{2})",
#         "summary_taxes":          r"Employee Taxes\s+\$([\d,]+\.\d{2})",
#         "summary_deductions":     r"Deductions\s+\$([\d,]+\.\d{2})",
#         "summary_net_pay":        r"Net Pay\s+\$([\d,]+\.\d{2})\s+\$([\d,]+\.\d{2})",
#     }
#     for attr, pattern in fields.items():
#         val = find_value(pattern, text)
#         if val:
#             setattr(stub, attr, parse_money(val))


# # ─────────────────────────────────────────────
# # MASTER PARSER
# # ─────────────────────────────────────────────

# def parse_paystub_from_text(text: str) -> Paystub:
#     stub = Paystub()
#     parse_header(text, stub)
#     parse_employee(text, stub)
#     parse_earnings(text, stub)
#     parse_taxes(text, stub)
#     parse_summary(text, stub)
#     return stub


# def parse_all_paystubs(pdf_path: str) -> list[Paystub]:
#     """Parse each page of a PDF into its own Paystub object."""
#     return [parse_paystub_from_text(page_text) for page_text in extract_pages(pdf_path)]


# # ─────────────────────────────────────────────
# # VALIDATION
# # ─────────────────────────────────────────────

# def validate_stub(stub: Paystub, label: str) -> list[str]:
#     """Internal consistency checks for a single paystub."""
#     warnings = []

#     # 1. Gross pay = sum of earnings lines
#     computed_gross = sum(e.amount for e in stub.earnings)
#     if abs(computed_gross - stub.gross_pay) > 0.01:
#         warnings.append(
#             f"[{label}] Gross pay mismatch: "
#             f"sum of earnings={computed_gross:.2f} vs stated={stub.gross_pay:.2f}"
#         )

#     # 2. Net pay = gross - taxes - deductions
#     computed_net = stub.gross_pay - stub.total_employee_taxes_period
#     if abs(computed_net - stub.net_pay) > 0.01:
#         warnings.append(
#             f"[{label}] Net pay mismatch: "
#             f"gross({stub.gross_pay:.2f}) - taxes({stub.total_employee_taxes_period:.2f}) "
#             f"= {computed_net:.2f} vs stated net={stub.net_pay:.2f}"
#         )

#     # 3. Summary gross matches earnings gross
#     if abs(stub.summary_gross - stub.gross_pay) > 0.01:
#         warnings.append(
#             f"[{label}] Summary gross ({stub.summary_gross:.2f}) "
#             f"!= earnings gross ({stub.gross_pay:.2f})"
#         )

#     # 4. Summary net matches header net pay
#     if abs(stub.summary_net_pay - stub.net_pay) > 0.01:
#         warnings.append(
#             f"[{label}] Summary net pay ({stub.summary_net_pay:.2f}) "
#             f"!= header net pay ({stub.net_pay:.2f})"
#         )

#     # 5. OT rate should be 1.5x regular rate
#     reg_rates = [e.hourly_rate for e in stub.earnings if e.description.startswith("REG") and e.hourly_rate]
#     ot_rates  = [e.hourly_rate for e in stub.earnings if e.description.startswith("OT")  and e.hourly_rate]
#     dot_rates = [e.hourly_rate for e in stub.earnings if e.description.startswith("DOT") and e.hourly_rate]
#     if reg_rates and ot_rates:
#         expected_ot = round(reg_rates[0] * 1.5, 2)
#         if abs(ot_rates[0] - expected_ot) > 0.01:
#             warnings.append(
#                 f"[{label}] OT rate {ot_rates[0]} != 1.5x REG rate "
#                 f"({reg_rates[0]} * 1.5 = {expected_ot})"
#             )
#     if reg_rates and dot_rates:
#         expected_dot = round(reg_rates[0] * 2.0, 2)
#         if abs(dot_rates[0] - expected_dot) > 0.01:
#             warnings.append(
#                 f"[{label}] DOT rate {dot_rates[0]} != 2x REG rate "
#                 f"({reg_rates[0]} * 2.0 = {expected_dot})"
#             )

#     # 6. Each earnings line: hours * rate = amount
#     for e in stub.earnings:
#         if e.hours is not None and e.hourly_rate is not None:
#             expected = round(e.hours * e.hourly_rate, 2)
#             if abs(expected - e.amount) > 0.01:
#                 warnings.append(
#                     f"[{label}] Earnings line '{e.description}': "
#                     f"{e.hours} hrs * ${e.hourly_rate} = ${expected:.2f} "
#                     f"but stated ${e.amount:.2f}"
#                 )

#     # 7. Total hours = sum of individual hours
#     #    Skip if no earnings line has individual hours (fully salaried employee —
#     #    total hours comes from the PDF Total row, not from per-line accumulation)
#     lines_with_hours = [e for e in stub.earnings if e.hours is not None]
#     if lines_with_hours:
#         computed_hours = sum(e.hours for e in lines_with_hours)
#         if abs(computed_hours - stub.total_hours) > 0.01:
#             warnings.append(
#                 f"[{label}] Total hours mismatch: "
#                 f"sum={computed_hours} vs stated={stub.total_hours}"
#             )

#     return warnings


# # ─────────────────────────────────────────────
# # COMPARISON
# # ─────────────────────────────────────────────

# THRESHOLD_PCT = 10.0   # % change threshold for warnings
# THRESHOLD_NET = 100.0  # $ net pay change threshold

# def compare_stubs(s1: Paystub, s2: Paystub) -> tuple[list[dict], list[str]]:
#     """
#     Returns:
#       differences: list of {field, val1, val2, change}
#       warnings:    list of warning strings
#     """
#     diffs = []
#     warns = []

#     def numeric_diff(label, v1, v2):
#         if abs(v1 - v2) > 0.001:
#             pct = ((v2 - v1) / v1 * 100) if v1 != 0 else float("inf")
#             diffs.append({"Field": label, "Paystub 1": v1, "Paystub 2": v2,
#                           "Change": f"{v2-v1:+.2f} ({pct:+.1f}%)"})
#             if abs(pct) > THRESHOLD_PCT:
#                 warns.append(f"'{label}' changed by {pct:+.1f}% ({v1} → {v2})")

#     def text_diff(label, v1, v2):
#         if v1 != v2:
#             diffs.append({"Field": label, "Paystub 1": v1, "Paystub 2": v2, "Change": "—"})

#     # Header & identity
#     text_diff("Employee Name",    s1.employee_name,    s2.employee_name)
#     text_diff("Employee ID",      s1.employee_id,      s2.employee_id)
#     text_diff("Pay Period Start", s1.pay_period_start, s2.pay_period_start)
#     text_diff("Pay Period End",   s1.pay_period_end,   s2.pay_period_end)
#     text_diff("Pay Day",          s1.pay_day,          s2.pay_day)
#     text_diff("Employment Type",  s1.employment_type,  s2.employment_type)

#     # Core financials
#     numeric_diff("Gross Pay",           s1.gross_pay,           s2.gross_pay)
#     numeric_diff("Total Employee Taxes",s1.total_employee_taxes_period, s2.total_employee_taxes_period)
#     numeric_diff("Net Pay",             s1.net_pay,             s2.net_pay)
#     numeric_diff("Total Hours",         s1.total_hours,         s2.total_hours)

#     # Net pay dollar threshold
#     if abs(s1.net_pay - s2.net_pay) > THRESHOLD_NET:
#         warns.append(
#             f"Net pay difference exceeds ${THRESHOLD_NET:.0f}: "
#             f"${s1.net_pay:.2f} vs ${s2.net_pay:.2f} "
#             f"(Δ ${s2.net_pay - s1.net_pay:+.2f})"
#         )

#     # Per-tax line comparison
#     tax_map1 = {t.description: t for t in s1.employee_taxes}
#     tax_map2 = {t.description: t for t in s2.employee_taxes}
#     all_taxes = sorted(set(tax_map1) | set(tax_map2))
#     for desc in all_taxes:
#         if desc in tax_map1 and desc in tax_map2:
#             numeric_diff(f"Tax: {desc}", tax_map1[desc].period_amount, tax_map2[desc].period_amount)
#         elif desc in tax_map1:
#             diffs.append({"Field": f"Tax: {desc}", "Paystub 1": tax_map1[desc].period_amount,
#                           "Paystub 2": "MISSING", "Change": "—"})
#             warns.append(f"Tax line '{desc}' present in Paystub 1 but missing in Paystub 2")
#         else:
#             diffs.append({"Field": f"Tax: {desc}", "Paystub 1": "MISSING",
#                           "Paystub 2": tax_map2[desc].period_amount, "Change": "—"})
#             warns.append(f"Tax line '{desc}' present in Paystub 2 but missing in Paystub 1")

#     # Earnings code comparison
#     def earnings_key(e): return e.description
#     earn_map1 = {earnings_key(e): e for e in s1.earnings}
#     earn_map2 = {earnings_key(e): e for e in s2.earnings}
#     all_earn  = sorted(set(earn_map1) | set(earn_map2))
#     for desc in all_earn:
#         if desc in earn_map1 and desc in earn_map2:
#             numeric_diff(f"Earnings: {desc}", earn_map1[desc].amount, earn_map2[desc].amount)
#         elif desc in earn_map1:
#             diffs.append({"Field": f"Earnings: {desc}", "Paystub 1": earn_map1[desc].amount,
#                           "Paystub 2": "MISSING", "Change": "—"})
#             warns.append(f"Earnings code '{desc}' in Paystub 1 not found in Paystub 2")
#         else:
#             diffs.append({"Field": f"Earnings: {desc}", "Paystub 1": "MISSING",
#                           "Paystub 2": earn_map2[desc].amount, "Change": "—"})
#             warns.append(f"Earnings code '{desc}' in Paystub 2 not found in Paystub 1")

#     return diffs, warns


# # ─────────────────────────────────────────────
# # REPORT PRINTER
# # ─────────────────────────────────────────────

# def print_stub_summary(stub: Paystub, label: str):
#     print(f"\n{'='*60}")
#     print(f"  {label}")
#     print(f"{'='*60}")
#     print(f"  Employee    : {stub.employee_name} (ID: {stub.employee_id})")
#     print(f"  Pay Period  : {stub.pay_period_start} – {stub.pay_period_end}")
#     print(f"  Pay Day     : {stub.pay_day}")
#     print(f"  Gross Pay   : ${stub.gross_pay:,.2f}")
#     print(f"  Total Taxes : ${stub.total_employee_taxes_period:,.2f}")
#     print(f"  Net Pay     : ${stub.net_pay:,.2f}")
#     print(f"\n  Earnings:")
#     for e in stub.earnings:
#         hrs = f"{e.hours} hrs @ ${e.hourly_rate}" if e.hours else "mileage/travel"
#         print(f"    {e.description:<50} {hrs:<25} ${e.amount:>10,.2f}")
#     print(f"\n  Employee Taxes:")
#     for t in stub.employee_taxes:
#         print(f"    {t.description:<45} ${t.period_amount:>10,.2f}  (YTD: ${t.ytd_amount:,.2f})")


# def print_report(pdf1: str, pdf2: str):
#     print("\n🔍 Parsing paystubs...")
#     stubs1 = parse_all_paystubs(pdf1)
#     stubs2 = parse_all_paystubs(pdf2)

#     # Index each PDF's stubs by employee ID for matching
#     map1 = {s.employee_id: s for s in stubs1 if s.employee_id}
#     map2 = {s.employee_id: s for s in stubs2 if s.employee_id}

#     all_ids = sorted(set(map1) | set(map2))

#     if not all_ids:
#         print("  ERROR: Could not parse any employee IDs from the PDFs.")
#         return

#     all_val_warns = []
#     all_diffs = []
#     all_cmp_warns = []

#     for emp_id in all_ids:
#         s1 = map1.get(emp_id)
#         s2 = map2.get(emp_id)

#         if s1 is None:
#             print(f"\n  ⚠️  Employee ID {emp_id} found in PDF 2 but not PDF 1.")
#             continue
#         if s2 is None:
#             print(f"\n  ⚠️  Employee ID {emp_id} found in PDF 1 but not PDF 2.")
#             continue

#         emp_label = f"{s1.employee_name} (ID: {emp_id})"
#         print(f"\n{'='*70}")
#         print(f"  EMPLOYEE: {emp_label}")
#         print(f"{'='*70}")

#         print_stub_summary(s1, f"PDF 1 — {s1.pay_period_start} – {s1.pay_period_end}")
#         print_stub_summary(s2, f"PDF 2 — {s2.pay_period_start} – {s2.pay_period_end}")

#         val_warns = validate_stub(s1, f"PDF1/{emp_label}") + validate_stub(s2, f"PDF2/{emp_label}")
#         diffs, cmp_warns = compare_stubs(s1, s2)

#         # Differences table
#         print(f"\n  {'─'*58}")
#         print(f"  DIFFERENCES for {emp_label}")
#         print(f"  {'─'*58}")
#         if diffs:
#             df = pd.DataFrame(diffs)
#             print(df.to_string(index=False))
#         else:
#             print("  No differences detected.")

#         # Warnings
#         emp_warns = val_warns + cmp_warns
#         print(f"\n  ⚠️  WARNINGS for {emp_label}")
#         if emp_warns:
#             for i, w in enumerate(emp_warns, 1):
#                 print(f"    {i}. {w}")
#         else:
#             print("    No warnings.")

#         all_val_warns.extend(val_warns)
#         all_diffs.extend(diffs)
#         all_cmp_warns.extend(cmp_warns)

#     # Overall summary
#     total_warns = len(all_val_warns) + len(all_cmp_warns)
#     print(f"\n{'='*70}")
#     print(f"  SUMMARY: {len(all_ids)} employee(s) compared, "
#           f"{len(all_diffs)} difference(s), {total_warns} warning(s) total.")
#     print(f"{'='*70}\n")


# # ─────────────────────────────────────────────
# # ENTRY POINT
# # ─────────────────────────────────────────────

# if __name__ == "__main__":
#     if len(sys.argv) != 3:
#         print("Usage: python paystub_validator.py <paystub1.pdf> <paystub2.pdf>")
#         sys.exit(1)

#     print_report(sys.argv[1], sys.argv[2])


# """
# Paystub PDF Validator & Comparator
# ====================================
# Extracts and validates two paystub PDFs, then compares every section.

# Install dependencies:
#     pip install pdfplumber pandas
# """

# import re
# import sys
# import pdfplumber
# import pandas as pd
# from dataclasses import dataclass, field
# from typing import Optional


# # ─────────────────────────────────────────────
# # DATA MODEL
# # ─────────────────────────────────────────────

# @dataclass
# class EarningsLine:
#     description: str
#     taxable: str
#     hours: Optional[float]
#     hourly_rate: Optional[float]
#     amount: float


# @dataclass
# class TaxLine:
#     description: str
#     period_amount: float
#     ytd_amount: float


# @dataclass
# class Paystub:
#     # Header
#     pay_period_start: str = ""
#     pay_period_end: str = ""
#     pay_day: str = ""
#     net_pay: float = 0.0

#     # Employee
#     employee_name: str = ""
#     employee_id: str = ""
#     employment_type: str = ""
#     employee_address: str = ""

#     # Company
#     company_name: str = ""

#     # Earnings
#     earnings: list[EarningsLine] = field(default_factory=list)
#     total_hours: float = 0.0
#     gross_pay: float = 0.0

#     # Taxes & Deductions
#     employee_taxes: list[TaxLine] = field(default_factory=list)
#     total_employee_taxes_period: float = 0.0
#     total_employee_taxes_ytd: float = 0.0

#     employee_deductions: list[TaxLine] = field(default_factory=list)
#     employer_contributions: list[TaxLine] = field(default_factory=list)

#     employer_taxes: list[TaxLine] = field(default_factory=list)
#     total_employer_taxes_period: float = 0.0

#     # Summary
#     summary_gross: float = 0.0
#     summary_reimbursements: float = 0.0
#     summary_taxes: float = 0.0
#     summary_deductions: float = 0.0
#     summary_net_pay: float = 0.0


# # ─────────────────────────────────────────────
# # PDF TEXT EXTRACTION
# # ─────────────────────────────────────────────

# def extract_pages(pdf_path: str) -> list[str]:
#     pages = []
#     with pdfplumber.open(pdf_path) as pdf:
#         for page in pdf.pages:
#             text = page.extract_text()
#             if text and text.strip():
#                 pages.append(text)
#     return pages


# # ─────────────────────────────────────────────
# # PARSING HELPERS
# # ─────────────────────────────────────────────

# def parse_money(val: str) -> float:
#     return float(val.replace("$", "").replace(",", "").strip())


# def find_value(pattern: str, text: str, group: int = 1, default: str = "") -> str:
#     m = re.search(pattern, text)
#     return m.group(group).strip() if m else default


# # ─────────────────────────────────────────────
# # SECTION PARSERS
# # ─────────────────────────────────────────────

# def parse_header(text: str, stub: Paystub):
#     m = re.search(
#         r"([A-Za-z]+\s+\d{1,2})\s*[-–]\s*([A-Za-z]+\s+\d{1,2},\s*\d{4})",
#         text
#     )
#     if m:
#         stub.pay_period_start = m.group(1).strip()
#         stub.pay_period_end   = m.group(2).strip()

#     stub.pay_day = find_value(r"\b(\d{2}/\d{2}/\d{4})\b", text)

#     net = find_value(r"Net Pay\s+\$?([\d,]+\.\d{2})", text)
#     stub.net_pay = parse_money(net) if net else 0.0


# def parse_employee(text: str, stub: Paystub):
#     stub.employee_name    = find_value(r"Employee\s+([A-Za-z]+,\s*[A-Za-z]+)", text)
#     stub.employee_id      = find_value(r"Employee ID\s+(\d+)", text)
#     stub.employment_type  = find_value(r"Employment Type\s+(\w+)", text)
#     stub.company_name     = find_value(r"Company\s+(.+)", text)


# def parse_earnings(text: str, stub: Paystub):
#     pattern = re.compile(
#         r"(REG|OT|DOT)\s*-\s*(.+?)\s+(Yes|No)\s+([\d.]+)\s+([\d.]+)\s+\$([\d,]+\.\d{2})"
#     )
#     for m in pattern.finditer(text):
#         stub.earnings.append(EarningsLine(
#             description=f"{m.group(1)} - {m.group(2).strip()}",
#             taxable=m.group(3),
#             hours=float(m.group(4)),
#             hourly_rate=float(m.group(5)),
#             amount=parse_money(m.group(6)),
#         ))

#     salaried_pattern = re.compile(
#         r"^(Salaried|REG)\s+(Yes|No)\s+\$([\d,]+\.\d{2})",
#         re.MULTILINE,
#     )
#     for m in salaried_pattern.finditer(text):
#         amt = parse_money(m.group(3))
#         if amt == 0.0:
#             continue
#         stub.earnings.append(EarningsLine(
#             description=m.group(1).strip(),
#             taxable=m.group(2),
#             hours=None,
#             hourly_rate=None,
#             amount=amt,
#         ))

#     travel_pattern = re.compile(
#         r"(Project:.+?)\s+(Yes|No)\s+\$([\d,]+\.\d{2})"
#     )
#     for m in travel_pattern.finditer(text):
#         stub.earnings.append(EarningsLine(
#             description=m.group(1).strip(),
#             taxable=m.group(2),
#             hours=None,
#             hourly_rate=None,
#             amount=parse_money(m.group(3)),
#         ))

#     total_m = re.search(r"^Total\s+([\d.]+)\s+\$([\d,]+\.\d{2})", text, re.MULTILINE)
#     if total_m:
#         stub.total_hours = float(total_m.group(1))
#         stub.gross_pay   = parse_money(total_m.group(2))


# def parse_tax_section(text: str, section_header: str) -> list[TaxLine]:
#     lines      = []
#     in_section = False
#     for line in text.splitlines():
#         line = line.strip()
#         if section_header in line:
#             in_section = True
#             continue
#         if in_section:
#             if line.startswith("Total"):
#                 break
#             m = re.match(r"(.+?)\s+\$([\d,]+\.\d{2})\s+\$([\d,]+\.\d{2})", line)
#             if m:
#                 lines.append(TaxLine(
#                     description=m.group(1).strip(),
#                     period_amount=parse_money(m.group(2)),
#                     ytd_amount=parse_money(m.group(3)),
#                 ))
#     return lines


# def parse_taxes(text: str, stub: Paystub):
#     stub.employee_taxes         = parse_tax_section(text, "Employee Taxes Withheld")
#     stub.employee_deductions    = parse_tax_section(text, "Employee Deductions")
#     stub.employer_contributions = parse_tax_section(text, "Employer Contributions")
#     stub.employer_taxes         = parse_tax_section(text, "Employer Taxes Paid")

#     total_matches = re.findall(r"^Total\s+\$([\d,]+\.\d{2})\s+\$([\d,]+\.\d{2})", text, re.MULTILINE)
#     if len(total_matches) >= 1:
#         stub.total_employee_taxes_period = parse_money(total_matches[0][0])
#         stub.total_employee_taxes_ytd    = parse_money(total_matches[0][1])
#     if len(total_matches) >= 3:
#         stub.total_employer_taxes_period = parse_money(total_matches[2][0])


# def parse_summary(text: str, stub: Paystub):
#     fields = {
#         "summary_gross":          r"Gross Earnings\s+\$([\d,]+\.\d{2})",
#         "summary_reimbursements": r"Reimbursements\s+\$([\d,]+\.\d{2})",
#         "summary_taxes":          r"Employee Taxes\s+\$([\d,]+\.\d{2})",
#         "summary_deductions":     r"Deductions\s+\$([\d,]+\.\d{2})",
#         "summary_net_pay":        r"Net Pay\s+\$([\d,]+\.\d{2})\s+\$([\d,]+\.\d{2})",
#     }
#     for attr, pattern in fields.items():
#         val = find_value(pattern, text)
#         if val:
#             setattr(stub, attr, parse_money(val))


# # ─────────────────────────────────────────────
# # MASTER PARSER
# # ─────────────────────────────────────────────

# def parse_paystub_from_text(text: str) -> Paystub:
#     stub = Paystub()
#     parse_header(text, stub)
#     parse_employee(text, stub)
#     parse_earnings(text, stub)
#     parse_taxes(text, stub)
#     parse_summary(text, stub)
#     return stub


# def parse_all_paystubs(pdf_path: str) -> list[Paystub]:
#     return [parse_paystub_from_text(page_text) for page_text in extract_pages(pdf_path)]


# # ─────────────────────────────────────────────
# # VALIDATION  (single paystub checks)
# # ─────────────────────────────────────────────

# def validate_stub(stub: Paystub, label: str) -> list[str]:
#     warnings = []

#     # 1. Missing employee ID
#     if not stub.employee_id:
#         warnings.append(f"[{label}] Employee ID is missing — stub may not match correctly.")

#     # 2. Zero gross pay
#     if stub.gross_pay == 0.0:
#         warnings.append(f"[{label}] Gross pay is $0.00 — employee may not have been paid.")

#     # 3. Negative values in earnings
#     for e in stub.earnings:
#         if e.amount < 0:
#             warnings.append(f"[{label}] Negative earnings amount for '{e.description}': ${e.amount:.2f}")

#     # 4. Negative values in taxes
#     for t in stub.employee_taxes:
#         if t.period_amount < 0:
#             warnings.append(f"[{label}] Negative tax amount for '{t.description}': ${t.period_amount:.2f}")

#     # 5. Negative values in deductions
#     for d in stub.employee_deductions:
#         if d.period_amount < 0:
#             warnings.append(f"[{label}] Negative deduction for '{d.description}': ${d.period_amount:.2f}")

#     # 6. YTD < period amount (impossible — YTD always >= period)
#     for t in stub.employee_taxes:
#         if t.ytd_amount < t.period_amount - 0.01:
#             warnings.append(
#                 f"[{label}] YTD ({t.ytd_amount:.2f}) < period ({t.period_amount:.2f}) "
#                 f"for tax '{t.description}' — data error."
#             )
#     for d in stub.employee_deductions:
#         if d.ytd_amount < d.period_amount - 0.01:
#             warnings.append(
#                 f"[{label}] YTD ({d.ytd_amount:.2f}) < period ({d.period_amount:.2f}) "
#                 f"for deduction '{d.description}' — data error."
#             )

#     # 7. OT rate = 1.5x REG, DOT rate = 2x REG
#     reg_rates = [e.hourly_rate for e in stub.earnings if e.description.startswith("REG") and e.hourly_rate]
#     ot_rates  = [e.hourly_rate for e in stub.earnings if e.description.startswith("OT")  and e.hourly_rate]
#     dot_rates = [e.hourly_rate for e in stub.earnings if e.description.startswith("DOT") and e.hourly_rate]
#     if reg_rates and ot_rates:
#         expected_ot = round(reg_rates[0] * 1.5, 2)
#         if abs(ot_rates[0] - expected_ot) > 0.01:
#             warnings.append(
#                 f"[{label}] OT rate ${ot_rates[0]} != 1.5x REG rate "
#                 f"(${reg_rates[0]} * 1.5 = ${expected_ot})"
#             )
#     if reg_rates and dot_rates:
#         expected_dot = round(reg_rates[0] * 2.0, 2)
#         if abs(dot_rates[0] - expected_dot) > 0.01:
#             warnings.append(
#                 f"[{label}] DOT rate ${dot_rates[0]} != 2x REG rate "
#                 f"(${reg_rates[0]} * 2.0 = ${expected_dot})"
#             )

#     # 8. REG hours > 40 should be OT
#     reg_hours = sum(e.hours for e in stub.earnings if e.description.startswith("REG") and e.hours)
#     if reg_hours > 40:
#         warnings.append(
#             f"[{label}] REG hours = {reg_hours} exceeds 40 — "
#             f"excess hours should likely be classified as OT."
#         )

#     # 9. Duplicate earnings codes
#     desc_counts: dict[str, int] = {}
#     for e in stub.earnings:
#         desc_counts[e.description] = desc_counts.get(e.description, 0) + 1
#     for desc, count in desc_counts.items():
#         if count > 1:
#             warnings.append(f"[{label}] Duplicate earnings line '{desc}' appears {count} times.")

#     # 10. Federal income tax rate sanity (1%-40% of gross)
#     fed_taxes = [t for t in stub.employee_taxes if "federal" in t.description.lower() and "income" in t.description.lower()]
#     if fed_taxes and stub.gross_pay > 0:
#         fed_rate = fed_taxes[0].period_amount / stub.gross_pay * 100
#         if fed_rate < 1.0:
#             warnings.append(
#                 f"[{label}] Federal income tax rate is very low: {fed_rate:.1f}% of gross — verify."
#             )
#         elif fed_rate > 40.0:
#             warnings.append(
#                 f"[{label}] Federal income tax rate is very high: {fed_rate:.1f}% of gross — verify."
#             )

#     return warnings

"""
Paystub PDF Validator & Comparator
====================================
Extracts and validates two paystub PDFs, then compares every section.

Install dependencies:
    pip install pdfplumber pandas
"""

import re
import sys
import pdfplumber
import pandas as pd
from dataclasses import dataclass, field
from typing import Optional


# ─────────────────────────────────────────────
# DATA MODEL
# ─────────────────────────────────────────────

@dataclass
class EarningsLine:
    description: str
    taxable: str
    hours: Optional[float]
    hourly_rate: Optional[float]
    amount: float


@dataclass
class TaxLine:
    description: str
    period_amount: float
    ytd_amount: float


@dataclass
class Paystub:
    # Header
    pay_period_start: str = ""
    pay_period_end: str = ""
    pay_day: str = ""
    net_pay: float = 0.0

    # Employee
    employee_name: str = ""
    employee_id: str = ""
    employment_type: str = ""
    employee_address: str = ""

    # Company
    company_name: str = ""

    # Earnings
    earnings: list[EarningsLine] = field(default_factory=list)
    total_hours: float = 0.0
    gross_pay: float = 0.0

    # Taxes & Deductions
    employee_taxes: list[TaxLine] = field(default_factory=list)
    total_employee_taxes_period: float = 0.0
    total_employee_taxes_ytd: float = 0.0

    employee_deductions: list[TaxLine] = field(default_factory=list)
    employer_contributions: list[TaxLine] = field(default_factory=list)

    employer_taxes: list[TaxLine] = field(default_factory=list)
    total_employer_taxes_period: float = 0.0

    # Summary
    summary_gross: float = 0.0
    summary_reimbursements: float = 0.0
    summary_taxes: float = 0.0
    summary_deductions: float = 0.0
    summary_net_pay: float = 0.0


# ─────────────────────────────────────────────
# PDF TEXT EXTRACTION
# ─────────────────────────────────────────────

def extract_pages(pdf_path: str) -> list[str]:
    pages = []
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            text = page.extract_text()
            if text and text.strip():
                pages.append(text)
    return pages


# ─────────────────────────────────────────────
# PARSING HELPERS
# ─────────────────────────────────────────────

def parse_money(val: str) -> float:
    return float(val.replace("$", "").replace(",", "").strip())


def find_value(pattern: str, text: str, group: int = 1, default: str = "") -> str:
    m = re.search(pattern, text)
    return m.group(group).strip() if m else default


# ─────────────────────────────────────────────
# SECTION PARSERS
# ─────────────────────────────────────────────

def parse_header(text: str, stub: Paystub):
    m = re.search(
        r"([A-Za-z]+\s+\d{1,2})\s*[-–]\s*([A-Za-z]+\s+\d{1,2},\s*\d{4})",
        text
    )
    if m:
        stub.pay_period_start = m.group(1).strip()
        stub.pay_period_end   = m.group(2).strip()

    stub.pay_day = find_value(r"\b(\d{2}/\d{2}/\d{4})\b", text)

    net = find_value(r"Net Pay\s+\$?([\d,]+\.\d{2})", text)
    stub.net_pay = parse_money(net) if net else 0.0


def parse_employee(text: str, stub: Paystub):
    stub.employee_name    = find_value(r"Employee\s+([A-Za-z]+,\s*[A-Za-z]+)", text)
    stub.employee_id      = find_value(r"Employee ID\s+(\d+)", text)
    stub.employment_type  = find_value(r"Employment Type\s+(\w+)", text)
    stub.company_name     = find_value(r"Company\s+(.+)", text)


def parse_earnings(text: str, stub: Paystub):
    pattern = re.compile(
        r"(REG|OT|DOT)\s*-\s*(.+?)\s+(Yes|No)\s+([\d.]+)\s+([\d.]+)\s+\$([\d,]+\.\d{2})"
    )
    for m in pattern.finditer(text):
        stub.earnings.append(EarningsLine(
            description=f"{m.group(1)} - {m.group(2).strip()}",
            taxable=m.group(3),
            hours=float(m.group(4)),
            hourly_rate=float(m.group(5)),
            amount=parse_money(m.group(6)),
        ))

    salaried_pattern = re.compile(
        r"^(Salaried|REG)\s+(Yes|No)\s+\$([\d,]+\.\d{2})",
        re.MULTILINE,
    )
    for m in salaried_pattern.finditer(text):
        amt = parse_money(m.group(3))
        if amt == 0.0:
            continue
        stub.earnings.append(EarningsLine(
            description=m.group(1).strip(),
            taxable=m.group(2),
            hours=None,
            hourly_rate=None,
            amount=amt,
        ))

    travel_pattern = re.compile(
        r"(Project:.+?)\s+(Yes|No)\s+\$([\d,]+\.\d{2})"
    )
    for m in travel_pattern.finditer(text):
        stub.earnings.append(EarningsLine(
            description=m.group(1).strip(),
            taxable=m.group(2),
            hours=None,
            hourly_rate=None,
            amount=parse_money(m.group(3)),
        ))

    total_m = re.search(r"^Total\s+([\d.]+)\s+\$([\d,]+\.\d{2})", text, re.MULTILINE)
    if total_m:
        stub.total_hours = float(total_m.group(1))
        stub.gross_pay   = parse_money(total_m.group(2))


def parse_tax_section(text: str, section_header: str) -> list[TaxLine]:
    lines      = []
    in_section = False
    for line in text.splitlines():
        line = line.strip()
        if section_header in line:
            in_section = True
            continue
        if in_section:
            if line.startswith("Total"):
                break
            m = re.match(r"(.+?)\s+\$([\d,]+\.\d{2})\s+\$([\d,]+\.\d{2})", line)
            if m:
                lines.append(TaxLine(
                    description=m.group(1).strip(),
                    period_amount=parse_money(m.group(2)),
                    ytd_amount=parse_money(m.group(3)),
                ))
    return lines


def parse_taxes(text: str, stub: Paystub):
    stub.employee_taxes         = parse_tax_section(text, "Employee Taxes Withheld")
    stub.employee_deductions    = parse_tax_section(text, "Employee Deductions")
    stub.employer_contributions = parse_tax_section(text, "Employer Contributions")
    stub.employer_taxes         = parse_tax_section(text, "Employer Taxes Paid")

    total_matches = re.findall(r"^Total\s+\$([\d,]+\.\d{2})\s+\$([\d,]+\.\d{2})", text, re.MULTILINE)
    if len(total_matches) >= 1:
        stub.total_employee_taxes_period = parse_money(total_matches[0][0])
        stub.total_employee_taxes_ytd    = parse_money(total_matches[0][1])
    if len(total_matches) >= 3:
        stub.total_employer_taxes_period = parse_money(total_matches[2][0])


def parse_summary(text: str, stub: Paystub):
    fields = {
        "summary_gross":          r"Gross Earnings\s+\$([\d,]+\.\d{2})",
        "summary_reimbursements": r"Reimbursements\s+\$([\d,]+\.\d{2})",
        "summary_taxes":          r"Employee Taxes\s+\$([\d,]+\.\d{2})",
        "summary_deductions":     r"Deductions\s+\$([\d,]+\.\d{2})",
        "summary_net_pay":        r"Net Pay\s+\$([\d,]+\.\d{2})\s+\$([\d,]+\.\d{2})",
    }
    for attr, pattern in fields.items():
        val = find_value(pattern, text)
        if val:
            setattr(stub, attr, parse_money(val))


# ─────────────────────────────────────────────
# MASTER PARSER
# ─────────────────────────────────────────────

def parse_paystub_from_text(text: str) -> Paystub:
    stub = Paystub()
    parse_header(text, stub)
    parse_employee(text, stub)
    parse_earnings(text, stub)
    parse_taxes(text, stub)
    parse_summary(text, stub)
    return stub


def parse_all_paystubs(pdf_path: str) -> list[Paystub]:
    return [parse_paystub_from_text(page_text) for page_text in extract_pages(pdf_path)]


# ─────────────────────────────────────────────
# VALIDATION  (single paystub checks)
# ─────────────────────────────────────────────

def validate_stub(stub: Paystub, label: str) -> list[str]:
    warnings = []

    # 1. Missing employee ID
    if not stub.employee_id:
        warnings.append(f"[{label}] Employee ID is missing — stub may not match correctly.")

    # 2. Zero gross pay
    if stub.gross_pay == 0.0:
        warnings.append(f"[{label}] Gross pay is $0.00 — employee may not have been paid.")

    # 3. Negative values in earnings
    for e in stub.earnings:
        if e.amount < 0:
            warnings.append(f"[{label}] Negative earnings amount for '{e.description}': ${e.amount:.2f}")

    # 4. Negative values in taxes
    for t in stub.employee_taxes:
        if t.period_amount < 0:
            warnings.append(f"[{label}] Negative tax amount for '{t.description}': ${t.period_amount:.2f}")

    # 5. Negative values in deductions
    for d in stub.employee_deductions:
        if d.period_amount < 0:
            warnings.append(f"[{label}] Negative deduction for '{d.description}': ${d.period_amount:.2f}")

    # 6. YTD < period amount (impossible — YTD always >= period)
    for t in stub.employee_taxes:
        if t.ytd_amount < t.period_amount - 0.01:
            warnings.append(
                f"[{label}] YTD ({t.ytd_amount:.2f}) < period ({t.period_amount:.2f}) "
                f"for tax '{t.description}' — data error."
            )
    for d in stub.employee_deductions:
        if d.ytd_amount < d.period_amount - 0.01:
            warnings.append(
                f"[{label}] YTD ({d.ytd_amount:.2f}) < period ({d.period_amount:.2f}) "
                f"for deduction '{d.description}' — data error."
            )

    # 7. OT rate = 1.5x REG, DOT rate = 2x REG
    reg_rates = [e.hourly_rate for e in stub.earnings if e.description.startswith("REG") and e.hourly_rate]
    ot_rates  = [e.hourly_rate for e in stub.earnings if e.description.startswith("OT")  and e.hourly_rate]
    dot_rates = [e.hourly_rate for e in stub.earnings if e.description.startswith("DOT") and e.hourly_rate]
    if reg_rates and ot_rates:
        expected_ot = round(reg_rates[0] * 1.5, 2)
        if abs(ot_rates[0] - expected_ot) > 0.01:
            warnings.append(
                f"[{label}] OT rate ${ot_rates[0]} != 1.5x REG rate "
                f"(${reg_rates[0]} * 1.5 = ${expected_ot})"
            )
    if reg_rates and dot_rates:
        expected_dot = round(reg_rates[0] * 2.0, 2)
        if abs(dot_rates[0] - expected_dot) > 0.01:
            warnings.append(
                f"[{label}] DOT rate ${dot_rates[0]} != 2x REG rate "
                f"(${reg_rates[0]} * 2.0 = ${expected_dot})"
            )

    # 8. REG hours > 40 should be OT
    reg_hours = sum(e.hours for e in stub.earnings if e.description.startswith("REG") and e.hours)
    if reg_hours > 40:
        warnings.append(
            f"[{label}] REG hours = {reg_hours} exceeds 40 — "
            f"excess hours should likely be classified as OT."
        )

    # 9. Duplicate earnings codes
    desc_counts: dict[str, int] = {}
    for e in stub.earnings:
        desc_counts[e.description] = desc_counts.get(e.description, 0) + 1
    for desc, count in desc_counts.items():
        if count > 1:
            warnings.append(f"[{label}] Duplicate earnings line '{desc}' appears {count} times.")

    # 10. Federal income tax rate sanity (1%-40% of gross)
    fed_taxes = [t for t in stub.employee_taxes if "federal" in t.description.lower() and "income" in t.description.lower()]
    if fed_taxes and stub.gross_pay > 0:
        fed_rate = fed_taxes[0].period_amount / stub.gross_pay * 100
        if fed_rate < 1.0:
            warnings.append(
                f"[{label}] Federal income tax rate is very low: {fed_rate:.1f}% of gross — verify."
            )
        elif fed_rate > 40.0:
            warnings.append(
                f"[{label}] Federal income tax rate is very high: {fed_rate:.1f}% of gross — verify."
            )

    return warnings



# ─────────────────────────────────────────────
# COMPARISON  (two paystubs side by side)
# ─────────────────────────────────────────────

THRESHOLD_PCT = 10.0   # % change threshold for warnings
THRESHOLD_NET = 100.0  # $ net pay change threshold


def compare_stubs(s1: Paystub, s2: Paystub) -> tuple[list[dict], list[str]]:
    diffs = []
    warns = []

    def numeric_diff(label, v1, v2):
        if abs(v1 - v2) > 0.001:
            pct = ((v2 - v1) / v1 * 100) if v1 != 0 else float("inf")
            diffs.append({"Field": label, "Paystub 1": f"${v1:,.2f}", "Paystub 2": f"${v2:,.2f}",
                          "Change": f"${v2-v1:+,.2f} ({pct:+.1f}%)"})
            if abs(pct) > THRESHOLD_PCT:
                warns.append(f"'{label}' changed by {pct:+.1f}% (${v1:,.2f} → ${v2:,.2f})")

    def text_diff(label, v1, v2):
        if v1 != v2:
            diffs.append({"Field": label, "Paystub 1": v1, "Paystub 2": v2, "Change": "—"})

    # ── Identity ───────────────────────────────────────────────────────────────
    text_diff("Employee Name",    s1.employee_name,    s2.employee_name)
    text_diff("Employee ID",      s1.employee_id,      s2.employee_id)
    text_diff("Pay Period Start", s1.pay_period_start, s2.pay_period_start)
    text_diff("Pay Period End",   s1.pay_period_end,   s2.pay_period_end)
    text_diff("Pay Day",          s1.pay_day,          s2.pay_day)
    text_diff("Employment Type",  s1.employment_type,  s2.employment_type)

    # ── Company mismatch ───────────────────────────────────────────────────────
    if s1.company_name and s2.company_name and s1.company_name != s2.company_name:
        warns.append(
            f"Company names differ: '{s1.company_name}' vs '{s2.company_name}' — "
            f"are you comparing paystubs from the same company?"
        )

    # ── Core financials ────────────────────────────────────────────────────────
    numeric_diff("Gross Pay",            s1.gross_pay,                   s2.gross_pay)
    numeric_diff("Total Employee Taxes", s1.total_employee_taxes_period, s2.total_employee_taxes_period)
    numeric_diff("Total Employer Taxes", s1.total_employer_taxes_period, s2.total_employer_taxes_period)
    numeric_diff("Net Pay",              s1.net_pay,                     s2.net_pay)
    numeric_diff("Total Hours",          s1.total_hours,                 s2.total_hours)

    # Net pay dollar threshold
    if abs(s1.net_pay - s2.net_pay) > THRESHOLD_NET:
        warns.append(
            f"Net pay difference exceeds ${THRESHOLD_NET:.0f}: "
            f"${s1.net_pay:,.2f} vs ${s2.net_pay:,.2f} "
            f"(Δ ${s2.net_pay - s1.net_pay:+,.2f})"
        )

    # ── Employee taxes line by line ────────────────────────────────────────────
    tax_map1 = {t.description: t for t in s1.employee_taxes}
    tax_map2 = {t.description: t for t in s2.employee_taxes}
    for desc in sorted(set(tax_map1) | set(tax_map2)):
        if desc in tax_map1 and desc in tax_map2:
            numeric_diff(f"Tax: {desc}", tax_map1[desc].period_amount, tax_map2[desc].period_amount)
        elif desc in tax_map1:
            diffs.append({"Field": f"Tax: {desc}", "Paystub 1": f"${tax_map1[desc].period_amount:,.2f}",
                          "Paystub 2": "MISSING", "Change": "—"})
            warns.append(f"Tax '{desc}' present in Paystub 1 but missing in Paystub 2")
        else:
            diffs.append({"Field": f"Tax: {desc}", "Paystub 1": "MISSING",
                          "Paystub 2": f"${tax_map2[desc].period_amount:,.2f}", "Change": "—"})
            warns.append(f"Tax '{desc}' present in Paystub 2 but missing in Paystub 1")

    # ── Employee deductions line by line ───────────────────────────────────────
    ded_map1 = {d.description: d for d in s1.employee_deductions}
    ded_map2 = {d.description: d for d in s2.employee_deductions}
    for desc in sorted(set(ded_map1) | set(ded_map2)):
        if desc in ded_map1 and desc in ded_map2:
            numeric_diff(f"Deduction: {desc}", ded_map1[desc].period_amount, ded_map2[desc].period_amount)
        elif desc in ded_map1:
            diffs.append({"Field": f"Deduction: {desc}", "Paystub 1": f"${ded_map1[desc].period_amount:,.2f}",
                          "Paystub 2": "MISSING", "Change": "—"})
            warns.append(f"Deduction '{desc}' present in Paystub 1 but missing in Paystub 2")
        else:
            diffs.append({"Field": f"Deduction: {desc}", "Paystub 1": "MISSING",
                          "Paystub 2": f"${ded_map2[desc].period_amount:,.2f}", "Change": "—"})
            warns.append(f"Deduction '{desc}' present in Paystub 2 but missing in Paystub 1")

    # ── Employer contributions line by line ────────────────────────────────────
    cont_map1 = {c.description: c for c in s1.employer_contributions}
    cont_map2 = {c.description: c for c in s2.employer_contributions}
    for desc in sorted(set(cont_map1) | set(cont_map2)):
        if desc in cont_map1 and desc in cont_map2:
            numeric_diff(f"Employer Contribution: {desc}", cont_map1[desc].period_amount, cont_map2[desc].period_amount)
        elif desc in cont_map1:
            diffs.append({"Field": f"Employer Contribution: {desc}",
                          "Paystub 1": f"${cont_map1[desc].period_amount:,.2f}",
                          "Paystub 2": "MISSING", "Change": "—"})
            warns.append(f"Employer contribution '{desc}' missing in Paystub 2")
        else:
            diffs.append({"Field": f"Employer Contribution: {desc}", "Paystub 1": "MISSING",
                          "Paystub 2": f"${cont_map2[desc].period_amount:,.2f}", "Change": "—"})
            warns.append(f"Employer contribution '{desc}' missing in Paystub 1")

    # ── Earnings line by line ──────────────────────────────────────────────────
    earn_map1 = {e.description: e for e in s1.earnings}
    earn_map2 = {e.description: e for e in s2.earnings}
    for desc in sorted(set(earn_map1) | set(earn_map2)):
        if desc in earn_map1 and desc in earn_map2:
            numeric_diff(f"Earnings: {desc}", earn_map1[desc].amount, earn_map2[desc].amount)
        elif desc in earn_map1:
            diffs.append({"Field": f"Earnings: {desc}",
                          "Paystub 1": f"${earn_map1[desc].amount:,.2f}",
                          "Paystub 2": "MISSING", "Change": "—"})
            warns.append(f"Earnings code '{desc}' in Paystub 1 not found in Paystub 2")
        else:
            diffs.append({"Field": f"Earnings: {desc}", "Paystub 1": "MISSING",
                          "Paystub 2": f"${earn_map2[desc].amount:,.2f}", "Change": "—"})
            warns.append(f"Earnings code '{desc}' in Paystub 2 not found in Paystub 1")

    return diffs, warns


# ─────────────────────────────────────────────
# REPORT PRINTER  (CLI use)
# ─────────────────────────────────────────────

def print_stub_summary(stub: Paystub, label: str):
    print(f"\n{'='*60}")
    print(f"  {label}")
    print(f"{'='*60}")
    print(f"  Employee    : {stub.employee_name} (ID: {stub.employee_id})")
    print(f"  Pay Period  : {stub.pay_period_start} – {stub.pay_period_end}")
    print(f"  Pay Day     : {stub.pay_day}")
    print(f"  Gross Pay   : ${stub.gross_pay:,.2f}")
    print(f"  Total Taxes : ${stub.total_employee_taxes_period:,.2f}")
    print(f"  Net Pay     : ${stub.net_pay:,.2f}")
    print(f"\n  Earnings:")
    for e in stub.earnings:
        hrs = f"{e.hours} hrs @ ${e.hourly_rate}" if e.hours else "mileage/travel"
        print(f"    {e.description:<50} {hrs:<25} ${e.amount:>10,.2f}")
    print(f"\n  Employee Taxes:")
    for t in stub.employee_taxes:
        print(f"    {t.description:<45} ${t.period_amount:>10,.2f}  (YTD: ${t.ytd_amount:,.2f})")


def print_report(pdf1: str, pdf2: str):
    print("\n🔍 Parsing paystubs...")
    stubs1 = parse_all_paystubs(pdf1)
    stubs2 = parse_all_paystubs(pdf2)

    map1    = {s.employee_id: s for s in stubs1 if s.employee_id}
    map2    = {s.employee_id: s for s in stubs2 if s.employee_id}
    all_ids = sorted(set(map1) | set(map2))

    if not all_ids:
        print("  ERROR: Could not parse any employee IDs from the PDFs.")
        return

    all_diffs, all_warns = [], []

    for emp_id in all_ids:
        s1, s2 = map1.get(emp_id), map2.get(emp_id)
        if s1 is None:
            print(f"\n  ⚠️  Employee ID {emp_id} found in PDF 2 but not PDF 1.")
            continue
        if s2 is None:
            print(f"\n  ⚠️  Employee ID {emp_id} found in PDF 1 but not PDF 2.")
            continue

        emp_label = f"{s1.employee_name} (ID: {emp_id})"
        print(f"\n{'='*70}\n  EMPLOYEE: {emp_label}\n{'='*70}")
        print_stub_summary(s1, f"PDF 1 — {s1.pay_period_start} – {s1.pay_period_end}")
        print_stub_summary(s2, f"PDF 2 — {s2.pay_period_start} – {s2.pay_period_end}")

        val_warns        = validate_stub(s1, f"PDF1/{emp_label}") + validate_stub(s2, f"PDF2/{emp_label}")
        diffs, cmp_warns = compare_stubs(s1, s2)
        emp_warns        = val_warns + cmp_warns

        print(f"\n  DIFFERENCES:")
        if diffs:
            import pandas as pd
            print(pd.DataFrame(diffs).to_string(index=False))
        else:
            print("  No differences detected.")

        print(f"\n  WARNINGS:")
        if emp_warns:
            for i, w in enumerate(emp_warns, 1):
                print(f"    {i}. {w}")
        else:
            print("    No warnings.")

        all_diffs.extend(diffs)
        all_warns.extend(emp_warns)

    print(f"\n{'='*70}")
    print(f"  SUMMARY: {len(all_ids)} employee(s), {len(all_diffs)} difference(s), {len(all_warns)} warning(s).")
    print(f"{'='*70}\n")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Usage: python paystub_validator.py <paystub1.pdf> <paystub2.pdf>")
        sys.exit(1)
    print_report(sys.argv[1], sys.argv[2])