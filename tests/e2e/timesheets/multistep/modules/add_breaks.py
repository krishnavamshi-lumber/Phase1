"""
modules/add_breaks.py
=====================
Multistep module: Add Breaks (Meal / Rest).

Drive input file suffix : _break.xlsx
Expected columns        : Emp Name | Date | breaktype
"""

from __future__ import annotations

import datetime
import io

import pandas as pd
from playwright.sync_api import Page

from tests.e2e.timesheets.multistep.shared_helpers import select_date_from_calendar

# ── Module contract ───────────────────────────────────────────────────────────
DRIVE_FILENAME_SUFFIX = "_break.xlsx"


# ── Data parsing ──────────────────────────────────────────────────────────────

def _parse(file_bytes: bytes) -> list[dict]:
    df = pd.read_excel(io.BytesIO(file_bytes))

    def _norm_date(val) -> str:
        if pd.isna(val):
            raise ValueError("Date value is missing in breaks file.")
        if isinstance(val, (datetime.datetime, datetime.date, pd.Timestamp)):
            return pd.to_datetime(val).strftime("%m/%d/%Y")
        return pd.to_datetime(str(val).strip()).strftime("%m/%d/%Y")

    rows = []
    for _, row in df.iterrows():
        rows.append({
            "emp_name":   str(row["Emp Name"]).strip(),
            "date":       _norm_date(row["Date"]),
            "break_type": str(row["breaktype"]).strip().lower(),
        })
    return rows


# ── UI actions ────────────────────────────────────────────────────────────────

def _add_break(page: Page, emp_name: str, date_str: str, break_type: str) -> None:
    # Search employee
    search = page.locator('input[data-testid="timesheet-search-input"]')
    search.wait_for(state="visible", timeout=10_000)
    search.fill(emp_name)
    page.wait_for_timeout(6000)

    # Click employee row
    row = page.locator('div[data-testid="timesheet-row-name"]').first
    row.wait_for(state="visible")
    row.click()

    # Select date
    select_date_from_calendar(page, date_str)

    # More → Add Break
    page.wait_for_selector(
        '[data-testid="task-details-more-button"]',
        state="visible",
        timeout=120_000,
    )
    page.locator('[data-testid="task-details-more-button"]').click()
    page.locator('li[data-testid="menu-item-add-break"]').click()

    # Break type dropdown
    page.locator('button[data-testid="break-type-select"]').click()

    if break_type == "meal":
        option = page.locator('p[data-testid="meal-break-option"]')
    elif break_type == "rest":
        option = page.locator('p[data-testid="rest-break-option"]')
    else:
        raise ValueError(f"Unknown break type: '{break_type}'. Expected 'meal' or 'rest'.")

    option.wait_for(state="visible", timeout=5_000)
    option.click()

    # Save
    page.locator('button[data-testid="shift-details-save-button"]').click()
    page.wait_for_timeout(40_000)

    # Clear search
    search.fill("")


# ── Module entry point ────────────────────────────────────────────────────────

def run(page: Page, file_bytes: bytes) -> None:
    rows = _parse(file_bytes)
    print(f"   [add_breaks] {len(rows)} row(s) to process")

    for i, row in enumerate(rows, 1):
        print(f"   [{i}/{len(rows)}] {row['emp_name']} | {row['date']} | {row['break_type']}")
        _add_break(page, row["emp_name"], row["date"], row["break_type"])
