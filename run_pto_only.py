"""
run_pto_only.py
===============
Standalone script to test the leave_request (PTO) multistep module only.
Authenticates via UI, navigates to Time Off, and runs the PTO module.

Usage:
    python run_pto_only.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

# ── Make sure project root is on sys.path ─────────────────────────────────────
PROJECT_ROOT = Path(__file__).parent
sys.path.insert(0, str(PROJECT_ROOT))

from playwright.sync_api import sync_playwright

from utils.base.base_test import BaseTest

BASE_URL = os.environ.get("BASE_URL", "https://qa-admin.lumberfi.com")
from tests.e2e.timesheets.shared.timesheet_loader import load_credentials
from tests.e2e.timesheets.multistep.drive_loader import fetch_module_file
from tests.e2e.timesheets.multistep.modules import leave_request

COMPANY_DAY = os.environ.get("COMPANY_DAY", "Wednesday")


def main():
    credentials = load_credentials()

    filename = f"{COMPANY_DAY.lower()}{leave_request.DRIVE_FILENAME_SUFFIX}"
    print(f"[INFO] Fetching '{filename}' from Drive...")
    file_bytes, err = fetch_module_file(COMPANY_DAY, filename)
    if err:
        print(f"[ERROR] Could not fetch PTO file: {err}")
        sys.exit(1)
    print(f"[OK] Got {len(file_bytes):,} bytes\n")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        page    = browser.new_page()

        # Authenticate
        print("[INFO] Authenticating...")
        page.goto(BASE_URL, timeout=120_000)
        page.wait_for_load_state("networkidle", timeout=120_000)
        page.wait_for_timeout(5000)
        BaseTest(page).v3_perform_authentication(
            credentials["username"], credentials["password"]
        )
        page.wait_for_timeout(3000)
        print("[OK] Authenticated\n")

        # Run PTO module
        print("[INFO] Running leave_request module...")
        leave_request.run(page, file_bytes)
        print("[OK] PTO module complete")

        browser.close()


if __name__ == "__main__":
    main()
