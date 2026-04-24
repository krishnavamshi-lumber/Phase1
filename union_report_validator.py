"""Union report PDF comparison utilities.

This module extracts structured data from union report PDFs and compares
current vs previous week reports, including employee-level details.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pdfplumber


@dataclass
class UnionEarning:
    """Represents one earning line for an employee."""
    earning_type: str  # "Prevailing", "Trainee", "Vacation", etc.
    reg_hours: float = 0.0
    reg_rate: float = 0.0
    reg_earned: float = 0.0
    ot_hours: float = 0.0
    ot_rate: float = 0.0
    ot_earned: float = 0.0
    dot_hours: float = 0.0
    dot_rate: float = 0.0
    dot_earned: float = 0.0
    break_penalty_qty: int = 0
    break_penalty_earned: float = 0.0
    total_hours: float = 0.0
    total_earned: float = 0.0


@dataclass
class UnionEmployee:
    """Represents one employee's union report data."""
    name: str
    job_classification: str
    earnings: List[UnionEarning] = field(default_factory=list)
    benefits: Dict[str, float] = field(default_factory=dict)  # e.g., {"Apprentice": 154.00}
    post_tax_deductions: Dict[str, float] = field(default_factory=dict)  # e.g., {"Training": 154.00, "H&W": 154.00}


@dataclass
class UnionReport:
    """Complete union report data."""
    union_name: str
    date_range: str
    num_employees: int
    total_reg_hours: float
    total_reg_earnings: float
    total_ot_hours: float
    total_ot_earnings: float
    total_dot_hours: float
    total_dot_earnings: float
    total_employer_benefit_apprentice: float
    total_post_tax_deduction_hw: float
    total_post_tax_deduction_training: float
    employees: List[UnionEmployee] = field(default_factory=list)


def parse_money(val: str) -> float:
    """Convert '$1,234.56' to float."""
    return float(val.replace("$", "").replace(",", "").strip())


def parse_hours(val: str) -> float:
    """Convert '42.00' to float."""
    return float(val.strip())


def extract_union_report(pdf_path: str) -> UnionReport:
    """Parse a union report PDF into structured data."""
    report = UnionReport(
        union_name="",
        date_range="",
        num_employees=0,
        total_reg_hours=0.0,
        total_reg_earnings=0.0,
        total_ot_hours=0.0,
        total_ot_earnings=0.0,
        total_dot_hours=0.0,
        total_dot_earnings=0.0,
        total_employer_benefit_apprentice=0.0,
        total_post_tax_deduction_hw=0.0,
        total_post_tax_deduction_training=0.0,
    )

    with pdfplumber.open(pdf_path) as pdf:
        for page_num, page in enumerate(pdf.pages):
            text = page.extract_text() or ""
            lines = [line.strip() for line in text.splitlines() if line.strip()]

            if page_num == 0:
                # Parse summary page
                report.union_name = lines[1] if len(lines) > 1 else ""
                report.date_range = lines[2] if len(lines) > 2 else ""

                for line in lines[3:]:
                    if line.startswith("# Employees"):
                        report.num_employees = int(re.search(r"# Employees (\d+)", line).group(1))
                    elif "Total REG hours" in line:
                        report.total_reg_hours = parse_hours(re.search(r"Total REG hours ([\d.]+)", line).group(1))
                    elif "Total REG earnings" in line:
                        report.total_reg_earnings = parse_money(re.search(r"Total REG earnings (\$[\d,]+\.\d{2})", line).group(1))
                    elif "Total OT hours" in line:
                        report.total_ot_hours = parse_hours(re.search(r"Total OT hours ([\d.]+)", line).group(1))
                    elif "Total OT earnings" in line:
                        report.total_ot_earnings = parse_money(re.search(r"Total OT earnings (\$[\d,]+\.\d{2})", line).group(1))
                    elif "Total DOT hours" in line:
                        report.total_dot_hours = parse_hours(re.search(r"Total DOT hours ([\d.]+)", line).group(1))
                    elif "Total DOT earnings" in line:
                        report.total_dot_earnings = parse_money(re.search(r"Total DOT earnings (\$[\d,]+\.\d{2})", line).group(1))
                    elif "Total Employer Benefit Apprentice" in line:
                        report.total_employer_benefit_apprentice = parse_money(re.search(r"Total Employer Benefit Apprentice (\$[\d,]+\.\d{2})", line).group(1))
                    elif "Total Post Tax Deduction H&W" in line:
                        report.total_post_tax_deduction_hw = parse_money(re.search(r"Total Post Tax Deduction H&W (\$[\d,]+\.\d{2})", line).group(1))
                    elif "Total Post Tax Deduction Training" in line:
                        report.total_post_tax_deduction_training = parse_money(re.search(r"Total Post Tax Deduction Training (\$[\d,]+\.\d{2})", line).group(1))
            else:
                # Parse employee pages
                employee = _parse_employee_page(lines)
                if employee:
                    report.employees.append(employee)

    return report


