"""Union report Excel comparison utilities.

This module extracts structured data from union report XLSX files and compares
current vs previous week reports, including employee-level details.
"""

from __future__ import annotations

import io
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pandas as pd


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
    ssn: Optional[str] = None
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


def _parse_decimal(val) -> float:
    if val is None:
        return 0.0
    if isinstance(val, str):
        value = val.strip().replace('$', '').replace(',', '')
        if not value:
            return 0.0
        try:
            return float(value)
        except ValueError:
            return 0.0
    if isinstance(val, (int, float)):
        if isinstance(val, float) and math.isnan(val):
            return 0.0
        return float(val)
    try:
        return float(str(val).strip().replace('$', '').replace(',', ''))
    except Exception:
        return 0.0


def _parse_int(val) -> int:
    if val is None:
        return 0
    if isinstance(val, (int, float)):
        try:
            return int(val)
        except Exception:
            return 0
    if isinstance(val, str):
        cleaned = val.strip().replace(',', '')
        if not cleaned:
            return 0
        try:
            return int(float(cleaned))
        except ValueError:
            return 0
    try:
        return int(str(val).strip())
    except Exception:
        return 0


def _normalize_text(val) -> str:
    if val is None:
        return ""
    text = str(val).strip()
    if text.lower() == 'nan':
        return ""
    return text


