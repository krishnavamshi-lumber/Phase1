"""
Shared dataclasses and data-loading utilities.
Used by both Phase 1 and Phase 2.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Optional

import openpyxl


# ── Root of the project (4 levels up from this file) ──────────────────────────
# shared/ → timesheets/ → e2e/ → tests/ → root/
_PROJECT_ROOT = Path(__file__).parents[4]


# ============================================================================
# DATACLASSES
# ============================================================================

@dataclass
class TimesheetRow:
    emp_id: str
    first_name: str
    middle_name: str
    last_name: str
    date_worked: str
    earnings_code: str
    hours: str
    project: str
    project_description: str
    task: str
    task_description: str
    cost_code: str
    cost_type: str
    labor_item: str
    labor_item_description: str
    union: str
    card_type: str
    work_status: str
    shift: str
    special_pay: str
    sub_direct: str
    cert: str
    excl_flag: str
    flag2: str
    flag1: str
    end_date: str
    tag: str = ""


@dataclass
class TimesheetUser:
    emp_id: str
    first_name: str
    middle_name: str
    last_name: str


@dataclass
class TimesheetUploadConfig:
    file_path: str
    start_date: str
    end_date: str
    users: list[TimesheetUser]
    rows: list[TimesheetRow]


# ============================================================================
# LOADERS
# ============================================================================

def _str(val) -> str:
    if val is None:
        return ""
    return str(val).strip()


# Different companies' raw timesheet exports name their date column
# differently. We don't require a specific overall schema anymore, but we do
# need *a* date to navigate to the right week, so check each of these.
_DATE_COLUMN_ALIASES = ("Date Worked", "DateWorked", "Clocked In At", "Clocked Out At")
_DATE_CELL_FORMATS = ("%m-%d-%Y", "%m/%d/%Y", "%m-%d-%Y %I:%M %p", "%m/%d/%Y %I:%M %p")


def _parse_date_cell(val) -> str:
    """Best-effort parse of a single cell into 'YYYY-MM-DD', or '' if it isn't a date."""
    if val is None or val == "":
        return ""
    if isinstance(val, (datetime, date)):
        return val.strftime("%Y-%m-%d")
    text = _str(val)
    if re.match(r"^\d{4}-\d{2}-\d{2}$", text):
        return text
    for fmt in _DATE_CELL_FORMATS:
        try:
            return datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return ""