def _parse_employee_page(lines: List[str]) -> Optional[UnionEmployee]:
    """Parse an employee detail page."""
    if len(lines) < 4:
        return None

    # Extract employee name (may be split across lines)
    name_parts = []
    i = 3  # Start after the header lines
    while i < len(lines) and not ("REG OT DOT" in lines[i] or "Building Con-" in lines[i]):
        if lines[i] and not lines[i].startswith("UNION REPORT"):
            name_parts.append(lines[i])
        i += 1

    # Clean up the name
    full_name = " ".join(name_parts).replace("REG OT DOT Break Penalty Total", "").strip()
    # Remove trailing commas and clean up
    full_name = re.sub(r',\s*$', '', full_name).strip()

    # Extract job classification (next few lines until the header)
    job_lines = []
    while i < len(lines) and not lines[i].startswith("Hrs Rate Earned"):
        if lines[i] and lines[i] not in ["REG OT DOT Break Penalty Total", "Building Con-", "struction", "Trainee"] + name_parts:
            job_lines.append(lines[i])
        i += 1

    job_classification = " ".join(job_lines).replace("Building Con-", "Building Construction").strip()

    employee = UnionEmployee(name=full_name, job_classification=job_classification)

    # Skip the header line
    if i < len(lines) and lines[i].startswith("Hrs Rate Earned"):
        i += 1

    # Parse earning lines until "Total $"
    earnings = []
    while i < len(lines):
        line = lines[i]

        if line.startswith("Total $"):
            # End of earnings section
            break
        elif line.startswith("Benefits"):
            # Benefits section
            i += 1
            benefit_types = []
            if i < len(lines):
                benefit_line = lines[i]
                # Extract benefit types from the line
                benefit_types = [b.strip() for b in re.split(r'\s{2,}', benefit_line) if b.strip() and not b.startswith("Total")]
                i += 1

            while i < len(lines) and not lines[i].startswith("Post Tax De-"):
                if "$" in lines[i] and not lines[i].startswith("Total"):
                    benefit_values = re.findall(r'\$([\d,]+\.\d{2})', lines[i])
                    benefit_name = lines[i].split("$")[0].strip()
                    for j, value in enumerate(benefit_values):
                        if j < len(benefit_types):
                            employee.benefits[f"{benefit_name} {benefit_types[j]}"] = parse_money(f"${value}")
                        else:
                            employee.benefits[benefit_name] = parse_money(f"${value}")
                i += 1
        elif line.startswith("Post Tax De-"):
            # Deductions section
            i += 1
            deduction_types = []
            if i < len(lines):
                deduction_line = lines[i]
                deduction_types = [d.strip() for d in re.split(r'\s{2,}', deduction_line) if d.strip() and not d.startswith("Total")]
                i += 1

            while i < len(lines) and not lines[i].startswith("Total $"):
                if "$" in lines[i] and not lines[i].startswith("Total"):
                    deduction_values = re.findall(r'\$([\d,]+\.\d{2})', lines[i])
                    deduction_name = lines[i].split("$")[0].strip()
                    for j, value in enumerate(deduction_values):
                        if j < len(deduction_types):
                            employee.post_tax_deductions[f"{deduction_name} {deduction_types[j]}"] = parse_money(f"${value}")
                        else:
                            employee.post_tax_deductions[deduction_name] = parse_money(f"${value}")
                i += 1
        elif re.match(r'^\w+\s+\d+\.\d{2}\s+\$', line):
            # Earning line - parse the concatenated data
            earning = _parse_earning_line(line)
            if earning:
                earnings.append(earning)
        i += 1

    employee.earnings = earnings
    return employee