def extract_union_report(report_path: str) -> UnionReport:
    """Parse a union report XLSX into structured data."""
    path = Path(report_path)
    if path.suffix.lower() == '.pdf':
        raise NotImplementedError('Union report PDF parsing is no longer supported; use .xlsx files instead.')
    if path.suffix.lower() not in {'.xlsx', '.xlsm', '.xls'}:
        raise ValueError('Unsupported union report format; expected .xlsx')
    if not path.exists():
        raise FileNotFoundError(f'Union report not found: {path}')

    meta = pd.read_excel(path, sheet_name=0, header=None, nrows=3, engine='openpyxl')
    union_name = _normalize_text(meta.iloc[1, 0]) if len(meta) > 1 else ""
    date_range = _normalize_text(meta.iloc[2, 0]) if len(meta) > 2 else ""

    df = pd.read_excel(path, sheet_name=0, header=4, engine='openpyxl')
    df.columns = [str(col).strip() for col in df.columns]

    report = UnionReport(
        union_name=union_name,
        date_range=date_range,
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

    employees: Dict[str, UnionEmployee] = {}

    for _, row in df.iterrows():
        employee_name = _normalize_text(row.get('Employee'))
        if not employee_name or employee_name.lower() == 'total':
            continue

        classification = _normalize_text(row.get('Classification'))
        if not classification:
            continue

        job_class = _normalize_text(row.get('Job Classification'))
        job_level = _normalize_text(row.get('Job Level'))
        if job_class and job_level:
            job_classification = f"{job_class} ({job_level})"
        else:
            job_classification = job_class or job_level

        ssn = _normalize_text(row.get('SSN'))
        employee_key = f"{employee_name}||{job_classification}||{ssn}"

        if employee_key not in employees:
            employees[employee_key] = UnionEmployee(
                name=employee_name,
                job_classification=job_classification,
                ssn=ssn or None,
            )

        reg_hours = _parse_decimal(row.get('Regular Hours'))
        reg_earned = _parse_decimal(row.get('Regular Gross Pay'))
        ot_hours = _parse_decimal(row.get('Overtime Hours'))
        ot_earned = _parse_decimal(row.get('Overtime Gross Pay'))
        dot_hours = _parse_decimal(row.get('Double Overtime Hours'))
        dot_earned = _parse_decimal(row.get('Double Overtime Gross Pay'))
        break_penalty_qty = _parse_int(row.get('Break Penalty Qty'))
        break_penalty_earned = _parse_decimal(row.get('Break Penalty Amount'))
        total_hours = _parse_decimal(row.get('Total Hours'))
        total_earned = _parse_decimal(row.get('Gross Pay'))

        reg_rate = reg_earned / reg_hours if reg_hours else 0.0
        ot_rate = ot_earned / ot_hours if ot_hours else 0.0
        dot_rate = dot_earned / dot_hours if dot_hours else 0.0

        earning = UnionEarning(
            earning_type=classification,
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
            total_earned=total_earned,
        )

        employees[employee_key].earnings.append(earning)
        report.total_reg_hours += reg_hours
        report.total_reg_earnings += reg_earned
        report.total_ot_hours += ot_hours
        report.total_ot_earnings += ot_earned
        report.total_dot_hours += dot_hours
        report.total_dot_earnings += dot_earned

        # Extract benefits (columns like "Benefits: Apprentice", "Benefits: Roofers Union-Apprentice")
        benefit_cols = [col for col in df.columns if col.startswith('Benefits:') or col == 'Total Benefits']
        for col in benefit_cols:
            benefit_name = col.replace('Benefits: ', '').strip()
            if benefit_name and benefit_name != 'Total Benefits':
                benefit_value = _parse_decimal(row.get(col))
                if benefit_value > 0:
                    # Accumulate benefits if multiple earning lines for same employee
                    current = employees[employee_key].benefits.get(benefit_name, 0.0)
                    employees[employee_key].benefits[benefit_name] = current + benefit_value
                    # Track apprentice benefits for report totals
                    if 'apprentice' in benefit_name.lower():
                        report.total_employer_benefit_apprentice += benefit_value

        # Extract deductions (columns like "Deduction-Training", "Deduction-H&W", etc.)
        deduction_cols = [col for col in df.columns if col.startswith('Deduction-') or col == 'Total Post Tax Deductions']
        for col in deduction_cols:
            deduction_name = col.replace('Deduction-', '').strip()
            if deduction_name and deduction_name != 'Total Post Tax Deductions':
                deduction_value = _parse_decimal(row.get(col))
                if deduction_value > 0:
                    # Accumulate deductions if multiple earning lines for same employee
                    current = employees[employee_key].post_tax_deductions.get(deduction_name, 0.0)
                    employees[employee_key].post_tax_deductions[deduction_name] = current + deduction_value
                    # Track specific deduction types for report totals
                    deduction_lower = deduction_name.lower()
                    if 'h&w' in deduction_lower or 'health' in deduction_lower:
                        report.total_post_tax_deduction_hw += deduction_value
                    if 'training' in deduction_lower:
                        report.total_post_tax_deduction_training += deduction_value

    report.employees = list(employees.values())
    report.num_employees = len(report.employees)
    return report


def find_union_report_paths(directory: str) -> Dict[str, str]:
    """Return a mapping from sanitized union name to local Excel path."""
    result: Dict[str, str] = {}
    if not directory:
        return result
    for ext in ('xlsx', 'xlsm', 'xls'):
        for path in Path(directory).glob(f'union_report_*.{ext}'):
            name = path.name.removeprefix('union_report_').removesuffix(f'.{ext}')
            result[name] = str(path)
    return result


# ── Flat Excel diff (mirrors report_401k_validator approach) ──────────────────

_KEY_COLS = {"Employee", "Classification"}
_SKIP_EMPLOYEE_VALUES = {"total", ""}


def _read_union_xlsx_flat(xlsx_bytes: bytes) -> "pd.DataFrame":
    """Read a union report xlsx into a flat DataFrame, skipping Total/empty rows."""
    import pandas as pd

    df = pd.read_excel(
        io.BytesIO(xlsx_bytes), sheet_name=0, header=4, engine="openpyxl", dtype=str
    )
    df.columns = [str(c).strip() for c in df.columns]
    df = df.fillna("")

    # Drop rows where Employee is empty or "Total"
    emp_col = next((c for c in df.columns if c == "Employee"), None)
    if emp_col:
        df = df[~df[emp_col].str.strip().str.lower().isin(_SKIP_EMPLOYEE_VALUES)]

    return df.reset_index(drop=True)


def _row_key(row: dict) -> str:
    emp = str(row.get("Employee", "")).strip()
    cls = str(row.get("Classification", "")).strip()
    return f"{emp}|{cls}"


def compare_union_report_files(
    previous_files: list,
    current_files: list,
    previous_label: str = "Previous",
    current_label: str = "Current",
) -> bytes:
    """
    Compare multiple union report xlsx files across two periods and return a
    highlighted Excel workbook as bytes.

    Args:
        previous_files: list of (union_name: str, xlsx_bytes: bytes) for previous period.
        current_files:  list of (union_name: str, xlsx_bytes: bytes) for current period.
        previous_label: label used in column headers for previous-period values.
        current_label:  label used in column headers for current-period values.

    Returns:
        Bytes of an .xlsx workbook with one sheet per union showing highlighted diffs.

    Colour coding:
        Red    = row present in previous but absent in current
        Green  = row added in current, absent from previous
        Yellow = row present in both but with changed cell values
    """
    try:
        import pandas as pd
        from openpyxl import Workbook
        from openpyxl.styles import PatternFill, Font, Alignment
    except ImportError as exc:
        raise ImportError(
            f"Missing dependency for union comparison: {exc}. "
            "Run:  pip install pandas openpyxl"
        ) from exc

    RED_FILL    = PatternFill(start_color="FFC7CE", end_color="FFC7CE", fill_type="solid")
    GREEN_FILL  = PatternFill(start_color="C6EFCE", end_color="C6EFCE", fill_type="solid")
    YELLOW_FILL = PatternFill(start_color="FFEB9C", end_color="FFEB9C", fill_type="solid")

    prev_map = {name: data for name, data in previous_files}
    curr_map = {name: data for name, data in current_files}
    all_unions = sorted(set(prev_map) | set(curr_map))

    wb = Workbook()
    if wb.active is not None:
        wb.remove(wb.active)  # remove default empty sheet

    for union_name in all_unions:
        prev_bytes = prev_map.get(union_name)
        curr_bytes = curr_map.get(union_name)

        ws = wb.create_sheet(title=union_name[:31])  # sheet name max 31 chars

        if prev_bytes is None and curr_bytes is not None:
            # Entire union is new
            df = _read_union_xlsx_flat(curr_bytes)
            diff_cols = [c for c in df.columns if c not in _KEY_COLS]
            headers = ["Employee", "Classification", "Status"] + diff_cols
            ws.append(headers)
            for cell in ws[1]:
                cell.font = Font(bold=True)
                cell.alignment = Alignment(wrap_text=True)
            for _, row in df.iterrows():
                r = row.to_dict()
                data = [r.get("Employee", ""), r.get("Classification", ""), "ADDED UNION"]
                data += [r.get(c, "") for c in diff_cols]
                ws.append(data)
                for col_idx in range(4, len(headers) + 1):
                    ws.cell(ws.max_row, col_idx).fill = GREEN_FILL
            _autofit(ws)
            continue

        if curr_bytes is None and prev_bytes is not None:
            # Entire union was removed
            df = _read_union_xlsx_flat(prev_bytes)
            diff_cols = [c for c in df.columns if c not in _KEY_COLS]
            headers = ["Employee", "Classification", "Status"] + diff_cols
            ws.append(headers)
            for cell in ws[1]:
                cell.font = Font(bold=True)
                cell.alignment = Alignment(wrap_text=True)
            for _, row in df.iterrows():
                r = row.to_dict()
                data = [r.get("Employee", ""), r.get("Classification", ""), "REMOVED UNION"]
                data += [r.get(c, "") for c in diff_cols]
                ws.append(data)
                for col_idx in range(4, len(headers) + 1):
                    ws.cell(ws.max_row, col_idx).fill = RED_FILL
            _autofit(ws)
            continue

        # Both periods have this union — row-by-row diff
        if prev_bytes is None or curr_bytes is None:
            continue
        df_prev = _read_union_xlsx_flat(prev_bytes)
        df_curr = _read_union_xlsx_flat(curr_bytes)

        # Union of all diff columns (excluding key cols), preserving order
        seen: set = set()
        diff_cols: list = []
        for col in list(df_prev.columns) + list(df_curr.columns):
            if col not in _KEY_COLS and col not in seen:
                diff_cols.append(col)
                seen.add(col)

        prev_rows = {_row_key(r): r for r in df_prev.to_dict(orient="records")}
        curr_rows = {_row_key(r): r for r in df_curr.to_dict(orient="records")}

        # Build headers: Employee | Classification | Status | prev col / curr col pairs
        headers = ["Employee", "Classification", "Status"]
        for col in diff_cols:
            headers.append(f"{previous_label}  {col}")
            headers.append(f"{current_label}  {col}")
        ws.append(headers)
        for cell in ws[1]:
            cell.font = Font(bold=True)
            cell.alignment = Alignment(wrap_text=True)

        all_keys = sorted(set(prev_rows) | set(curr_rows))

        for key in all_keys:
            row_p = prev_rows.get(key, {})
            row_c = curr_rows.get(key, {})
            emp, cls = key.split("|", 1)

            if row_p and not row_c:
                data = [emp, cls, "REMOVED"]
                for col in diff_cols:
                    data.extend([row_p.get(col, ""), ""])
                ws.append(data)
                for col_idx in range(4, len(headers) + 1):
                    ws.cell(ws.max_row, col_idx).fill = RED_FILL
                continue

            if row_c and not row_p:
                data = [emp, cls, "ADDED"]
                for col in diff_cols:
                    data.extend(["", row_c.get(col, "")])
                ws.append(data)
                for col_idx in range(4, len(headers) + 1):
                    ws.cell(ws.max_row, col_idx).fill = GREEN_FILL
                continue

            # Present in both
            data_cells: list = []
            changed_flags: list = []
            for col in diff_cols:
                v_p = row_p.get(col, "")
                v_c = row_c.get(col, "")
                data_cells.extend([v_p, v_c])
                changed_flags.append(v_p != v_c)

            status = "CHANGED" if any(changed_flags) else ""
            ws.append([emp, cls, status] + data_cells)

            excel_row = ws.max_row
            col_pointer = 4
            for changed in changed_flags:
                if changed:
                    ws.cell(excel_row, col_pointer).fill     = YELLOW_FILL
                    ws.cell(excel_row, col_pointer + 1).fill = YELLOW_FILL
                col_pointer += 2

        _autofit(ws)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _autofit(ws) -> None:
    for col in ws.columns:
        max_len = max((len(str(cell.value)) for cell in col if cell.value), default=0)
        ws.column_dimensions[col[0].column_letter].width = min(max_len + 2, 40)
