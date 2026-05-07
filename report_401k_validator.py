"""
401k report CSV comparison utility.

Compares current vs previous pay period 401k CSV exports,
producing a highlighted Excel workbook diff.

Colour coding (same as LCP Tracker in prevailing_wage_validator.py):
  Red    = employee present in previous but absent in current
  Green  = employee added in current, absent from previous
  Yellow = employee present in both but with changed cell values

Employee key resolution (tried in order):
  1. employee_id / emp_id / employeeid / employee id
  2. ssn / social_security_number
  3. first_name + last_name  (fallback)
"""

from __future__ import annotations

import io

# ── Employee key resolution ────────────────────────────────────────────────────

_KEY_CANDIDATES = [
    "SSN"
]


def _resolve_key_column(columns: list[str]) -> str | None:
    """Return the first column matching a known unique-key candidate, or None."""
    lower_map = {c.lower().strip(): c for c in columns}
    for candidate in _KEY_CANDIDATES:
        if candidate in lower_map:
            return lower_map[candidate]
    return None


def _build_emp_key(row: dict, key_col: str | None) -> str:
    if key_col and key_col in row:
        return str(row[key_col]).strip()
    fn = str(row.get("first_name", row.get("First_Name", ""))).strip()
    ln = str(row.get("last_name",  row.get("Last_Name",  ""))).strip()
    return f"{fn}|{ln}"


# ── Public API ─────────────────────────────────────────────────────────────────

def compare_401k_reports(
    previous_csv_bytes: bytes,
    current_csv_bytes: bytes,
    previous_label: str = "Previous",
    current_label: str = "Current",
) -> bytes:
    """
    Compare two 401k CSV exports and return a highlighted Excel workbook as bytes.

    Rows are matched by employee_id (or emp_id / ssn if present), falling back
    to first_name|last_name when no recognised ID column exists.

    Args:
        previous_csv_bytes: Raw bytes of the previous period 401k CSV.
        current_csv_bytes:  Raw bytes of the current period 401k CSV.
        previous_label:     Label shown in the header for previous-period columns.
        current_label:      Label shown in the header for current-period columns.

    Returns:
        Bytes of an .xlsx workbook with highlighted differences.
    """
    try:
        import pandas as pd
        from openpyxl import Workbook
        from openpyxl.styles import PatternFill, Font, Alignment
    except ImportError as exc:
        raise ImportError(
            f"Missing dependency for 401k comparison: {exc}. "
            "Run:  pip install pandas openpyxl"
        ) from exc

    RED_FILL    = PatternFill(start_color="FFC7CE", end_color="FFC7CE", fill_type="solid")
    GREEN_FILL  = PatternFill(start_color="C6EFCE", end_color="C6EFCE", fill_type="solid")
    YELLOW_FILL = PatternFill(start_color="FFEB9C", end_color="FFEB9C", fill_type="solid")

    df_a = pd.read_csv(io.BytesIO(previous_csv_bytes), dtype=str).fillna("")
    df_b = pd.read_csv(io.BytesIO(current_csv_bytes),  dtype=str).fillna("")

    key_col = _resolve_key_column(list(df_a.columns))

    df_a["_emp_key"] = df_a.apply(lambda r: _build_emp_key(r, key_col), axis=1)
    df_b["_emp_key"] = df_b.apply(lambda r: _build_emp_key(r, key_col), axis=1)

    a_map = df_a.set_index("_emp_key").to_dict(orient="index")
    b_map = df_b.set_index("_emp_key").to_dict(orient="index")

    # All columns except the synthetic key; exclude the ID col from paired diff cols
    all_cols    = [c for c in df_a.columns if c != "_emp_key"]
    diff_cols   = [c for c in all_cols if c != key_col]
    key_label   = key_col if key_col else "Employee"

    wb = Workbook()
    ws = wb.active
    ws.title = "401k Comparison"

    headers = [key_label, "Status"]
    for col in diff_cols:
        headers.append(f"{previous_label}  {col}")
        headers.append(f"{current_label}  {col}")
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.alignment = Alignment(wrap_text=True)

    all_keys = sorted(set(a_map) | set(b_map))

    for key in all_keys:
        row_a = a_map.get(key, {})
        row_b = b_map.get(key, {})
        base_row = [key]

        if row_a and not row_b:
            base_row.append("REMOVED")
            for col in diff_cols:
                base_row.extend([row_a.get(col, ""), ""])
            ws.append(base_row)
            for col_idx in range(3, len(headers) + 1):
                ws.cell(ws.max_row, col_idx).fill = RED_FILL
            continue

        if row_b and not row_a:
            base_row.append("ADDED")
            for col in diff_cols:
                base_row.extend(["", row_b.get(col, "")])
            ws.append(base_row)
            for col_idx in range(3, len(headers) + 1):
                ws.cell(ws.max_row, col_idx).fill = GREEN_FILL
            continue

        # Present in both — compare cell by cell
        data_cells: list[str] = []
        changed_flags: list[bool] = []
        for col in diff_cols:
            val_a = row_a.get(col, "")
            val_b = row_b.get(col, "")
            data_cells.extend([val_a, val_b])
            changed_flags.append(val_a != val_b)

        status = "CHANGED" if any(changed_flags) else ""
        base_row.append(status)
        ws.append(base_row + data_cells)

        excel_row  = ws.max_row
        col_pointer = 3
        for changed in changed_flags:
            if changed:
                ws.cell(excel_row, col_pointer).fill     = YELLOW_FILL
                ws.cell(excel_row, col_pointer + 1).fill = YELLOW_FILL
            col_pointer += 2

    # Auto column width
    for col in ws.columns:
        max_len = max((len(str(cell.value)) for cell in col if cell.value), default=0)
        ws.column_dimensions[col[0].column_letter].width = min(max_len + 2, 40)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
