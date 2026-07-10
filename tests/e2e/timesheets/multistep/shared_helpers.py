"""
shared_helpers.py
=================
UI helper functions shared across all multistep modules.
"""

from __future__ import annotations

import datetime
import re

from playwright.sync_api import Page


def select_date_from_calendar(page: Page, target_date_str: str) -> None:
    """
    Open the calendar picker and select the given date.

    Args:
        page:            Playwright page.
        target_date_str: Date in MM/DD/YYYY format.
    """
    target_date = datetime.datetime.strptime(target_date_str, "%m/%d/%Y")

    trigger = page.get_by_test_id("shift-details-calendar-trigger")
    trigger.wait_for(state="visible")
    trigger.click()

    header     = page.locator(".MuiPickersCalendarHeader-label")
    next_month = page.get_by_role("button", name="Next month")
    prev_month = page.get_by_role("button", name="Previous month")
    header.wait_for(state="visible")

    target_header = target_date.strftime("%B %Y")
    target_day    = str(target_date.day)

    # Determine navigation direction from current calendar date
    current_text = re.sub(r"\s+", " ", trigger.inner_text()).strip()
    current_date = datetime.datetime.strptime(current_text, "%b %d, %Y")

    diff_months = (
        (target_date.year - current_date.year) * 12
        + (target_date.month - current_date.month)
    )
    nav_btn = next_month if diff_months >= 0 else prev_month
    steps   = min(abs(diff_months), 36)

    for _ in range(steps + 1):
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

    page.get_by_test_id("calendar-apply-button").click()

    selected = re.sub(r"\s+", " ", trigger.inner_text()).strip()
    print(f"   [DATE] Selected: {selected}")
    page.wait_for_timeout(3000)
