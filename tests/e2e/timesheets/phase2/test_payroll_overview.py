"""
Phase 2 — Payroll overview, preview, submit, and download reports.

Run this 4-5 hours after Phase 1, once the payroll overview is ready.

How to select which job to run:
  - Interactive (local): a numbered menu is shown at startup
  - Automated (CI):      set env var  PAYROLL_RUN_ID=<run_id>

Steps:
  8.  Authenticate + navigate to Payroll Overview
  8c. Wait for + verify employee names (up to 10 attempts)
  9.  Navigate to Payroll Preview and submit
  10. Download reports (Payroll Paycheck, Cash Requirement, Paystub)
"""

from __future__ import annotations

import json
import os
import re
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Optional

import pytest
from playwright.sync_api import Page, expect

from fixtures.environments.environment_config import get_base_url
from utils.base.base_test import BaseTest
from utils.helpers.navigation_helper import NavigationHelper

from tests.e2e.timesheets.shared.helpers import (
    PAYROLL_TYPE,
    _normalize_date,
    select_pay_period_in_overview,
)
from tests.e2e.timesheets.shared.job_store import prompt_job_selection, mark_complete, mark_failed
from tests.e2e.timesheets.shared.timesheet_loader import load_timesheet_data, TimesheetUploadConfig


# ── Select the job at module load time ────────────────────────────────────────
# (runs once when pytest collects this file)
print("\nPhase 2 — selecting payroll job...")
_SELECTED_JOB: dict = prompt_job_selection()
print(f"Phase 2 — job selected: run_id={_SELECTED_JOB['run_id']}\n")

# ── Load timesheet data for employee verification ─────────────────────────────
print("Phase 2 — loading timesheet data for employee name verification...")
_TIMESHEET_CONFIG: TimesheetUploadConfig = load_timesheet_data()
print("Phase 2 — initialization complete\n")


# ============================================================================
# TEST
# ============================================================================

