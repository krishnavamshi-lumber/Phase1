"""
modules/leave_request.py
========================
Multistep module: Create Leave Requests (PTO).

Drive input file suffix : _pto.xlsx
Expected columns        : Emp Name | leave category | start date | end date

Note: This module navigates away from the Timesheets page (to Time Off).
      The runner always navigates back after this module completes.
"""

from __future__ import annotations

import io

import pandas as pd
from playwright.sync_api import Page

# ── Module contract ───────────────────────────────────────────────────────────
DRIVE_FILENAME_SUFFIX = "_pto.xlsx"


# ── Data parsing ──────────────────────────────────────────────────────────────

def _parse(file_bytes: bytes) -> list[dict]:
    df = pd.read_excel(io.BytesIO(file_bytes))

    rows = []
    for _, row in df.iterrows():
        rows.append({
            "emp_name":       str(row["Emp Name"]).strip(),
            "leave_category": str(row["leave category"]).strip(),
            "start_date":     str(row["start date"]).replace("-", "/"),
            "end_date":       str(row["end date"]).replace("-", "/"),
        })
    return rows


# ── UI actions ────────────────────────────────────────────────────────────────

def _create_leave_request(
    page: Page,
    emp_name: str,
    leave_category: str,
    start_date: str,
    end_date: str,
) -> None:
    # Navigate to Time Off
    page.locator('div[data-testid="nav-timesheet-menu"]').click()
    page.locator('li[data-testid="nav-timesheet-timeoff"]').click()

    # Create Leave button
    page.get_by_role("button", name="Create Leave").click()

    # Select employee
    first_name = emp_name.split()[0]
    page.locator('div[id="mui-component-select-employee"]').click()
    page.locator('input[placeholder="Search Employee"]').fill(first_name)
    page.wait_for_timeout(5000)  # Wait for search results to populate
    page.locator(f'//p[contains(normalize-space(), "{emp_name}")]').click()

    # Select leave category
    page.locator('div[id="mui-component-select-leave_type"]').click()
    page.locator(f'//li[normalize-space()="{leave_category}"]').click()

    page.wait_for_timeout(10000)  # Wait for 10 second to ensure the form is ready
    page.pause()
    # Fill start and end dates
    date_inputs = page.locator('input[placeholder="MM/DD/YYYY"]')
    date_inputs.nth(0).fill(start_date)
    date_inputs.nth(1).fill(end_date)
    page.keyboard.press("Tab")  # Trigger any on-blur events
    page.wait_for_timeout(10000)  # Wait for 10 second to ensure the form is ready

    # Submit
    page.get_by_role("button", name="Create").click()


# ── Module entry point ────────────────────────────────────────────────────────

def run(page: Page, file_bytes: bytes) -> None:
    """Execute the Leave Request module."""
    rows = _parse(file_bytes)
    print(f"   [leave_request] {len(rows)} row(s) to process")

    for i, row in enumerate(rows, 1):
        print(
            f"   [{i}/{len(rows)}] {row['emp_name']} | "
            f"{row['leave_category']} | {row['start_date']} → {row['end_date']}"
        )
        _create_leave_request(
            page,
            row["emp_name"],
            row["leave_category"],
            row["start_date"],
            row["end_date"],
        )