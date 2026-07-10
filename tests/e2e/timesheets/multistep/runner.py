"""
runner.py
=========
Discovers all multistep modules in the modules/ folder and runs them in order.

For each module the runner:
  1. Builds the Drive filename: {company_day.lower()}{module.DRIVE_FILENAME_SUFFIX}
  2. Tries to fetch the file from Google Drive (no local storage).
  3. If the file is NOT found -> logs and skips the module (not a failure).
  4. If the file IS found   -> passes the raw bytes to module.run(page, file_bytes).
  5. After each module      -> navigates back to the Timesheets page and re-navigates
                               to the correct week so the caller can continue with
                               bulk-approve.

Adding a new module is as simple as dropping a new .py file in the modules/ folder
that exposes DRIVE_FILENAME_SUFFIX and run(page, file_bytes).
"""

from __future__ import annotations

import importlib
import pkgutil
from pathlib import Path

from playwright.sync_api import Page

from tests.e2e.timesheets.multistep.drive_loader import fetch_module_file
from tests.e2e.timesheets.shared.helpers import navigate_to_week
from utils.helpers.navigation_helper import NavigationHelper

_MODULES_PKG = "tests.e2e.timesheets.multistep.modules"
_MODULES_DIR = Path(__file__).parent / "modules"


# ── Module discovery ──────────────────────────────────────────────────────────

def _discover_modules() -> list:
    """
    Import all .py files in modules/ (excluding __init__) and return them sorted
    by filename so the execution order is deterministic and predictable.
    """
    modules = []
    for _, mod_name, _ in pkgutil.iter_modules([str(_MODULES_DIR)]):
        mod = importlib.import_module(f"{_MODULES_PKG}.{mod_name}")
        modules.append(mod)
    return sorted(modules, key=lambda m: m.__name__)


# ── Navigation helper ─────────────────────────────────────────────────────────

def _back_to_timesheets_and_week(page: Page, target_date: str) -> None:
    """Navigate to the Timesheets page and then to the target week."""
    try:
        NavigationHelper(page).go_to_timesheet_page()
        page.wait_for_load_state("networkidle")
        page.get_by_test_id("timesheet-date-range-display").wait_for(state="visible", timeout=10000)
        navigate_to_week(page, target_date)
        page.wait_for_timeout(1000)
    except Exception as e:
        print(f"   [WARN] Could not navigate back to timesheets/week: {e}")


# ── Public entry point ────────────────────────────────────────────────────────

def run_multistep_modules(page: Page, company_day: str, target_date: str) -> None:
    """
    Run all multistep modules for the given company day.

    Args:
        page:        Playwright page (already authenticated, on the Timesheets view,
                     week already navigated to target_date).
        company_day: Weekday name used by the scheduler, e.g. "Monday".
        target_date: The pay-period start date in YYYY-MM-DD format, used to
                     re-navigate to the correct week after each module.
    """
    print(f"\n{'=' * 60}")
    print("MULTISTEP MODULES")
    print(f"  Company : {company_day}")
    print(f"  Week    : {target_date}")
    print(f"{'=' * 60}\n")

    company_prefix = company_day.lower()
    modules        = _discover_modules()

    print(
        f"[INFO] {len(modules)} module(s) discovered: "
        f"{[m.__name__.split('.')[-1] for m in modules]}\n"
    )

    for mod in modules:
        mod_name = mod.__name__.split(".")[-1]
        suffix   = mod.DRIVE_FILENAME_SUFFIX            # e.g. "_break.xlsx"
        filename = f"{company_prefix}{suffix}"          # e.g. "monday_break.xlsx"

        print(f"── {mod_name} ─────────────────────────────────")
        print(f"   Checking Drive for '{filename}'...")

        file_bytes, skip_reason = fetch_module_file(company_day, filename)

        if skip_reason:
            print(f"   [SKIP] {skip_reason}\n")
            continue

        print(f"   [FOUND] {len(file_bytes):,} bytes — running...")

        try:
            mod.run(page, file_bytes)
            print(f"   [OK] {mod_name} completed\n")
        except Exception as exc:
            print(f"   [ERROR] {mod_name} raised an exception: {exc}\n")

        # Always navigate back so the next module / Step 6 starts clean
        print(f"   Navigating back to Timesheets (week: {target_date})...")
        _back_to_timesheets_and_week(page, target_date)

    print(f"{'=' * 60}")
    print("MULTISTEP MODULES — DONE")
    print(f"{'=' * 60}\n")
