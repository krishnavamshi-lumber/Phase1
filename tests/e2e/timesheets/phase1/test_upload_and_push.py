"""
Phase 1 — Upload timesheet Excel and push to payroll.

Steps:
  1. Authenticate
  2. Navigate to Timesheets page
  3. Open upload modal
  4. Upload the Excel file
  5. Navigate to the correct week
  6. Bulk approve all users
  7. Push to payroll

On completion, writes a job record to data-driven-files/jobs/jobs.json
so Phase 2 can pick it up later (after the payroll overview is ready).
"""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

import openpyxl
import pytest
from playwright.sync_api import Page, expect

from fixtures.environments.environment_config import get_base_url
from utils.base.base_test import BaseTest
from utils.helpers.navigation_helper import NavigationHelper

from tests.e2e.timesheets.shared.timesheet_loader import (
    load_timesheet_data,
    load_credentials,
    TimesheetUploadConfig,
    TimesheetUser,
)
from tests.e2e.timesheets.shared.helpers import navigate_to_week
from tests.e2e.timesheets.shared.job_store import write_job
from tests.e2e.timesheets.multistep.runner import run_multistep_modules


# ── Upload button selector ────────────────────────────────────────────────────
# Set to 1 for old format (Emp No / First Name / Last Name columns in Excel)
# Set to 3 for new format (Employee Name column in timesheet_upload_3rdupload.xlsx)
UPLOAD_BUTTON = 3


# ── Button-3 data loader ──────────────────────────────────────────────────────
def _load_timesheet_data_button3() -> TimesheetUploadConfig:
    _PROJECT_ROOT = Path(__file__).parents[4]
    file_path = str(
        _PROJECT_ROOT / "data-driven-files" / "timesheets" / "timesheet_upload_3rdupload.xlsx"
    )
    print(f"\n[INFO] Loading button-3 timesheet data from: {file_path}")

    if not os.path.exists(file_path):
        raise FileNotFoundError(f"Timesheet file not found at: {file_path}")

    wb = openpyxl.load_workbook(file_path, data_only=True)
    ws = wb.active
    assert ws is not None, f"No active sheet in workbook: {file_path}"

    headers = [
        str(cell.value).strip() if cell.value is not None else ""
        for cell in next(ws.iter_rows(min_row=1, max_row=1))
    ]

    DATE_FMT = "%m-%d-%Y %I:%M %p"

    users: list[TimesheetUser] = []
    seen: set[str] = set()
    all_dates: list[datetime] = []

    for excel_row in ws.iter_rows(min_row=2, values_only=True):
        raw = {h: v for h, v in zip(headers, excel_row)}

        emp_name = str(raw.get("Employee Name") or "").strip()
        if not emp_name:
            continue

        parts = emp_name.split(" ", 1)
        first_name = parts[0]
        last_name = parts[1] if len(parts) > 1 else ""

        if emp_name not in seen:
            seen.add(emp_name)
            users.append(
                TimesheetUser(emp_id="", first_name=first_name, middle_name="", last_name=last_name)
            )

        for col_name in ("Clocked In At", "Clocked Out At"):
            val = raw.get(col_name)
            if val:
                if isinstance(val, datetime):
                    all_dates.append(val)
                else:
                    try:
                        all_dates.append(datetime.strptime(str(val).strip(), DATE_FMT))
                    except ValueError:
                        pass

    if not users:
        raise ValueError("No employee data found in button-3 timesheet file")

    if not all_dates:
        raise ValueError("No valid dates found in Clocked In At / Clocked Out At columns")

    start_date = min(all_dates).strftime("%Y-%m-%d")
    end_date = max(all_dates).strftime("%Y-%m-%d")

    print(f"[INFO] Loaded {len(users)} unique user(s)")
    print(f"[INFO] Date range: {start_date} to {end_date}\n")

    return TimesheetUploadConfig(
        file_path=file_path,
        start_date=start_date,
        end_date=end_date,
        users=users,
        rows=[],
    )


# ── Module-level data load ────────────────────────────────────────────────────
print("Phase 1 — loading timesheet data and credentials...")
if UPLOAD_BUTTON == 1:
    _TIMESHEET_CONFIG: TimesheetUploadConfig = load_timesheet_data()
else:
    _TIMESHEET_CONFIG: TimesheetUploadConfig = _load_timesheet_data_button3()
_CREDENTIALS: dict[str, str] = load_credentials()
print("Phase 1 — initialization complete\n")


# ============================================================================
# TEST
# ============================================================================

