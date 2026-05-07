"""
modules/travel_perdiem.py
=========================
Multistep module: Travel & Per Diem.

Drive input file suffix : _travel_perdiem.xlsx
Expected columns        : Emp Name | Date |
                          Driver (Hours) | Passenger (Hours) | Trailer (Hours) |
                          Driver (Miles) | Passenger (Miles) | Trailer (Miles)
"""

from __future__ import annotations

import datetime
import io

import pandas as pd
from playwright.sync_api import Page

from tests.e2e.timesheets.multistep.shared_helpers import select_date_from_calendar

# ── Module contract ───────────────────────────────────────────────────────────
DRIVE_FILENAME_SUFFIX = "_travel_perdiem.xlsx"


# ── Data parsing ──────────────────────────────────────────────────────────────

def _parse(file_bytes: bytes) -> list[dict]:
    df = pd.read_excel(io.BytesIO(file_bytes))

    def _norm_date(val) -> str:
        if pd.isna(val):
            raise ValueError("Date value is missing in travel per diem file.")
        if isinstance(val, (datetime.datetime, datetime.date, pd.Timestamp)):
            return pd.to_datetime(val).strftime("%m/%d/%Y")
        return pd.to_datetime(str(val).strip()).strftime("%m/%d/%Y")

    rows = []
    for _, row in df.iterrows():
        rows.append({
            "emp_name":        str(row["Emp Name"]).strip(),
            "date":            _norm_date(row["Date"]),
            "driver_hours":    row.get("Driver (Hours)"),
            "passenger_hours": row.get("Passenger (Hours)"),
            "trailer_hours":   row.get("Trailer (Hours)"),
            "driver_miles":    row.get("Driver (Miles)"),
            "passenger_miles": row.get("Passenger (Miles)"),
            "trailer_miles":   row.get("Trailer (Miles)"),
        })
    return rows


# ── UI helpers ────────────────────────────────────────────────────────────────

def _ensure_toggle_on(page: Page, test_id: str) -> None:
    toggle   = page.get_by_test_id(test_id)
    checkbox = toggle.locator("input[type='checkbox']")
    checkbox.wait_for(state="attached")
    if not checkbox.is_checked():
        toggle.click()
        page.wait_for_timeout(500)


def _add_mileage(page: Page, index: int, mtype: str, miles, duration) -> None:
    page.get_by_test_id("add-mileage-button").click()

    page.get_by_test_id("mileage-type-select").nth(index).click()
    page.get_by_role("option", name=mtype).click()

    if pd.notna(miles):
        page.get_by_test_id("mileage-miles-input").nth(index).fill(str(miles))

    if pd.notna(duration):
        page.get_by_test_id("mileage-duration-input").nth(index).fill(str(duration))


def _create_travel_entry(page: Page, row: dict) -> None:
    # Search employee
    search = page.locator('input[data-testid="timesheet-search-input"]')
    search.wait_for(state="visible", timeout=10_000)
    search.fill(row["emp_name"])
    page.wait_for_timeout(6000)

    # Click employee row
    emp = page.locator('div[data-testid="timesheet-row-name"]').first
    emp.wait_for(state="visible")
    emp.click()

    # Select date
    select_date_from_calendar(page, row["date"])

    # Go to Travel tab
    page.locator('button[data-testid="tab-travel"]').click()

    # Enable per-diem and lodging toggles
    _ensure_toggle_on(page, "per-diem-toggle")
    _ensure_toggle_on(page, "lodging-toggle")

    # Add mileage entries
    index = 0
    if pd.notna(row["driver_miles"]) or pd.notna(row["driver_hours"]):
        _add_mileage(page, index, "Driver", row["driver_miles"], row["driver_hours"])
        index += 1
    if pd.notna(row["passenger_miles"]) or pd.notna(row["passenger_hours"]):
        _add_mileage(page, index, "Passenger", row["passenger_miles"], row["passenger_hours"])
        index += 1
    if pd.notna(row["trailer_miles"]) or pd.notna(row["trailer_hours"]):
        _add_mileage(page, index, "Trailer", row["trailer_miles"], row["trailer_hours"])

    # Save
    page.locator('button[data-testid="shift-details-save-button"]').click()

    # Clear search
    search.fill("")


# ── Module entry point ────────────────────────────────────────────────────────

def run(page: Page, file_bytes: bytes) -> None:
    """Execute the Travel Per Diem module."""
    rows = _parse(file_bytes)
    print(f"   [travel_perdiem] {len(rows)} row(s) to process")

    for i, row in enumerate(rows, 1):
        print(f"   [{i}/{len(rows)}] {row['emp_name']} | {row['date']}")
        _create_travel_entry(page, row)