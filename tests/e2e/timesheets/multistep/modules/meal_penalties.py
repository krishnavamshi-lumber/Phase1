"""
modules/meal_penalties.py
=========================
Multistep module: Add Meal Penalties.

Drive input file suffix : _meal_penalties.xlsx
Expected columns        : Emp Name | Date
"""

from __future__ import annotations

import datetime
import io

import pandas as pd
from playwright.sync_api import Page

from tests.e2e.timesheets.multistep.shared_helpers import select_date_from_calendar

# ── Module contract ───────────────────────────────────────────────────────────
DRIVE_FILENAME_SUFFIX = "_meal_penalties.xlsx"


# ── Data parsing ──────────────────────────────────────────────────────────────

def _parse(file_bytes: bytes) -> list[dict]:
    df = pd.read_excel(io.BytesIO(file_bytes))

    def _norm_date(val) -> str:
        if pd.isna(val):
            raise ValueError("Date value is missing in meal penalties file.")
        if isinstance(val, (datetime.datetime, datetime.date, pd.Timestamp)):
            return pd.to_datetime(val).strftime("%m/%d/%Y")
        val = str(val).strip()
        if not val:
            raise ValueError("Date value is empty after stripping.")
        return pd.to_datetime(val, infer_datetime_format=True).strftime("%m/%d/%Y")

    rows = []
    for _, row in df.iterrows():
        rows.append({
            "emp_name": str(row["Emp Name"]).strip(),
            "date":     _norm_date(row["Date"]),
        })
    return rows


# ── UI actions ────────────────────────────────────────────────────────────────

def _add_meal_penalty(page: Page, emp_name: str, date_str: str) -> None:
    # Search employee
    search = page.locator('input[data-testid="timesheet-search-input"]')
    search.wait_for(state="visible", timeout=10_000)
    search.fill(emp_name)
    page.wait_for_timeout(6000)

    # Click employee row
    page.locator('div[data-testid="timesheet-row-name"]').first.wait_for(state="visible")
    page.locator('div[data-testid="timesheet-row-name"]').first.click()

    # Select date
    select_date_from_calendar(page, date_str)

    # More → Add Meal Penalty
    page.locator('[data-testid="task-details-more-button"]').click()
    page.locator('[data-testid="menu-item-add-meal-penalty"]').click()

    # Save
    page.locator('button[data-testid="shift-details-save-button"]').click()
    page.wait_for_timeout(15_000)

    # Clear search
    search.clear()


# ── Module entry point ────────────────────────────────────────────────────────

def run(page: Page, file_bytes: bytes) -> None:
    """Execute the Meal Penalties module."""
    rows = _parse(file_bytes)
    print(f"   [meal_penalties] {len(rows)} row(s) to process")

    for i, row in enumerate(rows, 1):
        print(f"   [{i}/{len(rows)}] {row['emp_name']} | {row['date']}")
        _add_meal_penalty(page, row["emp_name"], row["date"])