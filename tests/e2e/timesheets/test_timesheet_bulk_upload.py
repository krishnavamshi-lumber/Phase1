"""
Timesheet Bulk Upload — Data-Driven test.
Mirrors: tests/e2e/timesheets/timesheet_bulk_upload.spec.ts
"""

from __future__ import annotations

import json
import os
import re
import time
from collections import Counter  # wordcloud update code
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Optional

import openpyxl
import pytest
from playwright.sync_api import Page, expect

from fixtures.environments.environment_config import get_base_url
from utils.base.base_test import BaseTest
from utils.helpers.navigation_helper import NavigationHelper


# ============================================================================
# INTERFACES  (dataclasses mirror the TS interfaces)
# ============================================================================

PAYROLL_TYPE = "Regular"  # or "Off Cycle" — wordcloud update code: set default payroll type for period selection

@dataclass
class TimesheetRow:
    emp_id: str
    first_name: str
    middle_name: str
    last_name: str
    date_worked: str          # yyyy-MM-dd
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
    tag: str = ""  # wordcloud update code — test scenario tag (e.g. Regular_Hours, Overtime)


@dataclass
class TimesheetUser:
    emp_id: str
    first_name: str
    middle_name: str
    last_name: str


@dataclass
class TimesheetUploadConfig:
    file_path: str
    start_date: str   # lowest date from Date Worked column (yyyy-MM-dd)
    end_date: str     # highest date from Date Worked column (yyyy-MM-dd)
    users: list[TimesheetUser]
    rows: list[TimesheetRow]


# ============================================================================
# DATA LOADING  (synchronous — module load time, mirrors TS module-level calls)
# ============================================================================

def _str(val) -> str:
    """Convert a cell value to a stripped string, returning '' for None."""
    if val is None:
        return ""
    return str(val).strip()


def load_timesheet_data() -> TimesheetUploadConfig:
    file_path = str(
        Path(__file__).parents[3]
        / "data-driven-files"
        / "timesheets"
        / "timesheet_upload.xlsx"
    )
    print(f"\n📂 Loading timesheet data from: {file_path}")

    if not os.path.exists(file_path):
        raise FileNotFoundError(f"Timesheet Excel file not found at: {file_path}")

    wb = openpyxl.load_workbook(file_path, data_only=True)
    ws = wb.active

    # Read header row
    headers = [_str(cell.value) for cell in next(ws.iter_rows(min_row=1, max_row=1))]

    def col(row_values: dict, *names: str) -> str:
        for name in names:
            if name in row_values:
                return _str(row_values[name])
        return ""

    rows: list[TimesheetRow] = []
    for excel_row in ws.iter_rows(min_row=2, values_only=True):
        raw: dict[str, object] = {h: v for h, v in zip(headers, excel_row)}

        # Skip completely blank rows (e.g. trailing empty rows in the Excel)
        if not _str(raw.get("Emp ID") or raw.get("EmpID")):
            continue

        # Handle openpyxl date cells — they may come back as datetime objects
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

        # wordcloud update code — read Tag column for test scenario grouping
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
                tag=tag_val,  # wordcloud update code
            )
        )

    if not rows:
        raise ValueError("Timesheet Excel file is empty or has no data rows")

    # Derive date range
    date_pattern = re.compile(r"^\d{4}-\d{2}-\d{2}$")
    valid_dates = sorted(r.date_worked for r in rows if r.date_worked and date_pattern.match(r.date_worked))

    if not valid_dates:
        raise ValueError('No valid dates found in "Date Worked" column (expected yyyy-MM-dd format)')

    start_date = valid_dates[0]
    end_date = valid_dates[-1]

    # Derive unique users (by emp_id — preserving insertion order)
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
        start_date=start_date,
        end_date=end_date,
        users=list(user_map.values()),
        rows=rows,
    )

    print(f"✅ Loaded {len(rows)} rows | {len(config.users)} unique user(s)")
    print(f"   Date range: {start_date} → {end_date}\n")
    return config