def _parse_earning_line(line: str) -> Optional[UnionEarning]:
    """Parse a single earning line from the concatenated format."""
    # Handle concatenated text like: "Prevailing 42.00 $60.00 $2,520.0028.00 $90.00 $2,520.00 7.00 $120.00 $840.00 0 $0.00 77.00 $5,880.00"

    # Extract earning type from the beginning
    tokens = line.split()
    if not tokens:
        return None

    earning_type = tokens[0]

    # Extract all money amounts and standalone numbers
    money_amounts = []
    standalone_numbers = []

    i = 1  # Skip earning type
    while i < len(tokens):
        token = tokens[i]
        if token.startswith('$'):
            # Money amount - may be concatenated with next number
            money_str = token[1:]  # Remove $
            money_str = money_str.replace(',', '')  # Remove commas

            # Handle concatenation like "2520.0028.00" -> "2520.00" and "28.00"
            if money_str.count('.') > 1:
                # Split on the second decimal point
                parts = money_str.split('.')
                if len(parts) >= 3:
                    # First money: parts[0] + '.' + parts[1][:2] (assuming XX.XX format)
                    # Second number: parts[1][2:] + '.' + parts[2] if parts[1] has extra digits
                    first_money = f"{parts[0]}.{parts[1][:2]}"  # 2520.00
                    remaining = parts[1][2:]  # 28
                    if remaining:
                        if len(parts) > 2:
                            second_number = f"{remaining}.{parts[2]}"  # 28.00
                        else:
                            second_number = remaining  # 28

                        try:
                            money_val = float(first_money)
                            money_amounts.append(money_val)

                            # Add the concatenated number as standalone
                            if '.' in second_number:
                                standalone_numbers.append(float(second_number))
                            else:
                                standalone_numbers.append(float(second_number))  # Convert to float anyway
                        except ValueError:
                            pass  # Skip invalid
                    else:
                        # No concatenation, just parse as normal
                        try:
                            money_val = float(money_str)
                            money_amounts.append(money_val)
                        except ValueError:
                            pass  # Skip invalid money
            else:
                try:
                    money_val = float(money_str)
                    money_amounts.append(money_val)
                except ValueError:
                    pass  # Skip invalid money
        elif token.replace('.', '').replace(',', '').isdigit():
            # Number - could be hours, qty, etc.
            if '.' in token:
                try:
                    num_val = float(token)
                    standalone_numbers.append(num_val)
                except ValueError:
                    pass
            else:
                try:
                    num_val = int(token)
                    standalone_numbers.append(num_val)
                except ValueError:
                    pass
        i += 1

    # Expected order based on the format:
    # REG hours, REG rate, REG earned, OT hours, OT rate, OT earned, DOT hours, DOT rate, DOT earned, Break qty, Break earned, Penalty hours, Penalty earned

    if len(money_amounts) < 6:  # Need at least REG rate, REG earned, OT rate, OT earned, DOT rate, DOT earned
        return None

    try:
        # REG data
        reg_hours = standalone_numbers[0] if standalone_numbers else 0.0
        reg_rate = money_amounts[0]
        reg_earned = money_amounts[1]

        # OT data
        ot_hours = standalone_numbers[1] if len(standalone_numbers) > 1 else 0.0
        ot_rate = money_amounts[2]
        ot_earned = money_amounts[3]

        # DOT data
        dot_hours = standalone_numbers[2] if len(standalone_numbers) > 2 else 0.0
        dot_rate = money_amounts[4]
        dot_earned = money_amounts[5]

        # Break/Penalty data
        break_penalty_qty = standalone_numbers[3] if len(standalone_numbers) > 3 else 0
        break_penalty_earned = money_amounts[6] if len(money_amounts) > 6 else 0.0

        # Calculate total hours
        total_hours = reg_hours + ot_hours + dot_hours
        total_earned = reg_earned + ot_earned + dot_earned + break_penalty_earned

        earning = UnionEarning(
            earning_type=earning_type,
            reg_hours=reg_hours,
            reg_rate=reg_rate,
            reg_earned=reg_earned,
            ot_hours=ot_hours,
            ot_rate=ot_rate,
            ot_earned=ot_earned,
            dot_hours=dot_hours,
            dot_rate=dot_rate,
            dot_earned=dot_earned,
            break_penalty_qty=break_penalty_qty,
            break_penalty_earned=break_penalty_earned,
            total_hours=total_hours,
            total_earned=total_earned
        )
        return earning
    except (IndexError, ValueError):
        return None

    return None