def load_timesheet_data() -> TimesheetUploadConfig:
    file_path = str(
        _PROJECT_ROOT / "data-driven-files" / "timesheets" / "timesheet_upload.xlsx"
    )
    print(f"\n[INFO] Loading timesheet data from: {file_path}")

    if not os.path.exists(file_path):
        raise FileNotFoundError(f"Timesheet Excel file not found at: {file_path}")

    wb = openpyxl.load_workbook(file_path, data_only=True)
    ws = wb.active

    headers = [_str(cell.value) for cell in next(ws.iter_rows(min_row=1, max_row=1))]

    def col(row_values: dict, *names: str) -> str:
        for name in names:
            if name in row_values:
                return _str(row_values[name])
        return ""

    # Different companies' exports use different date-column names. We no
    # longer require a specific overall schema (e.g. "Emp ID") to accept the
    # file — the upload itself just attaches the raw file — but Step 5
    # (navigate_to_week) still needs a target date, so scan every row for
    # whichever of these columns actually exists in this file.
    date_columns = [c for c in _DATE_COLUMN_ALIASES if c in headers]
    all_dates: list[str] = []

    rows: list[TimesheetRow] = []
    for excel_row in ws.iter_rows(min_row=2, values_only=True):
        raw: dict[str, object] = {h: v for h, v in zip(headers, excel_row)}

        for date_col in date_columns:
            parsed = _parse_date_cell(raw.get(date_col))
            if parsed:
                all_dates.append(parsed)

        if not _str(raw.get("Emp ID") or raw.get("EmpID")):
            continue

        dw_raw = raw.get("Date Worked") or raw.get("DateWorked") or ""
        if isinstance(dw_raw, (datetime, date)):
            date_worked = dw_raw.strftime("%Y-%m-%d")
        else:
            date_worked = _str(dw_raw)

        ed_raw = raw.get("End Date") or raw.get("EndDate") or ""
        if isinstance(ed_raw, (datetime, date)):
            end_date_val = ed_raw.strftime("%Y-%m-%d")
        else:
            end_date_val = _str(ed_raw)

        tag_val = col(raw, "Tag") or "Untagged"

        rows.append(
            TimesheetRow(
                emp_id=col(raw, "Emp ID", "EmpID"),
                first_name=col(raw, "First Name", "FirstName"),
                middle_name=col(raw, "Middle Name", "MiddleName"),
                last_name=col(raw, "Last Name", "LastName"),
                date_worked=date_worked,
                earnings_code=col(raw, "Earnings Code", "EarningsCode"),
                hours=col(raw, "Hours"),
                project=col(raw, "Project"),
                project_description=col(raw, "Project Description", "ProjectDescription"),
                task=col(raw, "Task"),
                task_description=col(raw, "Task Description", "TaskDescription"),
                cost_code=col(raw, "Cost Code", "CostCode"),
                cost_type=col(raw, "Cost Type", "CostType"),
                labor_item=col(raw, "Labor Item", "LaborItem"),
                labor_item_description=col(raw, "Labor item Description", "LaborItemDescription"),
                union=col(raw, "Union"),
                card_type=col(raw, "Card Type", "CardType"),
                work_status=col(raw, "Work Status", "WorkStatus"),
                shift=col(raw, "Shift"),
                special_pay=col(raw, "Special Pay", "SpecialPay"),
                sub_direct=col(raw, "SubDirect"),
                cert=col(raw, "Cert"),
                excl_flag=col(raw, "ExclFlag"),
                flag2=col(raw, "Flag2"),
                flag1=col(raw, "Flag1"),
                end_date=end_date_val,
                tag=tag_val,
            )
        )

    if not all_dates:
        raise ValueError(
            "No dates found in any recognized date column "
            f"({', '.join(_DATE_COLUMN_ALIASES)}) — cannot determine the target week."
        )

    valid_dates = sorted(all_dates)

    user_map: dict[str, TimesheetUser] = {}
    for row in rows:
        if row.emp_id and row.emp_id not in user_map:
            user_map[row.emp_id] = TimesheetUser(
                emp_id=row.emp_id,
                first_name=row.first_name,
                middle_name=row.middle_name,
                last_name=row.last_name,
            )

    config = TimesheetUploadConfig(
        file_path=file_path,
        start_date=valid_dates[0],
        end_date=valid_dates[-1],
        users=list(user_map.values()),
        rows=rows,
    )

    print(f"[INFO] Loaded {len(rows)} rows | {len(config.users)} unique user(s)")
    print(f"[INFO] Date range: {config.start_date} to {config.end_date}\n")
    return config


def load_credentials() -> dict[str, str]:
    cred_path = str(
        _PROJECT_ROOT / "data-driven-files" / "credentials" / "credentials.json"
    )
    print(f"[INFO] Loading credentials from: {cred_path}")

    with open(cred_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    creds = data.get("credentials", {})
    if not creds.get("username") or not creds.get("password"):
        raise ValueError("Invalid credentials structure — expected credentials.username and credentials.password")
    if not creds.get("customer_id") or not creds.get("company_id"):
        raise ValueError("Invalid credentials structure — expected credentials.customer_id and credentials.company_id")

    print("[INFO] Credentials loaded\n")
    return {
        "username":    creds["username"],
        "password":    creds["password"],
        "customer_id": creds["customer_id"],
        "company_id":  creds["company_id"],
    }
