"""
run_travel_perdiem_only.py
==========================
Standalone script to test the travel_perdiem multistep module only.

Usage:
    python run_travel_perdiem_only.py
    COMPANY_DAY=Tuesday python run_travel_perdiem_only.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent
sys.path.insert(0, str(PROJECT_ROOT))

from playwright.sync_api import sync_playwright

from utils.base.base_test import BaseTest
from utils.helpers.navigation_helper import NavigationHelper
from tests.e2e.timesheets.shared.timesheet_loader import load_credentials
from tests.e2e.timesheets.shared.helpers import navigate_to_week
from tests.e2e.timesheets.multistep.drive_loader import fetch_module_file
from tests.e2e.timesheets.multistep.modules import travel_perdiem

BASE_URL    = os.environ.get("BASE_URL", "https://qa-admin.lumberfi.com")
COMPANY_DAY = os.environ.get("COMPANY_DAY", "Wednesday")
TARGET_DATE = os.environ.get("TARGET_DATE", "")  # YYYY-MM-DD, e.g. 2026-06-23


def main():
    credentials = load_credentials()

    filename = f"{COMPANY_DAY.lower()}{travel_perdiem.DRIVE_FILENAME_SUFFIX}"
    print(f"[INFO] Fetching '{filename}' from Drive...")
    file_bytes, err = fetch_module_file(COMPANY_DAY, filename)
    if err:
        print(f"[ERROR] Could not fetch travel/per diem file: {err}")
        sys.exit(1)
    print(f"[OK] Got {len(file_bytes):,} bytes\n")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        page    = browser.new_page()

        print("[INFO] Authenticating...")
        page.goto(BASE_URL, timeout=120_000)
        page.wait_for_load_state("networkidle", timeout=120_000)
        page.wait_for_timeout(5000)
        BaseTest(page).v3_perform_authentication(
            credentials["username"], credentials["password"]
        )
        page.wait_for_timeout(3000)
        print("[OK] Authenticated\n")

        print("[INFO] Navigating to Timesheets...")
        NavigationHelper(page).go_to_timesheet_page()
        page.wait_for_load_state("networkidle", timeout=60_000)
        if TARGET_DATE:
            navigate_to_week(page, TARGET_DATE)
        page.wait_for_timeout(1000)

        print("[INFO] Running travel_perdiem module...")
        travel_perdiem.run(page, file_bytes)
        print("[OK] travel_perdiem module complete")

        browser.close()


if __name__ == "__main__":
    main()