def compare_union_reports(
    current_report: UnionReport,
    previous_report: UnionReport,
) -> Tuple[List[Dict[str, str]], List[str]]:
    """Compare two union reports and return differences + warnings."""
    diffs: List[Dict[str, str]] = []
    warns: List[str] = []

    def numeric_diff(label, v1, v2):
        if abs(v1 - v2) > 0.001:
            pct = ((v2 - v1) / v1 * 100) if v1 != 0 else float("inf")
            diffs.append({"Field": label, "Current": f"{v1:.2f}", "Previous": f"{v2:.2f}",
                         "Change": f"{v2-v1:+.2f} ({pct:+.1f}%)"})
            if abs(pct) > 10.0:  # 10% threshold
                warns.append(f"'{label}' changed by {pct:+.1f}% ({v1:.2f} → {v2:.2f})")

    def text_diff(label, v1, v2):
        if v1 != v2:
            diffs.append({"Field": label, "Current": v1, "Previous": v2, "Change": "—"})

    # Header comparisons
    text_diff("Union Name", current_report.union_name, previous_report.union_name)
    text_diff("Date Range", current_report.date_range, previous_report.date_range)
    numeric_diff("# Employees", current_report.num_employees, previous_report.num_employees)
    numeric_diff("Total REG Hours", current_report.total_reg_hours, previous_report.total_reg_hours)
    numeric_diff("Total REG Earnings", current_report.total_reg_earnings, previous_report.total_reg_earnings)
    numeric_diff("Total OT Hours", current_report.total_ot_hours, previous_report.total_ot_hours)
    numeric_diff("Total OT Earnings", current_report.total_ot_earnings, previous_report.total_ot_earnings)
    numeric_diff("Total DOT Hours", current_report.total_dot_hours, previous_report.total_dot_hours)
    numeric_diff("Total DOT Earnings", current_report.total_dot_earnings, previous_report.total_dot_earnings)
    numeric_diff("Total Employer Benefit Apprentice", current_report.total_employer_benefit_apprentice, previous_report.total_employer_benefit_apprentice)
    numeric_diff("Total Post Tax Deduction H&W", current_report.total_post_tax_deduction_hw, previous_report.total_post_tax_deduction_hw)
    numeric_diff("Total Post Tax Deduction Training", current_report.total_post_tax_deduction_training, previous_report.total_post_tax_deduction_training)

    # Employee-level comparisons
    curr_emps = {emp.name: emp for emp in current_report.employees}
    prev_emps = {emp.name: emp for emp in previous_report.employees}

    all_names = sorted(set(curr_emps) | set(prev_emps))

    for name in all_names:
        curr_emp = curr_emps.get(name)
        prev_emp = prev_emps.get(name)

        if not curr_emp:
            warns.append(f"Employee '{name}' present in previous report but missing in current")
            continue
        if not prev_emp:
            warns.append(f"Employee '{name}' present in current report but missing in previous")
            continue

        # Compare job classification
        if curr_emp.job_classification != prev_emp.job_classification:
            diffs.append({"Field": f"{name} - Job Classification",
                         "Current": curr_emp.job_classification,
                         "Previous": prev_emp.job_classification,
                         "Change": "—"})

        # Compare earnings
        curr_earnings = {e.earning_type: e for e in curr_emp.earnings}
        prev_earnings = {e.earning_type: e for e in prev_emp.earnings}

        all_earning_types = sorted(set(curr_earnings) | set(prev_earnings))

        for earning_type in all_earning_types:
            curr_earn = curr_earnings.get(earning_type)
            prev_earn = prev_earnings.get(earning_type)

            if not curr_earn:
                warns.append(f"Employee '{name}' - Earning type '{earning_type}' present in previous but missing in current")
                continue
            if not prev_earn:
                warns.append(f"Employee '{name}' - Earning type '{earning_type}' present in current but missing in previous")
                continue

            # Compare all numeric fields
            numeric_diff(f"{name} - {earning_type} REG Hours", curr_earn.reg_hours, prev_earn.reg_hours)
            numeric_diff(f"{name} - {earning_type} REG Rate", curr_earn.reg_rate, prev_earn.reg_rate)
            numeric_diff(f"{name} - {earning_type} REG Earned", curr_earn.reg_earned, prev_earn.reg_earned)
            numeric_diff(f"{name} - {earning_type} OT Hours", curr_earn.ot_hours, prev_earn.ot_hours)
            numeric_diff(f"{name} - {earning_type} OT Rate", curr_earn.ot_rate, prev_earn.ot_rate)
            numeric_diff(f"{name} - {earning_type} OT Earned", curr_earn.ot_earned, prev_earn.ot_earned)
            numeric_diff(f"{name} - {earning_type} DOT Hours", curr_earn.dot_hours, prev_earn.dot_hours)
            numeric_diff(f"{name} - {earning_type} DOT Rate", curr_earn.dot_rate, prev_earn.dot_rate)
            numeric_diff(f"{name} - {earning_type} DOT Earned", curr_earn.dot_earned, prev_earn.dot_earned)
            numeric_diff(f"{name} - {earning_type} Break Penalty Qty", curr_earn.break_penalty_qty, prev_earn.break_penalty_qty)
            numeric_diff(f"{name} - {earning_type} Break Penalty Earned", curr_earn.break_penalty_earned, prev_earn.break_penalty_earned)
            numeric_diff(f"{name} - {earning_type} Total Hours", curr_earn.total_hours, prev_earn.total_hours)
            numeric_diff(f"{name} - {earning_type} Total Earned", curr_earn.total_earned, prev_earn.total_earned)

        # Compare benefits
        all_benefits = sorted(set(curr_emp.benefits) | set(prev_emp.benefits))
        for benefit_type in all_benefits:
            curr_amt = curr_emp.benefits.get(benefit_type, 0.0)
            prev_amt = prev_emp.benefits.get(benefit_type, 0.0)
            numeric_diff(f"{name} - Benefit {benefit_type}", curr_amt, prev_amt)

        # Compare deductions
        all_deductions = sorted(set(curr_emp.post_tax_deductions) | set(prev_emp.post_tax_deductions))
        for deduction_type in all_deductions:
            curr_amt = curr_emp.post_tax_deductions.get(deduction_type, 0.0)
            prev_amt = prev_emp.post_tax_deductions.get(deduction_type, 0.0)
            numeric_diff(f"{name} - Deduction {deduction_type}", curr_amt, prev_amt)

    return diffs, warns


def find_union_pdf_paths(directory: str) -> Dict[str, str]:
    """Return a mapping from sanitized union name to local PDF path."""
    result: Dict[str, str] = {}
    for path in Path(directory).glob("union_report_*.pdf"):
        name = path.name.removeprefix("union_report_").removesuffix(".pdf")
        result[name] = str(path)
    return result