def load_credentials() -> dict[str, str]:
    cred_path = str(
        Path(__file__).parents[3]
        / "data-driven-files"
        / "credentials"
        / "credentials.json"
    )
    print(f"📂 Loading credentials from: {cred_path}")

    with open(cred_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    creds = data.get("credentials", {})
    if not creds.get("username") or not creds.get("password"):
        raise ValueError("Invalid credentials structure")

    print("✅ Credentials loaded\n")
    return {"username": creds["username"], "password": creds["password"]}


# ============================================================================
# MODULE-LEVEL DATA LOAD  (mirrors TS module-level execution)
# ============================================================================

print("🔄 INITIALIZING TIMESHEET UPLOAD TEST DATA...")
_TIMESHEET_CONFIG: TimesheetUploadConfig = load_timesheet_data()
_CREDENTIALS: dict[str, str] = load_credentials()
print("✅ Initialization complete\n")


# ============================================================================
# HELPERS
# ============================================================================

MONTHS: dict[str, str] = {
    "Jan": "01", "Feb": "02", "Mar": "03", "Apr": "04",
    "May": "05", "Jun": "06", "Jul": "07", "Aug": "08",
    "Sep": "09", "Oct": "10", "Nov": "11", "Dec": "12",
}


def ui_text_to_date_str(month_str: str, day_str: str, year_str: str) -> Optional[str]:
    """
    Convert "Mon DD YYYY" parts → yyyy-MM-dd string.
    Mirrors: uiTextToDateStr() in the TS spec.
    """
    month = MONTHS.get(month_str)
    if not month:
        return None
    return f"{year_str}-{month}-{day_str.zfill(2)}"


def get_current_displayed_week_start_str(page: Page) -> Optional[str]:
    """
    Parse the displayed date range from the timesheet header.
    Mirrors: getCurrentDisplayedWeekStartStr() in the TS spec.
    """
    try:
        range_display = page.get_by_test_id("timesheet-date-range-display")
        texts = range_display.locator("p").all_text_contents()

        print(f"   🔍 Raw UI date texts: {texts}")

        # texts[0] = "Mar 18-"  → start of week
        # texts[1] = "Mar 24,"  → end of week
        # texts[2] = "2026"     → year
        year = re.sub(r"\D", "", (texts[2] or "").strip())
        start_match = re.match(r"^([A-Za-z]+)\s+(\d+)", (texts[0] or "").strip())

        if not start_match or not year:
            return None

        return ui_text_to_date_str(start_match.group(1), start_match.group(2), year)
    except Exception:
        return None


def is_target_date_in_displayed_week(page: Page, target_date_str: str) -> bool:
    """
    Check whether the target date falls inside the currently displayed week.
    Mirrors: isTargetDateInDisplayedWeek() in the TS spec.
    """
    try:
        range_display = page.get_by_test_id("timesheet-date-range-display")
        texts = range_display.locator("p").all_text_contents()

        year = re.sub(r"\D", "", (texts[2] or "").strip())
        start_match = re.match(r"^([A-Za-z]+)\s+(\d+)", (texts[0] or "").strip())
        end_match = re.match(r"^([A-Za-z]+)\s+(\d+)", (texts[1] or "").strip())

        if not start_match or not end_match or not year:
            return False

        week_start = ui_text_to_date_str(start_match.group(1), start_match.group(2), year)
        week_end = ui_text_to_date_str(end_match.group(1), end_match.group(2), year)

        if not week_start or not week_end:
            return False

        print(f"   📆 Displayed week: {week_start} → {week_end} | Looking for: {target_date_str}")
        return week_start <= target_date_str <= week_end
    except Exception:
        return False


def navigate_to_week(page: Page, target_date_str: str) -> None:
    """
    Navigate the timesheet week view so the displayed week contains target_date_str.
    Mirrors: navigateToWeek() in the TS spec.
    """
    print(f"   🗓️  Navigating to week containing: {target_date_str}")

    for _ in range(52):
        in_week = is_target_date_in_displayed_week(page, target_date_str)
        if in_week:
            print("   ✅ Correct week is already displayed")
            return

        current_week_start_str = get_current_displayed_week_start_str(page)
        if not current_week_start_str:
            print("   ⚠️  Could not parse displayed week — skipping navigation")
            return

        if target_date_str > current_week_start_str:
            page.get_by_test_id("timesheet-date-next-button").click()
            print(f"   ➡️  Clicked Next (current: {current_week_start_str})")
        else:
            page.get_by_test_id("timesheet-date-prev-button").click()
            print(f"   ⬅️  Clicked Prev (current: {current_week_start_str})")

        page.wait_for_timeout(800)

    print("   ⚠️  Max navigation iterations reached — proceeding anyway")


def _normalize_date(d: date) -> date:
    """Return a naive date with no time component. Mirrors normalize() in TS spec."""
    return date(d.year, d.month, d.day)


def _fmt_for_pay_period(date_str: str) -> str:
    """Convert '2026-03-13' → '13 Mar 2026' (matches payroll overview dropdown format)."""
    dt = datetime.strptime(date_str, "%Y-%m-%d")
    return f"{dt.day:02d} {dt.strftime('%b')} {dt.year}"


def select_pay_period_in_overview(
    page: Page,
    start_date_str: str,
    end_date_str: str,
    pay_type: str = PAYROLL_TYPE,
    # pay_type: str = "Regular",
) -> Optional[tuple[str, str]]:
    """
    Select the pay period on the Payroll Overview page.

    The Excel date range (e.g. 16 Mar - 18 Mar) may be shorter than the full
    payroll week (e.g. 15 Mar - 21 Mar), so we do NOT match exact dates.
    Instead we check that start_date_str falls WITHIN the item's date range,
    and that the item has the correct pay_type suffix (e.g. "(Regular)").

    If the button already shows a matching period, skip opening the dropdown.
    Uses 'View More' pagination until the period is found.

    Args:
        pay_type: The suffix shown in the dropdown, e.g. "Regular" or "Off Cycle".

    Returns:
        Tuple of (period_start, period_end) as "YYYY-MM-DD" strings, or None.
    """
    target_date = _normalize_date(
        datetime.strptime(start_date_str, "%Y-%m-%d").date()
    )
    suffix = f"({pay_type})"
    print(f"   Looking for {pay_type} period containing: {target_date}")

    dropdown_btn = page.locator('button[data-testid="payroll-detail-pay-period-dropdown"]')
    expect(dropdown_btn).to_be_visible(timeout=30_000)

    # Check if the currently shown period already matches
    current_text = dropdown_btn.inner_text()
    if suffix in current_text:
        match = re.search(r"(\d{1,2} \w{3} \d{4}) - (\d{1,2} \w{3} \d{4})", current_text)
        if match:
            try:
                s = _normalize_date(datetime.strptime(match.group(1), "%d %b %Y").date())
                e = _normalize_date(datetime.strptime(match.group(2), "%d %b %Y").date())
                if s <= target_date <= e:
                    print(f"   ✅ Pay period already selected: {current_text.strip()}")
                    return (s.strftime("%Y-%m-%d"), e.strftime("%Y-%m-%d"))  # wordcloud update code — return matched period dates for PDF naming
            except ValueError:
                pass

    dropdown_btn.click()
    print("   Opened pay period dropdown")
    page.wait_for_timeout(1000)

    menu_items = page.get_by_role("menuitem")
    view_more = page.get_by_role("menuitem", name="View More")

    for attempt in range(20):
        count = menu_items.count()
        print(f"   Scanning {count} menu item(s) (attempt {attempt + 1})")

        for i in range(count):
            item = menu_items.nth(i)
            text = item.text_content() or ""

            if suffix not in text:
                continue

            print(f"   🔎 Checking: {text.strip()}")

            match = re.search(r"(\d{1,2} \w{3} \d{4}) - (\d{1,2} \w{3} \d{4})", text)
            if not match:
                continue

            try:
                s = _normalize_date(datetime.strptime(match.group(1), "%d %b %Y").date())
                e = _normalize_date(datetime.strptime(match.group(2), "%d %b %Y").date())
            except ValueError:
                continue

            if s <= target_date <= e:
                item.click()
                print(f"   ✅ Selected pay period: {text.strip()}")
                return (s.strftime("%Y-%m-%d"), e.strftime("%Y-%m-%d"))  # wordcloud update code — return matched period dates for PDF naming

        # Load more items if available
        view_more_count = view_more.count()
        if view_more_count > 0 and view_more.first.is_visible():
            count_before = count
            view_more.first.click()
            print("   Clicked View More")

            wait_attempts = 0
            while menu_items.count() <= count_before and wait_attempts < 20:
                page.wait_for_timeout(500)
                wait_attempts += 1

            print(f"   Items: {count_before} → {menu_items.count()}")
            continue

        break

    raise RuntimeError(
        f"No {pay_type} period found in dropdown containing date: {target_date}"
    )


# ============================================================================
# TEST SUITE
# ============================================================================

class TestTimesheetBulkUpload:
    """
    Mirrors: test.describe('Timesheet Bulk Upload - Data-Driven', ...)
    """

    @pytest.fixture(autouse=True)
    def setup(self, page: Page):
        self.navigation = NavigationHelper(page)

    # ------------------------------------------------------------------
    # MAIN TEST
    # ------------------------------------------------------------------

    def test_bulk_upload_timesheets_from_excel_and_verify_users(self, page: Page):
        """
        Mirrors: test('Bulk Upload Timesheets from Excel and Verify Users', ...)
        Playwright timeout is set via pytest.ini / conftest; the TS test sets 30 min.
        """
        timesheet_config = _TIMESHEET_CONFIG
        credentials = _CREDENTIALS

        print(f"\n{'=' * 80}")
        print("📋 Test: Bulk Upload Timesheets from Excel and Verify Users")
        print(f"{'=' * 80}\n")

        # ----------------------------------------------------------------
        # STEP 1: Authentication
        # ----------------------------------------------------------------
        print("\n🔐 Step 1: Authentication")
        print("─" * 40)

        page.goto(get_base_url())
        page.wait_for_load_state("domcontentloaded")
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(3000)

        base_test_instance = BaseTest(page)
        base_test_instance.v3_perform_authentication(
            credentials["username"], credentials["password"]
        )
        print("✅ Authentication completed\n")

        # ----------------------------------------------------------------
        # STEP 2: Navigate to Timesheets Page
        # ----------------------------------------------------------------
        print("\n🧭 Step 2: Navigate to Timesheets Page")
        print("─" * 40)

        navigation = NavigationHelper(page)
        navigation.go_to_timesheet_page()
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(2000)
        print("✅ Navigated to Timesheets page\n")

        # ----------------------------------------------------------------
        # STEP 3: Click Upload Button
        # ----------------------------------------------------------------
        print("\n📤 Step 3: Open Upload Modal")
        print("─" * 40)

        upload_button = page.locator("(//button[normalize-space()='Upload'])[1]")
        expect(upload_button).to_be_visible(timeout=30_000)
        upload_button.click()
        print("✅ Upload button clicked")

        dropzone = page.locator('div[data-testid="file-upload-dropzone"]')
        expect(dropzone).to_be_visible(timeout=30_000)
        print("✅ Upload modal opened\n")

        # ----------------------------------------------------------------
        # STEP 4: Upload the Excel File
        # ----------------------------------------------------------------
        print("\n📎 Step 4: Upload Excel File")
        print("─" * 40)
        print(f"   File: {timesheet_config.file_path}")

        file_input = dropzone.locator('input[type="file"]')
        file_input.set_input_files(timesheet_config.file_path)
        print("✅ File attached to input")

        page.wait_for_timeout(2000)

        next_button = page.locator('button[data-testid="upload-next-button"]')
        expect(next_button).to_be_visible(timeout=30_000)
        next_button.click()
        print("✅ Clicked upload-next-button — file submitted")

        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(3000)
        print("✅ File upload completed\n")

        close_button = page.locator('button[data-testid="close-btn"]')
        try:
            if close_button.is_visible(timeout=5000):
                close_button.click()
                print("✅ Closed upload modal")
        except Exception:
            pass

        page.reload()
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(2000)
        page.wait_for_selector('div#grid-header', state='visible', timeout=30_000)

        ----------------------------------------------------------------
        STEP 5: Navigate to the Correct Week
        ----------------------------------------------------------------
        print("\n📅 Step 5: Navigate to the Target Week")
        print("─" * 40)
        print(
            f"   Target date range from config: "
            f"{timesheet_config.start_date} → {timesheet_config.end_date}"
        )
        navigate_to_week(page, timesheet_config.start_date)
        page.wait_for_timeout(1000)
        print("✅ Correct week displayed\n")

        # ----------------------------------------------------------------
        # STEP 6: Search and Select Each User
        # ----------------------------------------------------------------
        print("\n👥 Step 6: Search and Select Users")
        print("─" * 40)
        print(f"   Total users to process: {len(timesheet_config.users)}")

        search_input = page.locator('input[data-testid="timesheet-search-input"]')

        for i, user in enumerate(timesheet_config.users):
            full_name = f"{user.first_name} {user.last_name}".strip()

            print(
                f"\n   [{i + 1}/{len(timesheet_config.users)}] "
                f"Searching for: {full_name} (Emp ID: {user.emp_id})"
            )

            expect(search_input).to_be_visible(timeout=15_000)
            search_input.clear()
            search_input.fill(full_name)
            page.wait_for_timeout(1500)

            print(f"   🔍 Looking for worker row with name containing: {user.first_name}")

            timesheet_row_name = page.get_by_test_id("timesheet-row-name")
            row_name = timesheet_row_name.filter(
                has_text=re.compile(rf"^{re.escape(user.first_name)}$")
            )
            row = row_name.locator(
                'xpath=ancestor::div[.//input[@type="checkbox"]][1]'
            )
            checkbox = row.locator('input[type="checkbox"]')

            if checkbox.count() > 0:
                is_checked = False
                try:
                    is_checked = checkbox.first.is_checked()
                except Exception:
                    pass

                if not is_checked:
                    checkbox.first.check()
                    print(f"   ✅ Checkbox checked for {full_name}")
                else:
                    print(f"   ℹ️  Checkbox already checked for {full_name}")

                page.mouse.click(0, 0)
                page.wait_for_timeout(500)

                approve_btn = page.locator(
                    "//button[contains(normalize-space(.), 'Approve')]"
                )
                expect(approve_btn).to_be_visible(timeout=15_000)
                approve_btn.click()
                print(f"   ✅ Clicked Approve for {full_name}")

                page.wait_for_timeout(7000)
                print(f"   ✅ Approval processed for {full_name}")

            else:
                print(f"   ⚠️  User row not found for: {full_name} — skipping")

            page.wait_for_timeout(500)

        search_input.clear()
        page.pause()  # Debug pause to inspect final state after processing all users
        print("\n✅ All users processed\n")

        # page.pause()

        # # ----------------------------------------------------------------
        # # STEP 7: Push to Off-Cycle Payroll
        # # ----------------------------------------------------------------
        print("\n⚙️ Step 7: Push to Off-Cycle Payroll")
        print("─" * 40)

        payroll_menu_btn = page.locator('svg[data-testid="timesheet-payroll-menu-icon"]')
        expect(payroll_menu_btn).to_be_visible(timeout=30_000)
        payroll_menu_btn.click()
        print("✅ Payroll menu opened")

        # # payroll_menu_btn = page.locator('//button[normalize-space()="Manage Entries"]')
        # # expect(payroll_menu_btn).to_be_visible(timeout=30_000)
        # # payroll_menu_btn.click()
        # # print("✅ Payroll menu opened")

        # # --- Regular Payroll (commented out) ---
        push_to_cycle_btn = page.get_by_test_id("push-to-payroll")
        expect(push_to_cycle_btn).to_be_visible(timeout=10_000)
        push_to_cycle_btn.click()
        print("✅ Clicked Push to Regular Payroll")

        # --- Off-Cycle Payroll ---
        # push_to_cycle_btn = page.get_by_test_id("push-to-off-cycle-payroll-button")
        # expect(push_to_cycle_btn).to_be_visible(timeout=10_000)
        # push_to_cycle_btn.click()
        # print("✅ Clicked Push to Off-Cycle Payroll")

        # ----------------------------------------------------------------
        # STEP 8: Wait for Payroll Overview page
        # ----------------------------------------------------------------
        print("\n🔄 Step 8: Waiting for Payroll Overview")
        print("─" * 40)

        page.wait_for_url("**/payroll/overview", timeout=80_000)
        print("✅ Navigated to Payroll Overview page")

        # ----------------------------------------------------------------
        # STEP 8b: Select the correct pay period on Payroll Overview
        # ----------------------------------------------------------------
        # print("\n📆 Step 8b: Select Pay Period on Payroll Overview")
        # print("─" * 40)

        # page.wait_for_load_state("networkidle")
        # page.wait_for_timeout(3000)

        # # wordcloud update code — capture matched pay period dates for PDF filename suffix
        # matched_pay_period = select_pay_period_in_overview(
        #     page,
        #     timesheet_config.start_date,
        #     timesheet_config.end_date,
        #     pay_type=PAYROLL_TYPE,
        #     # pay_type="Regular",
        # )
        # page.wait_for_timeout(2000)
        # print("✅ Pay period selected\n")

        # ----------------------------------------------------------------
        # STEP 8c: Verify employee names on Payroll Overview page
        #          Retry up to 5 times (2 min each = 10 min max).
        #          On each failure: refresh → re-select pay period → retry.
        # ----------------------------------------------------------------
        print("\n👤 Step 8c: Verify Employee Names on Payroll Overview")
        print("─" * 40)
        print(f"   Checking {len(timesheet_config.users)} user(s) — up to 5 attempts × 2 min")

        _MAX_ATTEMPTS = 10
        _WAIT_MS = 240_000  # 2 minutes per attempt
        _all_employees_found = False

        for _attempt in range(1, _MAX_ATTEMPTS + 1):
            print(f"\n   Attempt {_attempt}/{_MAX_ATTEMPTS}: waiting for employee names...")
            _attempt_passed = True

            # wordcloud update code — capture matched pay period dates for PDF filename suffix
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(3000)
            try:
                matched_pay_period = select_pay_period_in_overview(
                    page,
                    timesheet_config.start_date,
                    timesheet_config.end_date,
                    pay_type=PAYROLL_TYPE,
                    # pay_type="Regular",
                )
            except RuntimeError as _e:
                print(f"   ⚠️  Pay period not available yet: {_e}")
                _attempt_passed = False
                if _attempt < _MAX_ATTEMPTS:
                    print(f"   🔄 Refreshing and retrying ({_attempt}/{_MAX_ATTEMPTS})...")
                    page.wait_for_timeout(240_000)
                    page.reload()
                continue
            page.wait_for_timeout(2000)

            page.pause()  # Debug pause to inspect the state before checking employee names

            for _idx, user in enumerate(timesheet_config.users):
                first_name = user.first_name.strip()
                last_name = user.last_name.strip()
                # Match by testid first, then narrow by text when multiple employees
                # share the same first name (e.g. two Davids → "Johnson, David" vs "Smith, David").
                base_locator = page.locator(f'div[data-testid="employee-name-{first_name}"]')
                full_name_text = f"{last_name}, {first_name}"
                count = base_locator.count()
                if count > 1:
                    locator = base_locator.filter(has_text=full_name_text)
                else:
                    locator = base_locator
                # Give the full 2-min window to the first employee (data hasn't loaded yet);
                # once one name is visible the rest load simultaneously so check quickly.
                _timeout = _WAIT_MS if _idx == 0 else 5_000
                try:
                    locator.wait_for(state="visible", timeout=_timeout)
                    print(f"   ✅ Found: {full_name_text}")
                except Exception:
                    print(f"   ⚠️  Not found: {full_name_text}")
                    _attempt_passed = False
                    break  # refresh and retry the whole set

            if _attempt_passed:
                _all_employees_found = True
                print(f"   ✅ All employees found on attempt {_attempt}")
                break

            if _attempt < _MAX_ATTEMPTS:
                print(f"   🔄 Refreshing page and re-selecting pay period...")
                page.reload()
                page.wait_for_load_state("networkidle")
                page.wait_for_timeout(3000)
                # wordcloud update code — capture matched pay period dates for PDF filename suffix
                matched_pay_period = select_pay_period_in_overview(
                    page,
                    timesheet_config.start_date,
                    timesheet_config.end_date,
                    pay_type=PAYROLL_TYPE,
                    # pay_type="Regular",
                )
                page.wait_for_timeout(2000)

        if _all_employees_found:
            print("✅ Employee name verification done\n")
        else:
            print("⚠️  Employee names not confirmed after all attempts — continuing\n")

        # ----------------------------------------------------------------
        # STEP 9: Go to Payroll Preview
        # ----------------------------------------------------------------
        print("\n👁️ Step 9: Navigate to Payroll Preview")
        print("─" * 40)

        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(10000)
        print("✅ Payroll Overview page loaded")

        preview_button = page.get_by_test_id("payroll-overview-preview-button")
        preview_button.wait_for(state="visible", timeout=10000)
        preview_button.click()
        print("✅ Clicked Preview button")

        start_payroll_button = page.get_by_text("Start Payroll")
        try:
            start_payroll_button.wait_for(state="visible", timeout=30_000)
            start_payroll_button.click()
            print("✅ Clicked Start Payroll")
        except Exception:
            print("ℹ️ Start Payroll button not shown (skipped)")

        page.wait_for_url(re.compile(r"/payroll/preview"), timeout=120000)
        print("✅ Navigated to Payroll Preview page")

        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(3000)
        print("✅ Payroll Preview page loaded")

        preview_submit_button = page.get_by_test_id("preview-payroll-submit-button")
        expect(preview_submit_button).to_be_visible(timeout=30_000)
        preview_submit_button.click()
        print("✅ Submitted payroll preview")

        submit_payroll_buttons = page.locator('//button[normalize-space()="Submit Payroll"]')
        expect(submit_payroll_buttons).to_have_count(2, timeout=10000)

        submit_payroll_buttons.nth(1).click()
        print("✅ Confirmed Submit Payroll in modal")

        page.wait_for_timeout(5000)
        print("⏳ Waiting for payroll submission to complete")

        close_button_submit = page.locator('//button[normalize-space()="Close"]')
        close_button_submit.wait_for(state="visible", timeout=30000)
        close_button_submit.click()
        print("✅ Closed submission modal")

        payroll_menu = page.get_by_test_id("nav-payroll-menu")
        payroll_menu.wait_for(state="visible", timeout=10000)
        payroll_menu.click()
        print("✅ Clicked payroll menu")

        payroll_history = page.get_by_test_id("nav-payroll-history")
        payroll_history.wait_for(state="visible", timeout=10000)
        payroll_history.click()
        print("✅ Clicked payroll history")

        page.wait_for_timeout(3000)
        print("✅ Payroll history page loaded")

        select_pay_period_button = page.get_by_role("button", name="Select the pay period")
        expect(select_pay_period_button).to_be_visible(timeout=120_000)
        select_pay_period_button.click()
        print("✅ Clicked Select the pay period button")

        # Find the matching regular period
        target_date = _normalize_date(
            datetime.strptime(timesheet_config.start_date, "%Y-%m-%d").date()
        )
        print(f"🔍 Looking for Regular period containing: {target_date}")

        found_period = False
        max_attempts = 10

        for attempt in range(1, max_attempts + 1):
            print(f"📍 Attempt {attempt}/{max_attempts}")

            menu_items = page.get_by_role("menuitem")
            count = menu_items.count()

            for i in range(count):
                item = menu_items.nth(i)
                text = item.text_content() or ""

                if f"({PAYROLL_TYPE})" not in text:
                    continue

                print(f"🔎 Checking: {text}")

                # Example: "20 Mar 2026 - 26 Mar 2026 (Regular)"
                match = re.search(
                    r"(\d{1,2} \w{3} \d{4}) - (\d{1,2} \w{3} \d{4})", text
                )
                if not match:
                    continue

                try:
                    start = _normalize_date(
                        datetime.strptime(match.group(1), "%d %b %Y").date()
                    )
                    end = _normalize_date(
                        datetime.strptime(match.group(2), "%d %b %Y").date()
                    )
                except ValueError:
                    continue

                if start <= target_date <= end:
                    item.click()
                    print(f"✅ Selected matching regular period: {text}")
                    found_period = True
                    break

            if found_period:
                break

            view_more_button = page.get_by_role("menuitem", name="View More")
            if view_more_button.count() > 0:
                before = menu_items.count()
                view_more_button.click()
                print("✅ Clicked View More")

                after = before
                wait_attempts = 0
                while after <= before and wait_attempts < 20:
                    page.wait_for_timeout(500)
                    after = menu_items.count()
                    wait_attempts += 1

                print(f"📊 Items increased: {before} → {after}")
            else:
                print("⚠️ No more items to load")
                break

        if not found_period:
            raise RuntimeError(
                f"❌ No matching Regular period found for {timesheet_config.start_date}"
            )

        # ----------------------------------------------------------------
        # STEP 10: Download Reports
        # ----------------------------------------------------------------
        print("\n📥 Step 10: Download Reports")
        print("─" * 40)

        page.wait_for_timeout(7000)

        download_dir = os.environ.get("REPORT_DOWNLOAD_DIR") or str(
            Path(__file__).parents[3]
            / "data-driven-files"
            / "timesheets"
            / "downloads"
            / datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        )
        os.makedirs(download_dir, exist_ok=True)
        print(f"✅ Download directory ready: {download_dir}")

        # wordcloud update code — build pay period suffix for PDF filenames (e.g. _2026-03-20_to_2026-03-26)
        if matched_pay_period:
            _pp_start, _pp_end = matched_pay_period
        else:
            _pp_start, _pp_end = timesheet_config.start_date, timesheet_config.end_date
        _period_suffix = f"_{_pp_start}_to_{_pp_end}"
        print(f"   Pay period suffix for filenames: {_period_suffix}")

        # Write period suffix so app.py can rename the folder after the run
        with open(os.path.join(download_dir, "period_suffix.txt"), "w", encoding="utf-8") as _psf:
            _psf.write(_period_suffix)

        download_button = page.locator("//button[normalize-space()='Download']")
        expect(download_button).to_be_visible(timeout=30_000)

        # --- Payroll Paycheck ---
        paycheck_item = page.locator("//li[normalize-space()='Payroll Paycheck']")
        download_button.click()
        paycheck_buffer: Optional[bytes] = None

        for attempt in range(1, 10):
            expect(paycheck_item).to_be_visible(timeout=15_000)
            with page.expect_response(
                lambda r: "get-payroll-paychecks" in r.url, timeout=30_000
            ) as paycheck_info:
                paycheck_item.click()

            paycheck_response = paycheck_info.value
            if paycheck_response.status == 200:
                paycheck_buffer = paycheck_response.body()
                print(f"✅ Payroll Paycheck ready on attempt {attempt}")
                break

            print(
                f"⏳ Payroll Paycheck not ready ({paycheck_response.status}), "
                f"waiting before retry... (attempt {attempt}/3)"
            )
            page.wait_for_timeout(120_000)

        if paycheck_buffer is None:
            raise RuntimeError("❌ Payroll Paycheck failed to download after all attempts")

        paycheck_path = os.path.join(download_dir, f"payroll_paycheck{_period_suffix}.pdf")  # wordcloud update code
        with open(paycheck_path, "wb") as f:
            f.write(paycheck_buffer)
        print(f"✅ Payroll Paycheck downloaded: {paycheck_path}")

        # --- Cash Requirement ---
        print("✅ Download dropdown reopened")
        cash_item = page.locator("//li[normalize-space()='Cash Requirement']")
        expect(cash_item).to_be_visible(timeout=15_000)

        with page.expect_response(
            lambda r: "get-cash-requirement" in r.url and r.status == 200,
            timeout=240_000,
        ) as cash_info:
            cash_item.click()

        cash_buffer = cash_info.value.body()
        cash_path = os.path.join(download_dir, f"cash_requirement{_period_suffix}.pdf")  # wordcloud update code
        with open(cash_path, "wb") as f:
            f.write(cash_buffer)
        print(f"✅ Cash Requirement downloaded: {cash_path}")

        # --- Paystub ---
        print("✅ Download dropdown reopened")
        paystub_item = page.locator("//li[normalize-space()='Paystub']")
        expect(paystub_item).to_be_visible(timeout=15_000)

        with page.expect_response(
            lambda r: "get-payroll-paystubs" in r.url and r.status == 200,
            timeout=240_000,
        ) as paystub_info:
            paystub_item.click()

        paystub_buffer = paystub_info.value.body()
        paystub_path = os.path.join(download_dir, f"paystub{_period_suffix}.pdf")  # wordcloud update code
        with open(paystub_path, "wb") as f:
            f.write(paystub_buffer)
        print(f"✅ Paystub downloaded: {paystub_path}")

        print(f"\n✅ All reports downloaded to: {download_dir}\n")

        # ----------------------------------------------------------------
        # wordcloud update code — Count tag frequency and save tag_summary.json
        # Each row in the Excel = one test case; tags are counted to drive
        # the word cloud in the Streamlit app (bigger word = more test cases).
        # ----------------------------------------------------------------
        tag_counter = Counter(row.tag for row in timesheet_config.rows if row.tag)
        tag_summary_path = os.path.join(download_dir, "tag_summary.json")
        with open(tag_summary_path, "w", encoding="utf-8") as _tf:
            json.dump(dict(tag_counter), _tf, indent=2)
        print(f"✅ Tag summary saved: {tag_summary_path}")
        print(f"   Tags: {dict(tag_counter)}\n")

        # ----------------------------------------------------------------
        # SUMMARY
        # ----------------------------------------------------------------
        print(f"\n{'=' * 80}")
        print("📊 UPLOAD SUMMARY")
        print(f"{'=' * 80}")
        print(f"Excel file   : {timesheet_config.file_path}")
        print(f"Total rows   : {len(timesheet_config.rows)}")
        print(f"Date range   : {timesheet_config.start_date} → {timesheet_config.end_date}")
        print(f"Users found  : {len(timesheet_config.users)}")
        for idx, u in enumerate(timesheet_config.users, start=1):
            print(f"  [{idx}] {u.first_name} {u.last_name} (ID: {u.emp_id})")
        print(f"{'=' * 80}\n")