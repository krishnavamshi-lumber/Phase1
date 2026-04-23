"""
fixtures/global_setup.py
Provides AUTH_STATES_DIR — mirrors the AUTH_STATES_DIR export in
fixtures/global-setup.ts, used by BaseTest.restore_auth_state().
"""

from pathlib import Path

AUTH_STATES_DIR = str(Path(__file__).parent.parent / ".auth")