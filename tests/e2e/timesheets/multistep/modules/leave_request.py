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
import re
import datetime

import pandas as pd
from playwright.sync_api import Page

# ── Module contract ───────────────────────────────────────────────────────────
DRIVE_FILENAME_SUFFIX = "_pto.xlsx"


# ── Data parsing ──────────────────────────────────────────────────────────────

def _parse(file_bytes: bytes) -> list[dict]:
    df = pd.read_excel(io.BytesIO(file_bytes))

    def _fmt_date(val) -> str:
        if pd.isna(val):
            raise ValueError("Date value is missing in PTO file.")
        return pd.to_datetime(val).strftime("%m/%d/%Y")

    rows = []
    for _, row in df.iterrows():
        rows.append({
            "emp_name":       str(row["Emp Name"]).strip(),
            "leave_category": str(row["leave category"]).strip(),
            "start_date":     _fmt_date(row["start date"]),
            "end_date":       _fmt_date(row["end date"]),
        })
    return rows


# ── Calendar picker ───────────────────────────────────────────────────────────

def _pick_date(page: Page, nth: int, date_str: str) -> None:
    """Click the nth calendar icon and select the date (MM/DD/YYYY)."""
    target = datetime.datetime.strptime(date_str, "%m/%d/%Y")

    # Click the input itself to open the calendar (it has cursor:pointer and is readonly)
    page.locator('input[placeholder="MM/DD/YYYY"]').nth(nth).click()

    header     = page.locator(".MuiPickersCalendarHeader-label")
    next_month = page.get_by_role("button", name="Next month")
    prev_month = page.get_by_role("button", name="Previous month")
    header.wait_for(state="visible", timeout=10_000)

    target_header = target.strftime("%B %Y")
    target_day    = str(target.day)

    current_text = re.sub(r"\s+", " ", header.text_content()).strip()
    current_date = datetime.datetime.strptime(current_text, "%B %Y")

    diff_months = (
        (target.year - current_date.year) * 12
        + (target.month - current_date.month)
    )
    nav_btn = next_month if diff_months >= 0 else prev_month
    for _ in range(min(abs(diff_months), 36)):
        if header.text_content().strip() == target_header:
            break
        nav_btn.click()

    day_btn = (
        page.locator('button[role="gridcell"]', has_text=target_day)
        .filter(has_not=page.locator(".MuiPickersDay-hiddenDaySpacingFiller"))
        .first
    )
    day_btn.wait_for(state="visible")
    day_btn.click()
    page.wait_for_timeout(500)


# ── UI actions ────────────────────────────────────────────────────────────────

def _create_leave_request(
    page: Page,
    emp_name: str,
    leave_category: str,
    start_date: str,
    end_date: str,
) -> None:
    # Navigate to Time Off
    page.locator('div[data-testid="nav-timesheet-menu"]').click(timeout=60_000)
    page.locator('li[data-testid="nav-timesheet-timeoff"]').click(timeout=60_000)
    page.wait_for_load_state("networkidle", timeout=60_000)

    # Create Leave button
    page.get_by_role("button", name="Create Leave").click(timeout=60_000)

    # Select employee
    first_name = emp_name.split()[0]
    page.locator('div[id="mui-component-select-employee"]').click()
    page.locator('input[placeholder="Search Employee"]').fill(first_name)
    page.wait_for_timeout(5000)
    page.locator(f'//p[contains(normalize-space(), "{emp_name}")]').click()

    # Select leave category
    page.locator('div[id="mui-component-select-leave_type"]').click()
    page.locator(f'//li[normalize-space()="{leave_category}"]').click()

    # Wait until the date inputs are no longer disabled
    page.wait_for_selector(
        'input[placeholder="MM/DD/YYYY"]:not([disabled])',
        timeout=60_000,
    )

    # Pick start and end dates via calendar (click the input to open picker)
    _pick_date(page, 0, start_date)
    _pick_date(page, 1, end_date)
    page.wait_for_timeout(1000)

    # Submit
    page.get_by_role("button", name="Create").click()


# ── Module entry point ────────────────────────────────────────────────────────

def run(page: Page, file_bytes: bytes) -> None:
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
        if i == len(rows):
            print("   [INFO] Last employee — waiting 30s for save to complete...")
            page.wait_for_timeout(30_000)