class TestPayrollOverview:

    @pytest.fixture(autouse=True)
    def setup(self, page: Page):
        self.navigation = NavigationHelper(page)

    def test_payroll_overview_and_download(self, page: Page):
        job              = _SELECTED_JOB
        timesheet_config = _TIMESHEET_CONFIG
        run_id           = job["run_id"]

        print(f"\n{'=' * 80}")
        print("PHASE 2 — Payroll Overview, Preview & Download")
        print(f"  run_id    : {run_id}")
        print(f"  username  : {job['username']}")
        print(f"  period    : {job['pay_period_start']} to {job['pay_period_end']}")
        print(f"{'=' * 80}\n")

        try:
            self._run(page, job, timesheet_config, run_id)
            mark_complete(run_id)
        except Exception as exc:
            mark_failed(run_id, str(exc))
            raise

    # ------------------------------------------------------------------

    def _run(
        self,
        page: Page,
        job: dict,
        timesheet_config: TimesheetUploadConfig,
        run_id: str,
    ) -> None:

        # --------------------------------------------------------------------
        # STEP 8: Authenticate + go to Payroll Overview
        # --------------------------------------------------------------------
        print("\nStep 8: Authenticate and navigate to Payroll Overview")
        print("-" * 40)

        page.goto(get_base_url())
        page.wait_for_load_state("domcontentloaded")
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(3000)

        BaseTest(page).v3_perform_authentication(job["username"], job["password"])
        print("[OK] Authentication completed")

        # Navigate directly to payroll overview
        overview_url = get_base_url().rstrip("/") + "/payroll/overview"
        page.goto(overview_url)
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(3000)
        print(f"[OK] Navigated to Payroll Overview: {overview_url}\n")

        # --------------------------------------------------------------------
        # STEP 8c: Select pay period + verify employee names
        #          Retry up to 10 times (4 min wait between each).
        # --------------------------------------------------------------------
        print("\nStep 8c: Select Pay Period & Verify Employee Names")
        print("-" * 40)
        print(f"   Checking {len(timesheet_config.users)} user(s) — up to 10 attempts x 4 min")

        _MAX_ATTEMPTS    = 10
        _WAIT_MS         = 240_000   # 4 minutes per retry
        _all_found       = False
        matched_pay_period: Optional[tuple[str, str]] = None

        for _attempt in range(1, _MAX_ATTEMPTS + 1):
            print(f"\n   Attempt {_attempt}/{_MAX_ATTEMPTS}: waiting for pay period...")
            _attempt_passed = True

            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(3000)

            try:
                matched_pay_period = select_pay_period_in_overview(
                    page,
                    job["pay_period_start"],
                    job["pay_period_end"],
                    pay_type=PAYROLL_TYPE,
                )
            except RuntimeError as _e:
                print(f"   [WARN] Pay period not available yet: {_e}")
                _attempt_passed = False
                if _attempt < _MAX_ATTEMPTS:
                    print(f"   [INFO] Waiting {_WAIT_MS // 60000} min then refreshing...")
                    page.wait_for_timeout(_WAIT_MS)
                    page.reload()
                continue

            page.wait_for_timeout(2000)

            # Verify employee names
            for _idx, user in enumerate(timesheet_config.users):
                first_name = user.first_name.strip()
                last_name  = user.last_name.strip()
                base_locator   = page.locator(f'div[data-testid="employee-name-{first_name}"]')
                full_name_text = f"{last_name}, {first_name}"
                count = base_locator.count()
                locator = (
                    base_locator.filter(has_text=full_name_text)
                    if count > 1
                    else base_locator
                )
                # First employee gets the full timeout; rest are fast once data loads
                _timeout = _WAIT_MS if _idx == 0 else 5_000
                try:
                    locator.wait_for(state="visible", timeout=_timeout)
                    print(f"   [OK] Found: {full_name_text}")
                except Exception:
                    print(f"   [WARN] Not found: {full_name_text}")
                    _attempt_passed = False
                    break

            if _attempt_passed:
                _all_found = True
                print(f"   [OK] All employees found on attempt {_attempt}")
                break

            if _attempt < _MAX_ATTEMPTS:
                print("   [INFO] Refreshing and re-selecting pay period...")
                page.reload()
                page.wait_for_load_state("networkidle")
                page.wait_for_timeout(3000)
                try:
                    matched_pay_period = select_pay_period_in_overview(
                        page,
                        job["pay_period_start"],
                        job["pay_period_end"],
                        pay_type=PAYROLL_TYPE,
                    )
                except RuntimeError:
                    pass
                page.wait_for_timeout(2000)

        if _all_found:
            print("[OK] Employee name verification done\n")
        else:
            print("[WARN] Employee names not confirmed after all attempts — continuing\n")

        # --------------------------------------------------------------------
        # STEP 9: Payroll Preview + Submit
        # --------------------------------------------------------------------
        print("\nStep 9: Navigate to Payroll Preview")
        print("-" * 40)

        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(10000)
        print("[OK] Payroll Overview page loaded")

        preview_button = page.get_by_test_id("payroll-overview-preview-button")
        preview_button.wait_for(state="visible", timeout=10000)
        preview_button.click()
        print("[OK] Clicked Preview button")

        start_payroll_button = page.get_by_text("Start Payroll")
        try:
            start_payroll_button.wait_for(state="visible", timeout=30_000)
            start_payroll_button.click()
            print("[OK] Clicked Start Payroll")
        except Exception:
            print("[INFO] Start Payroll button not shown (skipped)")

        page.wait_for_url(re.compile(r"/payroll/preview"), timeout=120000)
        print("[OK] Navigated to Payroll Preview page")

        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(3000)

        preview_submit_button = page.get_by_test_id("preview-payroll-submit-button")
        expect(preview_submit_button).to_be_visible(timeout=30_000)
        preview_submit_button.click()
        print("[OK] Submitted payroll preview")

        submit_payroll_buttons = page.locator('//button[normalize-space()="Submit Payroll"]')
        expect(submit_payroll_buttons).to_have_count(2, timeout=10000)
        submit_payroll_buttons.nth(1).click()
        print("[OK] Confirmed Submit Payroll in modal")

        page.wait_for_timeout(5000)

        close_button_submit = page.locator('//button[normalize-space()="Close"]')
        close_button_submit.wait_for(state="visible", timeout=30000)
        close_button_submit.click()
        print("[OK] Closed submission modal")

        # Navigate to payroll history
        payroll_menu = page.get_by_test_id("nav-payroll-menu")
        payroll_menu.wait_for(state="visible", timeout=10000)
        payroll_menu.click()

        payroll_history = page.get_by_test_id("nav-payroll-history")
        payroll_history.wait_for(state="visible", timeout=10000)
        payroll_history.click()

        page.wait_for_timeout(3000)
        print("[OK] Payroll history page loaded")

        # Select the pay period in history
        select_pay_period_button = page.get_by_role("button", name="Select the pay period")
        expect(select_pay_period_button).to_be_visible(timeout=120_000)
        select_pay_period_button.click()
        print("[OK] Clicked Select the pay period button")

        target_date  = _normalize_date(datetime.strptime(job["pay_period_start"], "%Y-%m-%d").date())
        found_period = False
        max_attempts = 10

        for attempt in range(1, max_attempts + 1):
            print(f"[INFO] Attempt {attempt}/{max_attempts}")
            menu_items = page.get_by_role("menuitem")
            count = menu_items.count()

            for i in range(count):
                item = menu_items.nth(i)
                text = item.text_content() or ""

                if f"({PAYROLL_TYPE})" not in text:
                    continue

                match = re.search(r"(\d{1,2} \w{3} \d{4}) - (\d{1,2} \w{3} \d{4})", text)
                if not match:
                    continue

                try:
                    start = _normalize_date(datetime.strptime(match.group(1), "%d %b %Y").date())
                    end   = _normalize_date(datetime.strptime(match.group(2), "%d %b %Y").date())
                except ValueError:
                    continue

                if start <= target_date <= end:
                    item.click()
                    print(f"[OK] Selected matching period: {text}")
                    found_period = True
                    break

            if found_period:
                break

            view_more_button = page.get_by_role("menuitem", name="View More")
            if view_more_button.count() > 0:
                before = menu_items.count()
                view_more_button.click()
                print("[INFO] Clicked View More")
                wait_attempts = 0
                while menu_items.count() <= before and wait_attempts < 20:
                    page.wait_for_timeout(500)
                    wait_attempts += 1
            else:
                print("[WARN] No more items to load")
                break

        if not found_period:
            raise RuntimeError(
                f"No matching {PAYROLL_TYPE} period found for {job['pay_period_start']}"
            )

        # --------------------------------------------------------------------
        # STEP 10: Download Reports
        # --------------------------------------------------------------------
        print("\nStep 10: Download Reports")
        print("-" * 40)

        page.wait_for_timeout(7000)

        download_dir = os.environ.get("REPORT_DOWNLOAD_DIR") or str(
            Path(__file__).parents[5]
            / "data-driven-files"
            / "timesheets"
            / "downloads"
            / datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        )
        os.makedirs(download_dir, exist_ok=True)
        print(f"[OK] Download directory: {download_dir}")

        # Build period suffix for filenames
        if matched_pay_period:
            _pp_start, _pp_end = matched_pay_period
        else:
            _pp_start = job["pay_period_start"]
            _pp_end   = job["pay_period_end"]
        _period_suffix = f"_{_pp_start}_to_{_pp_end}"
        print(f"   Period suffix: {_period_suffix}")

        with open(os.path.join(download_dir, "period_suffix.txt"), "w", encoding="utf-8") as _psf:
            _psf.write(_period_suffix)

        download_button = page.locator("//button[normalize-space()='Download']")
        expect(download_button).to_be_visible(timeout=30_000)

        # --- Payroll Paycheck ---
        paycheck_item  = page.locator("//li[normalize-space()='Payroll Paycheck']")
        paycheck_buffer: Optional[bytes] = None

        for attempt in range(1, 10):
            download_button.click()
            expect(paycheck_item).to_be_visible(timeout=15_000)
            with page.expect_response(
                lambda r: "get-payroll-paychecks" in r.url, timeout=30_000
            ) as paycheck_info:
                paycheck_item.click()

            paycheck_response = paycheck_info.value
            if paycheck_response.status == 200:
                paycheck_buffer = paycheck_response.body()
                print(f"[OK] Payroll Paycheck ready on attempt {attempt}")
                break

            print(f"[INFO] Payroll Paycheck not ready ({paycheck_response.status}), retrying... ({attempt}/9)")
            page.wait_for_timeout(120_000)

        if paycheck_buffer is None:
            raise RuntimeError("Payroll Paycheck failed to download after all attempts")

        paycheck_path = os.path.join(download_dir, f"payroll_paycheck{_period_suffix}.pdf")
        with open(paycheck_path, "wb") as f:
            f.write(paycheck_buffer)
        print(f"[OK] Payroll Paycheck downloaded: {paycheck_path}")

        # --- Cash Requirement ---
        download_button.click()
        cash_item = page.locator("//li[normalize-space()='Cash Requirement']")
        expect(cash_item).to_be_visible(timeout=15_000)

        with page.expect_response(
            lambda r: "get-cash-requirement" in r.url and r.status == 200,
            timeout=240_000,
        ) as cash_info:
            cash_item.click()

        cash_buffer = cash_info.value.body()
        cash_path   = os.path.join(download_dir, f"cash_requirement{_period_suffix}.pdf")
        with open(cash_path, "wb") as f:
            f.write(cash_buffer)
        print(f"[OK] Cash Requirement downloaded: {cash_path}")

        # --- Paystub ---
        download_button.click()
        paystub_item = page.locator("//li[normalize-space()='Paystub']")
        expect(paystub_item).to_be_visible(timeout=15_000)

        with page.expect_response(
            lambda r: "get-payroll-paystubs" in r.url and r.status == 200,
            timeout=240_000,
        ) as paystub_info:
            paystub_item.click()

        paystub_buffer = paystub_info.value.body()
        paystub_path   = os.path.join(download_dir, f"paystub{_period_suffix}.pdf")
        with open(paystub_path, "wb") as f:
            f.write(paystub_buffer)
        print(f"[OK] Paystub downloaded: {paystub_path}")

        print(f"\n[OK] All reports downloaded to: {download_dir}\n")

        # Save tag summary
        tag_counter      = Counter(row.tag for row in timesheet_config.rows if row.tag)
        tag_summary_path = os.path.join(download_dir, "tag_summary.json")
        with open(tag_summary_path, "w", encoding="utf-8") as _tf:
            json.dump(dict(tag_counter), _tf, indent=2)
        print(f"[OK] Tag summary saved: {tag_summary_path}")

        # --------------------------------------------------------------------
        # SUMMARY
        # --------------------------------------------------------------------
        print(f"\n{'=' * 80}")
        print("PHASE 2 COMPLETE")
        print(f"{'=' * 80}")
        print(f"  run_id       : {run_id}")
        print(f"  username     : {job['username']}")
        print(f"  period       : {_pp_start} to {_pp_end}")
        print(f"  downloads    : {download_dir}")
        print(f"  total rows   : {len(timesheet_config.rows)}")
        print(f"  users        : {len(timesheet_config.users)}")
        for idx, u in enumerate(timesheet_config.users, start=1):
            print(f"    [{idx}] {u.first_name} {u.last_name} (ID: {u.emp_id})")
        print(f"{'=' * 80}\n")
