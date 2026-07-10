"""
Phase 1 - Upload timesheet Excel and push to payroll.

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

import pytest
from playwright.sync_api import Page, expect

from fixtures.environments.environment_config import get_base_url
from utils.base.base_test import BaseTest
from utils.helpers.navigation_helper import NavigationHelper

from tests.e2e.timesheets.shared.timesheet_loader import (
    load_timesheet_data,
    load_credentials,
    TimesheetUploadConfig,
)
from tests.e2e.timesheets.shared.helpers import navigate_to_week
from tests.e2e.timesheets.shared.job_store import write_job
from tests.e2e.timesheets.multistep.runner import run_multistep_modules
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError


# Every company uploads through the same (first) "Upload" button — whatever
# file is present at timesheet_upload.xlsx gets uploaded as-is, regardless of
# its column schema.
UPLOAD_BUTTON = 1


print("Phase 1 - loading timesheet data and credentials...")
_TIMESHEET_CONFIG: TimesheetUploadConfig = load_timesheet_data()
_CREDENTIALS: dict[str, str] = load_credentials()
print("Phase 1 - initialization complete\n")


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
        print("PHASE 1 - Upload Timesheet & Push to Payroll")
        print(f"{'=' * 80}\n")

        # --------------------------------------------------------------------
        # STEP 1: Authentication
        # --------------------------------------------------------------------
        print("\nStep 1: Authentication")
        print("-" * 40)

        page.goto(get_base_url(), timeout=120_000)
        page.wait_for_load_state("domcontentloaded")
        page.wait_for_load_state("networkidle", timeout=120_000)
        page.wait_for_timeout(15000)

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
        page.wait_for_load_state("networkidle", timeout=120_000)
        page.wait_for_timeout(2000)
        print("[OK] Navigated to Timesheets page\n")

        # --------------------------------------------------------------------
        # STEP 3: Open Upload Modal
        # --------------------------------------------------------------------
        print("\nStep 3: Open Upload Modal")
        print("-" * 40)

        try:
            upload_button = page.locator(
                f"(//button[normalize-space()='Upload'])[{UPLOAD_BUTTON}]"
            )
            upload_button.wait_for(state="visible", timeout=10_000)
        except PlaywrightTimeoutError:
            print(f"[WARN] Upload button at index {UPLOAD_BUTTON} not found - falling back to index 1.")
            upload_button = page.locator("(//button[normalize-space()='Upload'])[1]")
            upload_button.wait_for(state="visible", timeout=60_000)
        
        upload_button.click()

        # Some accounts show an upload-type menu (pick "Timesheet") before the
        # file dropzone appears; others go straight to the dropzone. This
        # isn't tied to any specific company — just handle whichever the UI
        # shows.
        upload_menu_timesheet = page.locator('li[data-testid="upload-menu-timesheet"]')
        used_upload_menu = False
        try:
            upload_menu_timesheet.wait_for(state="visible", timeout=15_000)
            upload_menu_timesheet.click()
            used_upload_menu = True
            print("[OK] Upload menu detected - selected 'Timesheet'")
        except PlaywrightTimeoutError:
            print("[INFO] No upload menu detected - proceeding directly to file upload")

        if used_upload_menu:
            manual_timesheet_option = page.locator(
                '//p[contains(normalize-space(.), "Upload Calculated Hours (Manual Timesheets)")]'
            )
            expect(manual_timesheet_option).to_be_visible(timeout=15_000)
            manual_timesheet_option.click()
            print("[OK] Selected 'Upload Calculated Hours (Manual Timesheets)'")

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
        print("[OK] Clicked upload-next-button - file submitted")

        if used_upload_menu:
            confirm_upload_button = page.locator("//button[normalize-space(.)='Confirm & Upload']")
            try:
                confirm_upload_button.wait_for(state="visible", timeout=60_000)
                confirm_upload_button.click()
                print("[OK] Clicked Confirm & Upload")
            except PlaywrightTimeoutError:
                print("[INFO] Confirm & Upload not found - assuming it isn't needed, proceeding")

        page.wait_for_load_state("networkidle", timeout=120_000)
        page.wait_for_timeout(3000)
        print("[OK] File upload completed\n")

        close_button = page.locator('button[data-testid="close-btn"]')
        try:
            if close_button.is_visible(timeout=5000):
                close_button.click()
                print("[OK] Closed upload modal")
        except Exception:
            pass

        
        page.wait_for_timeout(15000)
        page.reload()
        page.wait_for_load_state("networkidle", timeout=120_000)
        page.wait_for_timeout(60000)
        page.wait_for_selector("div[role='grid']", state="visible", timeout=120_000)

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
        # STEP 5b: Multistep Modules (breaks, meal penalties, travel, PTO)
        # --------------------------------------------------------------------
        company_day = os.environ.get("COMPANY_DAY", "")
        if company_day:
            run_multistep_modules(
                page,
                company_day=company_day,
                target_date=timesheet_config.start_date,
            )
        else:
            print("[WARN] COMPANY_DAY env var not set - skipping multistep modules\n")

        # --------------------------------------------------------------------
        # STEP 6: Bulk Approve All Users
        # --------------------------------------------------------------------
        print("\nStep 6: Bulk Approve All Users")
        print("-" * 40)

        approve_buttons = page.locator('//button[contains(normalize-space(.), "Approve")]')
        expect(approve_buttons.first).to_be_visible(timeout=600_000)
        print(f"[OK] Approve buttons present (count={approve_buttons.count()}) - rows are ready\n")

        first_unchecked = page.locator('svg[data-testid="CheckboxUncheckedIcon"]').first
        expect(first_unchecked).to_be_visible(timeout=15_000)
        first_unchecked.click(force=True)
        print("[OK] Selected all users via header checkbox")

        approve_all_btn = page.locator('li[data-testid="approve-all-button"]')
        expect(approve_all_btn).to_be_visible(timeout=15_000)
        approve_all_btn.click()
        print("[OK] Clicked Approve All")

        # Bulk-approval time scales with employee count (e.g. Friday has ~100),
        # so there's no fixed wait that's safe for every company. The menu
        # stays open (with a blocking backdrop) while approval is processing
        # and closes itself once done — wait for that instead of a timer, with
        # no timeout since we can't predict how long it'll take.
        approve_menu = page.locator('ul[role="menu"]')
        approve_menu.wait_for(state="hidden", timeout=0)
        print("[OK] Bulk approval processed\n")

        # --------------------------------------------------------------------
        # STEP 7: Push to Payroll
        # --------------------------------------------------------------------
        print("\nStep 7: Push to Payroll")
        print("-" * 40)

        payroll_menu_btn = page.locator('button[data-testid="timesheet-payroll-menu-icon"]')
        expect(payroll_menu_btn).to_be_visible(timeout=60_000)
        payroll_menu_btn.click()
        print("[OK] Payroll menu opened")

        push_to_cycle_btn = page.get_by_test_id("push-to-payroll")
        expect(push_to_cycle_btn).to_be_visible(timeout=60_000)
        push_to_cycle_btn.click()
        print("[OK] Clicked Push to Payroll")

        page.wait_for_timeout(240_000)

        # page.wait_for_url("**/payroll/overview**", timeout=30_000)
        # print("[OK] Navigated to payroll overview page")
        # page.wait_for_timeout(10_000)
        # print("[OK] Waited 10 seconds on payroll overview")

        # --- Off-Cycle alternative (commented out) ---
        # push_to_cycle_btn = page.get_by_test_id("push-to-off-cycle-payroll-button")
        # expect(push_to_cycle_btn).to_be_visible(timeout=10_000)
        # push_to_cycle_btn.click()
        # print("[OK] Clicked Push to Off-Cycle Payroll")

        # --------------------------------------------------------------------
        # Write job record - Phase 2 will pick this up
        # --------------------------------------------------------------------
        run_id = write_job(
            username=credentials["username"],
            password=credentials["password"],
            customer_id=credentials["customer_id"],
            company_id=credentials["company_id"],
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