class TestUploadAndPush:

    @pytest.fixture(autouse=True)
    def setup(self, page: Page):
        self.navigation = NavigationHelper(page)

    def test_upload_and_push_to_payroll(self, page: Page):
        timesheet_config = _TIMESHEET_CONFIG
        credentials      = _CREDENTIALS

        print(f"\n{'=' * 80}")
        print("PHASE 1 — Upload Timesheet & Push to Payroll")
        print(f"{'=' * 80}\n")

        # --------------------------------------------------------------------
        # STEP 1: Authentication
        # --------------------------------------------------------------------
        print("\nStep 1: Authentication")
        print("-" * 40)

        page.goto(get_base_url(), timeout=120_000)
        page.wait_for_load_state("domcontentloaded")
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(3000)

        BaseTest(page).v3_perform_authentication(
            credentials["username"], credentials["password"]
        )
        print("[OK] Authentication completed\n")

        # --------------------------------------------------------------------
        # STEP 2: Navigate to Timesheets Page
        # --------------------------------------------------------------------
        print("\nStep 2: Navigate to Timesheets Page")
        print("-" * 40)

        NavigationHelper(page).go_to_timesheet_page()
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(2000)
        print("[OK] Navigated to Timesheets page\n")

        # --------------------------------------------------------------------
        # STEP 3: Open Upload Modal
        # --------------------------------------------------------------------
        print("\nStep 3: Open Upload Modal")
        print("-" * 40)

        upload_button = page.locator(f"(//button[normalize-space()='Upload'])[{UPLOAD_BUTTON}]")
        expect(upload_button).to_be_visible(timeout=30_000)
        upload_button.click()

        dropzone = page.locator('div[data-testid="file-upload-dropzone"]')
        expect(dropzone).to_be_visible(timeout=30_000)
        print("[OK] Upload modal opened\n")

        # --------------------------------------------------------------------
        # STEP 4: Upload the Excel File
        # --------------------------------------------------------------------
        print("\nStep 4: Upload Excel File")
        print("-" * 40)
        print(f"   File: {timesheet_config.file_path}")

        file_input = dropzone.locator('input[type="file"]')
        file_input.set_input_files(timesheet_config.file_path)
        print("[OK] File attached to input")

        page.wait_for_timeout(2000)

        next_button = page.locator('button[data-testid="upload-next-button"]')
        expect(next_button).to_be_visible(timeout=30_000)
        next_button.click()
        print("[OK] Clicked upload-next-button — file submitted")

        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(3000)
        print("[OK] File upload completed\n")

        close_button = page.locator('button[data-testid="close-btn"]')
        try:
            if close_button.is_visible(timeout=5000):
                close_button.click()
                print("[OK] Closed upload modal")
        except Exception:
            pass

        page.reload()
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(2000)
        page.wait_for_selector("div#grid-header", state="visible", timeout=30_000)

        # --------------------------------------------------------------------
        # STEP 5: Navigate to the Correct Week
        # --------------------------------------------------------------------
        print("\nStep 5: Navigate to the Target Week")
        print("-" * 40)
        print(
            f"   Target date range: "
            f"{timesheet_config.start_date} to {timesheet_config.end_date}"
        )
        navigate_to_week(page, timesheet_config.start_date)
        page.wait_for_timeout(1000)
        print("[OK] Correct week displayed\n")

        # --------------------------------------------------------------------
        # MULTISTEP MODULES
        # Run multistep modules (breaks, meal penalties, travel per diem,
        # leave requests) before bulk approve.
        # Files are fetched from Google Drive — modules with no input file
        # are silently skipped.
        # --------------------------------------------------------------------
        company_day = os.environ.get("COMPANY_DAY", "")
        if company_day:
            run_multistep_modules(
                page,
                company_day=company_day,
                target_date=timesheet_config.start_date,
            )
        else:
            print("[WARN] COMPANY_DAY env var not set — skipping multistep modules\n")

        # --------------------------------------------------------------------
        # STEP 6: Bulk Approve All Users
        # --------------------------------------------------------------------
        print("\nStep 6: Bulk Approve All Users")
        print("-" * 40)

        first_unchecked = page.locator('svg[data-testid="CheckboxUncheckedIcon"]').first
        expect(first_unchecked).to_be_visible(timeout=15_000)
        first_unchecked.click(force=True)
        print("[OK] Selected all users via header checkbox")

        approve_all_btn = page.locator('li[data-testid="approve-all-button"]')
        expect(approve_all_btn).to_be_visible(timeout=15_000)
        approve_all_btn.click()
        print("[OK] Clicked Approve All")

        page.wait_for_timeout(7000)
        print("[OK] Bulk approval processed\n")

        # --------------------------------------------------------------------
        # STEP 7: Push to Payroll
        # --------------------------------------------------------------------
        print("\nStep 7: Push to Payroll")
        print("-" * 40)

        payroll_menu_btn = page.locator('svg[data-testid="timesheet-payroll-menu-icon"]')
        expect(payroll_menu_btn).to_be_visible(timeout=30_000)
        payroll_menu_btn.click()
        print("[OK] Payroll menu opened")

        push_to_cycle_btn = page.get_by_test_id("push-to-payroll")
        expect(push_to_cycle_btn).to_be_visible(timeout=10_000)
        push_to_cycle_btn.click()
        print("[OK] Clicked Push to Payroll")

        page.wait_for_url("**/payroll/overview**", timeout=30_000)
        print("[OK] Navigated to payroll overview page")
        page.wait_for_timeout(10_000)
        print("[OK] Waited 10 seconds on payroll overview")

        # --- Off-Cycle alternative (commented out) ---
        # push_to_cycle_btn = page.get_by_test_id("push-to-off-cycle-payroll-button")
        # expect(push_to_cycle_btn).to_be_visible(timeout=10_000)
        # push_to_cycle_btn.click()
        # print("[OK] Clicked Push to Off-Cycle Payroll")

        # --------------------------------------------------------------------
        # Write job record — Phase 2 will pick this up
        # --------------------------------------------------------------------
        run_id = write_job(
            username=credentials["username"],
            password=credentials["password"],
            pay_period_start=timesheet_config.start_date,
            pay_period_end=timesheet_config.end_date,
            timesheet_file=os.path.basename(timesheet_config.file_path),
        )

        print(f"\n{'=' * 80}")
        print("PHASE 1 COMPLETE")
        print(f"  run_id           : {run_id}")
        print(f"  username         : {credentials['username']}")
        print(f"  pay_period_start : {timesheet_config.start_date}")
        print(f"  pay_period_end   : {timesheet_config.end_date}")
        print(f"  timesheet_file   : {os.path.basename(timesheet_config.file_path)}")
        print(f"\n  Run Phase 2 after the payroll overview is ready (usually 4-5 hrs).")
        print(f"  Set PAYROLL_RUN_ID={run_id} to skip the interactive menu.")
        print(f"{'=' * 80}\n")
