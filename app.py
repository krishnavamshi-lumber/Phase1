# """
# Phase 1 — Timesheet Bulk Upload UI
# Tab 1: Select company (loads Excel from Google Drive automatically), run Phase 1 automation.
# Tab 2: Compare two paystub PDFs.
# Tab 3: View submitted payroll jobs (ready for Phase 2).

# Google Drive structure:
#   Payroll_Automation/<Day>/Input/<day>_input.xlsx
# """

# import io
# import json
# import os
# import subprocess
# import sys
# import tempfile
# from pathlib import Path

# import streamlit as st

# sys.path.insert(0, str(Path(__file__).parent))
# from paystub_validator import parse_all_paystubs, validate_stub, compare_stubs

# # ── Paths ──────────────────────────────────────────────────────────────────────
# BASE_DIR         = Path(__file__).parent
# CREDENTIALS_PATH = BASE_DIR / "data-driven-files" / "credentials" / "credentials.json"
# EXCEL_PATH       = BASE_DIR / "data-driven-files" / "timesheets" / "timesheet_upload.xlsx"
# EXCEL_PATH_3     = BASE_DIR / "data-driven-files" / "timesheets" / "timesheet_upload_3rdupload.xlsx"
# JOBS_FILE        = BASE_DIR / "data-driven-files" / "jobs" / "jobs.json"
# GDRIVE_TOKEN     = BASE_DIR / "data-driven-files" / "credentials" / "gdrive_token.json"
# GDRIVE_CREDS     = BASE_DIR / "data-driven-files" / "credentials" / "gdrive_credentials.json"

# # ── Company definitions ────────────────────────────────────────────────────────
# COMPANIES = {
#     "Monday":    {"email": "molly.muller@lumberfi.com",  "password": "123456"},
#     "Tuesday":   {"email": "neel.madi@lumberfi.com",     "password": "123456"},
#     "Wednesday": {"email": "wednesday@lumberfi.com",      "password": "123456"},
#     "Thursday":  {"email": "hari.red@lumberfi.com",       "password": "123456"},
#     "Friday":    {"email": "testing@gmail.com",                            "password": "123456"},
# }
# GDRIVE_ROOT = "Payroll_Automation"

# # ── Page config ────────────────────────────────────────────────────────────────
# st.set_page_config(page_title="Timesheet Upload — Phase 1", page_icon="📋", layout="centered")
# st.title("📋 Timesheet Upload — Phase 1")

# tab_upload, tab_compare, tab_jobs = st.tabs(["Upload & Push", "Compare Paystubs", "View Jobs"])


# # ════════════════════════════════════════════════════════════════════════════════
# # GOOGLE DRIVE HELPERS
# # ════════════════════════════════════════════════════════════════════════════════

# def _gdrive_service():
#     """Return (service, error_str). error_str is None on success."""
#     try:
#         from google.oauth2.credentials import Credentials
#         from google.auth.transport.requests import Request
#         from googleapiclient.discovery import build
#         SCOPES = ["https://www.googleapis.com/auth/drive"]
#         if not GDRIVE_CREDS.exists():
#             return None, "gdrive_credentials.json not found in data-driven-files/credentials/"
#         creds = None
#         if GDRIVE_TOKEN.exists():
#             creds = Credentials.from_authorized_user_file(str(GDRIVE_TOKEN), SCOPES)
#         if creds and creds.expired and creds.refresh_token:
#             creds.refresh(Request())
#             GDRIVE_TOKEN.write_text(creds.to_json())
#         if not creds or not creds.valid:
#             return None, "Not authenticated. Use sidebar to run OAuth flow."
#         return build("drive", "v3", credentials=creds), None
#     except Exception as e:
#         return None, str(e)


# def _find_folder(svc, name: str, parent: str = None) -> str | None:
#     q = f"name='{name}' and mimeType='application/vnd.google-apps.folder' and trashed=false"
#     if parent:
#         q += f" and '{parent}' in parents"
#     r = svc.files().list(q=q, fields="files(id)").execute()
#     f = r.get("files", [])
#     return f[0]["id"] if f else None


# def _create_folder(svc, name: str, parent: str = None) -> str:
#     meta = {"name": name, "mimeType": "application/vnd.google-apps.folder"}
#     if parent:
#         meta["parents"] = [parent]
#     return svc.files().create(body=meta, fields="id").execute()["id"]


# def _get_or_create_folder(svc, name: str, parent: str = None) -> str:
#     fid = _find_folder(svc, name, parent)
#     return fid if fid else _create_folder(svc, name, parent)


# def _find_file(svc, name: str, parent: str):
#     q = f"name='{name}' and '{parent}' in parents and trashed=false"
#     r = svc.files().list(q=q, fields="files(id)").execute()
#     f = r.get("files", [])
#     return f[0]["id"] if f else None


# def _download(svc, file_id: str) -> bytes:
#     from googleapiclient.http import MediaIoBaseDownload
#     req = svc.files().get_media(fileId=file_id)
#     buf = io.BytesIO()
#     dl = MediaIoBaseDownload(buf, req)
#     done = False
#     while not done:
#         _, done = dl.next_chunk()
#     return buf.getvalue()


# def _upload_pdf(svc, name: str, data: bytes, parent: str):
#     from googleapiclient.http import MediaIoBaseUpload
#     existing = _find_file(svc, name, parent)
#     media = MediaIoBaseUpload(io.BytesIO(data), mimetype="application/pdf")
#     if existing:
#         svc.files().update(fileId=existing, media_body=media).execute()
#     else:
#         svc.files().create(
#             body={"name": name, "parents": [parent]},
#             media_body=media, fields="id"
#         ).execute()


# def fetch_excel_from_drive(company_day: str) -> tuple[bytes | None, str | None]:
#     """Download <day>_input.xlsx from Payroll_Automation/<Day>/Input/. Returns (bytes, error)."""
#     svc, err = _gdrive_service()
#     if err:
#         return None, err
#     try:
#         root = _find_folder(svc, GDRIVE_ROOT)
#         if not root:
#             return None, f"Folder '{GDRIVE_ROOT}' not found in Drive."
#         day_f = _find_folder(svc, company_day, root)
#         if not day_f:
#             return None, f"Folder '{company_day}' not found inside '{GDRIVE_ROOT}'."
#         inp_f = _find_folder(svc, "Input", day_f)
#         if not inp_f:
#             return None, f"'Input' folder not found inside '{company_day}'."
#         fname = f"{company_day.lower()}_input.xlsx"
#         fid = _find_file(svc, fname, inp_f)
#         if not fid:
#             return None, f"'{fname}' not found in {company_day}/Input/."
#         return _download(svc, fid), None
#     except Exception as e:
#         return None, f"Drive error: {e}"


# def upload_pdfs_to_drive(company_day: str, period_folder: str, pdf_map: dict) -> str | None:
#     """Upload PDFs to Payroll_Automation/<Day>/Output/<period_folder>/. Returns error or None."""
#     svc, err = _gdrive_service()
#     if err:
#         return err
#     try:
#         root   = _get_or_create_folder(svc, GDRIVE_ROOT)
#         day_f  = _get_or_create_folder(svc, company_day, root)
#         out_f  = _get_or_create_folder(svc, "Output", day_f)
#         per_f  = _get_or_create_folder(svc, period_folder, out_f)
#         for name, data in pdf_map.items():
#             _upload_pdf(svc, name, data, per_f)
#         return None
#     except Exception as e:
#         return f"Drive upload error: {e}"


# # ── Sidebar — Drive connection status ─────────────────────────────────────────
# with st.sidebar:
#     st.header("☁️ Google Drive")
#     _svc, _err = _gdrive_service()
#     if _svc:
#         st.success("✅ Connected")
#     else:
#         st.warning(_err or "Not connected")
#         if GDRIVE_CREDS.exists():
#             if st.button("🔑 Authenticate (one-time)"):
#                 try:
#                     from google_auth_oauthlib.flow import InstalledAppFlow
#                     flow = InstalledAppFlow.from_client_secrets_file(
#                         str(GDRIVE_CREDS), ["https://www.googleapis.com/auth/drive"]
#                     )
#                     creds = flow.run_local_server(port=0)
#                     GDRIVE_TOKEN.write_text(creds.to_json())
#                     st.success("Done! Refresh the page.")
#                 except Exception as e:
#                     st.error(str(e))
#         else:
#             st.caption("Place `gdrive_credentials.json` in `data-driven-files/credentials/` first.")


# # ══════════════════════════════════════════════════════════════════════════════
# # TAB 1 — Upload & Push to Payroll
# # ══════════════════════════════════════════════════════════════════════════════
# with tab_upload:
#     st.markdown(
#         "Select a **company** to auto-load its timesheet from Google Drive, "
#         "or upload a custom Excel to override. Then run Phase 1 automation."
#     )

#     # session state defaults
#     for _k, _v in [
#         ("running", False), ("logs", ""), ("success", None), ("last_run_id", None),
#         ("gdrive_bytes", None), ("gdrive_name", None), ("gdrive_err", None),
#         ("prev_company", None),
#     ]:
#         if _k not in st.session_state:
#             st.session_state[_k] = _v

#     # ── Step 1: Company selector ───────────────────────────────────────────────
#     st.subheader("1. Select Company")
#     selected = st.selectbox(
#         "Company  (sets credentials + auto-loads Drive Excel)",
#         options=list(COMPANIES.keys()),
#     )
#     info = COMPANIES[selected]

#     # Auto-clear cached Drive excel when company changes
#     if st.session_state.prev_company != selected:
#         st.session_state.gdrive_bytes = None
#         st.session_state.gdrive_name  = None
#         st.session_state.gdrive_err   = None
#         st.session_state.prev_company = selected

#     email_display = info["email"] or "*(email not configured)*"
#     st.info(
#         f"👤 **{selected}** — `{email_display}`  \n"
#         f"📁 `{GDRIVE_ROOT}/{selected}/Input/{selected.lower()}_input.xlsx`"
#     )

#     col_load, _ = st.columns([1, 4])
#     with col_load:
#         if st.button("📥 Load from Drive"):
#             with st.spinner("Fetching from Google Drive..."):
#                 data, err = fetch_excel_from_drive(selected)
#             st.session_state.gdrive_bytes = data
#             st.session_state.gdrive_name  = f"{selected.lower()}_input.xlsx" if data else None
#             st.session_state.gdrive_err   = err

#     if st.session_state.gdrive_err:
#         st.error(f"Drive: {st.session_state.gdrive_err}")
#     elif st.session_state.gdrive_bytes:
#         st.success(f"✅ Loaded from Drive: **{st.session_state.gdrive_name}**")

#     # ── Step 2: Custom override ────────────────────────────────────────────────
#     st.subheader("2. Custom Excel override *(optional)*")
#     st.caption("Upload a file here to override the Google Drive file for this run only.")
#     custom_file = st.file_uploader("Choose a custom .xlsx", type=["xlsx"])
#     if custom_file:
#         st.success(f"Override active: **{custom_file.name}**")

#     # Resolve active Excel
#     if custom_file:
#         active_bytes = bytes(custom_file.getbuffer())
#         active_name  = custom_file.name
#         active_src   = f"custom upload ({custom_file.name})"
#     elif st.session_state.gdrive_bytes:
#         active_bytes = st.session_state.gdrive_bytes
#         active_name  = st.session_state.gdrive_name
#         active_src   = f"Google Drive ({active_name})"
#     else:
#         active_bytes = None
#         active_name  = None
#         active_src   = None

#     if active_src:
#         st.caption(f"📄 **Active file:** {active_src}")
#     else:
#         st.caption("⚠️ No Excel loaded. Click **Load from Drive** or upload a custom file.")

#     # ── Step 3: Environment ────────────────────────────────────────────────────
#     st.subheader("3. Environment")
#     env    = st.selectbox("Environment", ["staging", "production", "development"], index=0)
#     headed = st.checkbox("Run browser in headed mode", value=False)

#     # ── Run button ─────────────────────────────────────────────────────────────
#     st.divider()
#     run_clicked = st.button(
#         "🚀 Run Phase 1 — Upload & Push",
#         disabled=st.session_state.running or not active_bytes,
#         type="primary",
#         use_container_width=True,
#     )
#     if not active_bytes:
#         st.caption("Load or upload an Excel file to enable the Run button.")

#     # ── Execution ──────────────────────────────────────────────────────────────
#     if run_clicked and active_bytes:
#         # Save credentials
#         CREDENTIALS_PATH.parent.mkdir(parents=True, exist_ok=True)
#         with open(CREDENTIALS_PATH, "w", encoding="utf-8") as f:
#             json.dump({"credentials": {"username": info["email"], "password": info["password"]}}, f, indent=4)

#         # Save Excel to both expected paths
#         EXCEL_PATH.parent.mkdir(parents=True, exist_ok=True)
#         with open(EXCEL_PATH, "wb") as f:
#             f.write(active_bytes)
#         with open(EXCEL_PATH_3, "wb") as f:
#             f.write(active_bytes)

#         st.session_state.running     = True
#         st.session_state.logs        = ""
#         st.session_state.success     = None
#         st.session_state.last_run_id = None

#         cmd = [sys.executable, "-m", "pytest",
#                "tests/e2e/timesheets/phase1/test_upload_and_push.py",
#                "-s", "--tb=short"]
#         if headed:
#             cmd.append("--headed")

#         env_vars = os.environ.copy()
#         env_vars["NODE_ENV"]         = env
#         env_vars["PYTHONIOENCODING"] = "utf-8"
#         env_vars["PYTHONUTF8"]       = "1"
#         env_vars["COMPANY_DAY"]      = selected   # passed through for Phase 2 awareness

#         st.subheader("4. Live Output")
#         log_box = st.empty()
#         lines: list[str] = [
#             f"\n{'=' * 60}",
#             f"Company : {selected}  ({info['email']})",
#             f"File    : {active_name}  [{active_src}]",
#             f"{'=' * 60}",
#         ]
#         log_box.code("\n".join(lines[-200:]), language="text")

#         try:
#             proc = subprocess.Popen(
#                 cmd, cwd=str(BASE_DIR), env=env_vars,
#                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
#                 text=True, encoding="utf-8", errors="replace", bufsize=1,
#             )
#             for line in proc.stdout:
#                 lines.append(line.rstrip())
#                 log_box.code("\n".join(lines[-200:]), language="text")
#             proc.wait()
#             ok = proc.returncode == 0
#             lines.append(f"\n[{'PASSED' if ok else 'FAILED'}]")
#         except Exception as e:
#             lines.append(f"ERROR: {e}")
#             ok = False

#         log_box.code("\n".join(lines[-200:]), language="text")

#         try:
#             if JOBS_FILE.exists():
#                 jobs = json.loads(JOBS_FILE.read_text(encoding="utf-8"))
#                 if jobs:
#                     st.session_state.last_run_id = jobs[-1]["run_id"]
#         except Exception:
#             pass

#         st.session_state.logs    = "\n".join(lines)
#         st.session_state.success = ok
#         st.session_state.running = False
#         st.rerun()

#     # ── Previous run output ────────────────────────────────────────────────────
#     if st.session_state.logs and not st.session_state.running:
#         st.subheader("4. Output")
#         with st.expander("Show full log", expanded=(st.session_state.success is False)):
#             st.code(st.session_state.logs, language="text")

#     if st.session_state.success is True:
#         st.success("Phase 1 completed! Payroll push submitted.")
#         if st.session_state.last_run_id:
#             st.info(
#                 f"**run_id:** `{st.session_state.last_run_id}`  \n"
#                 "Run Phase 2 in 4-5 hours once the payroll overview is ready."
#             )
#     elif st.session_state.success is False:
#         st.error("Phase 1 failed. Check the output log above.")


# # ══════════════════════════════════════════════════════════════════════════════
# # TAB 2 — Compare Paystubs  (unchanged from original)
# # ══════════════════════════════════════════════════════════════════════════════
# with tab_compare:
#     st.markdown("Upload two paystub PDFs — parsed locally using pdfplumber, no AI needed.")

#     st.subheader("Upload Paystubs")
#     col_a, col_b = st.columns(2)
#     with col_a:
#         st.markdown("**Paystub 1**")
#         pdf_a = st.file_uploader("Upload PDF (Week 1)", type=["pdf"], key="pdf_a")
#     with col_b:
#         st.markdown("**Paystub 2**")
#         pdf_b = st.file_uploader("Upload PDF (Week 2)", type=["pdf"], key="pdf_b")

#     compare_clicked = st.button(
#         "🔍 Compare Paystubs",
#         disabled=(pdf_a is None or pdf_b is None),
#         type="primary",
#         use_container_width=True,
#     )
#     if pdf_a is None or pdf_b is None:
#         st.caption("Upload both PDFs above to enable comparison.")

#     if compare_clicked and pdf_a and pdf_b:
#         try:
#             with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f1:
#                 f1.write(pdf_a.read()); path1 = f1.name
#             with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f2:
#                 f2.write(pdf_b.read()); path2 = f2.name
#             stubs1 = parse_all_paystubs(path1)
#             stubs2 = parse_all_paystubs(path2)
#         except Exception as e:
#             st.error(f"Failed to parse PDFs: {e}"); st.stop()
#         finally:
#             for p in (path1, path2):
#                 try: os.unlink(p)
#                 except Exception: pass

#         map1 = {s.employee_id: s for s in stubs1 if s.employee_id}
#         map2 = {s.employee_id: s for s in stubs2 if s.employee_id}
#         all_ids = sorted(set(map1) | set(map2))
#         if not all_ids:
#             st.error("Could not extract any employee IDs from the uploaded PDFs."); st.stop()

#         import pandas as pd

#         def render_summary(col, stub, label):
#             with col:
#                 st.markdown(f"**{label}**")
#                 st.markdown(f"- **Pay Period:** {stub.pay_period_start} – {stub.pay_period_end}")
#                 st.markdown(f"- **Pay Day:** {stub.pay_day}")
#                 st.markdown(f"- **Gross Pay:** ${stub.gross_pay:,.2f}")
#                 st.markdown(f"- **Net Pay:** ${stub.net_pay:,.2f}")

#         for emp_id in all_ids:
#             s1, s2 = map1.get(emp_id), map2.get(emp_id)
#             st.subheader(f"👤 {(s1 or s2).employee_name} (ID: {emp_id})")
#             if not s1 or not s2:
#                 st.warning(f"Employee only in {'PDF 2' if not s1 else 'PDF 1'}"); continue
#             c1, c2 = st.columns(2)
#             render_summary(c1, s1, f"PDF 1 — {pdf_a.name}")
#             render_summary(c2, s2, f"PDF 2 — {pdf_b.name}")
#             diffs, warns = compare_stubs(s1, s2)
#             if diffs:
#                 st.dataframe(pd.DataFrame(diffs), use_container_width=True, hide_index=True)
#             else:
#                 st.success("No differences.")
#             for w in (validate_stub(s1, "PDF1") + validate_stub(s2, "PDF2") + warns):
#                 st.warning(w)
#             st.divider()


# # ══════════════════════════════════════════════════════════════════════════════
# # TAB 3 — View Submitted Jobs
# # ══════════════════════════════════════════════════════════════════════════════
# with tab_jobs:
#     st.markdown("All payroll runs submitted by Phase 1.")
#     if st.button("Refresh", key="refresh_jobs"):
#         st.rerun()

#     if not JOBS_FILE.exists():
#         st.info("No jobs found yet. Run Phase 1 first.")
#     else:
#         try:
#             jobs = json.loads(JOBS_FILE.read_text(encoding="utf-8"))
#         except Exception as e:
#             st.error(f"Could not load jobs.json: {e}"); jobs = []

#         if not jobs:
#             st.info("No jobs found yet.")
#         else:
#             import pandas as pd
#             rows = [{
#                 "run_id":    j.get("run_id",""),
#                 "username":  j.get("username",""),
#                 "period":    f"{j.get('pay_period_start','?')} to {j.get('pay_period_end','?')}",
#                 "file":      j.get("timesheet_file",""),
#                 "status":    j.get("status","?"),
#                 "submitted": j.get("phase1_completed_at",""),
#             } for j in reversed(jobs)]
#             df = pd.DataFrame(rows)
#             def _col(v):
#                 if v=="COMPLETE": return "background-color:#d4edda;color:#155724"
#                 if v=="FAILED":   return "background-color:#f8d7da;color:#721c24"
#                 return "background-color:#fff3cd;color:#856404"
#             st.dataframe(df.style.map(_col, subset=["status"]), use_container_width=True, hide_index=True)
#             st.caption(f"Total: {len(jobs)} | Waiting: {sum(1 for j in jobs if j.get('status')=='WAITING')} | Complete: {sum(1 for j in jobs if j.get('status')=='COMPLETE')} | Failed: {sum(1 for j in jobs if j.get('status')=='FAILED')}")


"""
Phase 1 — Timesheet Bulk Upload UI
Tab 1: Select company (loads Excel from Google Drive automatically), run Phase 1 automation.
Tab 2: Compare two paystub PDFs.
Tab 3: View submitted payroll jobs (ready for Phase 2).

Google Drive structure:
  Payroll_Automation/<Day>/Input/<day>_input.xlsx
"""

import io
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).parent))
from paystub_validator import parse_all_paystubs, validate_stub, compare_stubs
from generate_report import _stub_to_dict, _call_claude, _markdown_to_docx, REVIEWERS
from datetime import datetime

# ── Paths ──────────────────────────────────────────────────────────────────────
BASE_DIR         = Path(__file__).parent
CREDENTIALS_PATH = BASE_DIR / "data-driven-files" / "credentials" / "credentials.json"
EXCEL_PATH       = BASE_DIR / "data-driven-files" / "timesheets" / "timesheet_upload.xlsx"
EXCEL_PATH_3     = BASE_DIR / "data-driven-files" / "timesheets" / "timesheet_upload_3rdupload.xlsx"
JOBS_FILE        = BASE_DIR / "data-driven-files" / "jobs" / "jobs.json"
GDRIVE_TOKEN     = BASE_DIR / "data-driven-files" / "credentials" / "gdrive_token.json"
GDRIVE_CREDS     = BASE_DIR / "data-driven-files" / "credentials" / "gdrive_credentials.json"

# ── Company definitions ────────────────────────────────────────────────────────
COMPANIES = {
    "Monday":    {"email": "molly.muller@lumberfi.com",  "password": "123456"},
    "Tuesday":   {"email": "neel.madi@lumberfi.com",     "password": "123456"},
    "Wednesday": {"email": "wednesday@lumberfi.com",      "password": "123456"},
    "Thursday":  {"email": "hari.red@lumberfi.com",       "password": "123456"},
    "Friday":    {"email": "testing@gmail.com",                            "password": "123456"},
}
GDRIVE_ROOT = "Payroll_Automation"

# ── Page config ────────────────────────────────────────────────────────────────
st.set_page_config(page_title="Timesheet Upload — Phase 1", page_icon="📋", layout="centered")
st.title("📋 Timesheet Upload — Phase 1")

tab_upload, tab_compare, tab_jobs = st.tabs(["Upload & Push", "Compare Paystubs", "View Jobs"])


# ════════════════════════════════════════════════════════════════════════════════
# GOOGLE DRIVE HELPERS
# ════════════════════════════════════════════════════════════════════════════════

def _gdrive_service():
    """Return (service, error_str). error_str is None on success."""
    try:
        from google.oauth2.credentials import Credentials
        from google.auth.transport.requests import Request
        from googleapiclient.discovery import build
        SCOPES = ["https://www.googleapis.com/auth/drive"]
        if not GDRIVE_CREDS.exists():
            return None, "gdrive_credentials.json not found in data-driven-files/credentials/"
        creds = None
        if GDRIVE_TOKEN.exists():
            creds = Credentials.from_authorized_user_file(str(GDRIVE_TOKEN), SCOPES)
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
            GDRIVE_TOKEN.write_text(creds.to_json())
        if not creds or not creds.valid:
            return None, "Not authenticated. Use sidebar to run OAuth flow."
        return build("drive", "v3", credentials=creds), None
    except Exception as e:
        return None, str(e)


def _find_folder(svc, name: str, parent: str = None) -> str | None:
    q = f"name='{name}' and mimeType='application/vnd.google-apps.folder' and trashed=false"
    if parent:
        q += f" and '{parent}' in parents"
    r = svc.files().list(q=q, fields="files(id)").execute()
    f = r.get("files", [])
    return f[0]["id"] if f else None


def _create_folder(svc, name: str, parent: str = None) -> str:
    meta = {"name": name, "mimeType": "application/vnd.google-apps.folder"}
    if parent:
        meta["parents"] = [parent]
    return svc.files().create(body=meta, fields="id").execute()["id"]


def _get_or_create_folder(svc, name: str, parent: str = None) -> str:
    fid = _find_folder(svc, name, parent)
    return fid if fid else _create_folder(svc, name, parent)


def _find_file(svc, name: str, parent: str):
    q = f"name='{name}' and '{parent}' in parents and trashed=false"
    r = svc.files().list(q=q, fields="files(id)").execute()
    f = r.get("files", [])
    return f[0]["id"] if f else None


def _download(svc, file_id: str) -> bytes:
    from googleapiclient.http import MediaIoBaseDownload
    req = svc.files().get_media(fileId=file_id)
    buf = io.BytesIO()
    dl = MediaIoBaseDownload(buf, req)
    done = False
    while not done:
        _, done = dl.next_chunk()
    return buf.getvalue()


def _upload_pdf(svc, name: str, data: bytes, parent: str):
    from googleapiclient.http import MediaIoBaseUpload
    existing = _find_file(svc, name, parent)
    media = MediaIoBaseUpload(io.BytesIO(data), mimetype="application/pdf")
    if existing:
        svc.files().update(fileId=existing, media_body=media).execute()
    else:
        svc.files().create(
            body={"name": name, "parents": [parent]},
            media_body=media, fields="id"
        ).execute()


def fetch_excel_from_drive(company_day: str) -> tuple[bytes | None, str | None]:
    """Download <day>_input.xlsx from Payroll_Automation/<Day>/Input/. Returns (bytes, error)."""
    svc, err = _gdrive_service()
    if err:
        return None, err
    try:
        root = _find_folder(svc, GDRIVE_ROOT)
        if not root:
            return None, f"Folder '{GDRIVE_ROOT}' not found in Drive."
        day_f = _find_folder(svc, company_day, root)
        if not day_f:
            return None, f"Folder '{company_day}' not found inside '{GDRIVE_ROOT}'."
        inp_f = _find_folder(svc, "Input", day_f)
        if not inp_f:
            return None, f"'Input' folder not found inside '{company_day}'."
        fname = f"{company_day.lower()}_input.xlsx"
        fid = _find_file(svc, fname, inp_f)
        if not fid:
            return None, f"'{fname}' not found in {company_day}/Input/."
        return _download(svc, fid), None
    except Exception as e:
        return None, f"Drive error: {e}"


def upload_pdfs_to_drive(company_day: str, period_folder: str, pdf_map: dict) -> str | None:
    """Upload PDFs to Payroll_Automation/<Day>/Output/<period_folder>/. Returns error or None."""
    svc, err = _gdrive_service()
    if err:
        return err
    try:
        root   = _get_or_create_folder(svc, GDRIVE_ROOT)
        day_f  = _get_or_create_folder(svc, company_day, root)
        out_f  = _get_or_create_folder(svc, "Output", day_f)
        per_f  = _get_or_create_folder(svc, period_folder, out_f)
        for name, data in pdf_map.items():
            _upload_pdf(svc, name, data, per_f)
        return None
    except Exception as e:
        return f"Drive upload error: {e}"


# ── Sidebar — Drive connection status ─────────────────────────────────────────
with st.sidebar:
    st.header("☁️ Google Drive")
    _svc, _err = _gdrive_service()
    if _svc:
        st.success("✅ Connected")
    else:
        st.warning(_err or "Not connected")
        if GDRIVE_CREDS.exists():
            if st.button("🔑 Authenticate (one-time)"):
                try:
                    from google_auth_oauthlib.flow import InstalledAppFlow
                    flow = InstalledAppFlow.from_client_secrets_file(
                        str(GDRIVE_CREDS), ["https://www.googleapis.com/auth/drive"]
                    )
                    creds = flow.run_local_server(port=0)
                    GDRIVE_TOKEN.write_text(creds.to_json())
                    st.success("Done! Refresh the page.")
                except Exception as e:
                    st.error(str(e))
        else:
            st.caption("Place `gdrive_credentials.json` in `data-driven-files/credentials/` first.")


# ══════════════════════════════════════════════════════════════════════════════
# TAB 1 — Upload & Push to Payroll
# ══════════════════════════════════════════════════════════════════════════════
with tab_upload:
    st.markdown(
        "Select a **company** to auto-load its timesheet from Google Drive, "
        "or upload a custom Excel to override. Then run Phase 1 automation."
    )

    # session state defaults
    for _k, _v in [
        ("running", False), ("logs", ""), ("success", None), ("last_run_id", None),
        ("gdrive_bytes", None), ("gdrive_name", None), ("gdrive_err", None),
        ("prev_company", None),
    ]:
        if _k not in st.session_state:
            st.session_state[_k] = _v

    # ── Step 1: Company selector ───────────────────────────────────────────────
    st.subheader("1. Select Company")
    selected = st.selectbox(
        "Company  (sets credentials + auto-loads Drive Excel)",
        options=list(COMPANIES.keys()),
    )
    info = COMPANIES[selected]

    # Auto-clear cached Drive excel when company changes
    if st.session_state.prev_company != selected:
        st.session_state.gdrive_bytes = None
        st.session_state.gdrive_name  = None
        st.session_state.gdrive_err   = None
        st.session_state.prev_company = selected

    email_display = info["email"] or "*(email not configured)*"
    st.info(
        f"👤 **{selected}** — `{email_display}`  \n"
        f"📁 `{GDRIVE_ROOT}/{selected}/Input/{selected.lower()}_input.xlsx`"
    )

    col_load, _ = st.columns([1, 4])
    with col_load:
        if st.button("📥 Load from Drive"):
            with st.spinner("Fetching from Google Drive..."):
                data, err = fetch_excel_from_drive(selected)
            st.session_state.gdrive_bytes = data
            st.session_state.gdrive_name  = f"{selected.lower()}_input.xlsx" if data else None
            st.session_state.gdrive_err   = err

    if st.session_state.gdrive_err:
        st.error(f"Drive: {st.session_state.gdrive_err}")
    elif st.session_state.gdrive_bytes:
        st.success(f"✅ Loaded from Drive: **{st.session_state.gdrive_name}**")

    # ── Step 2: Custom override ────────────────────────────────────────────────
    st.subheader("2. Custom Excel override *(optional)*")
    st.caption("Upload a file here to override the Google Drive file for this run only.")
    custom_file = st.file_uploader("Choose a custom .xlsx", type=["xlsx"])
    if custom_file:
        st.success(f"Override active: **{custom_file.name}**")

    # Resolve active Excel
    if custom_file:
        active_bytes = bytes(custom_file.getbuffer())
        active_name  = custom_file.name
        active_src   = f"custom upload ({custom_file.name})"
    elif st.session_state.gdrive_bytes:
        active_bytes = st.session_state.gdrive_bytes
        active_name  = st.session_state.gdrive_name
        active_src   = f"Google Drive ({active_name})"
    else:
        active_bytes = None
        active_name  = None
        active_src   = None

    if active_src:
        st.caption(f"📄 **Active file:** {active_src}")
    else:
        st.caption("⚠️ No Excel loaded. Click **Load from Drive** or upload a custom file.")

    # ── Step 3: Environment ────────────────────────────────────────────────────
    st.subheader("3. Environment")
    env    = st.selectbox("Environment", ["staging", "production", "development"], index=0)
    headed = st.checkbox("Run browser in headed mode", value=False)

    # ── Run button ─────────────────────────────────────────────────────────────
    st.divider()
    run_clicked = st.button(
        "🚀 Run Phase 1 — Upload & Push",
        disabled=st.session_state.running or not active_bytes,
        type="primary",
        use_container_width=True,
    )
    if not active_bytes:
        st.caption("Load or upload an Excel file to enable the Run button.")

    # ── Execution ──────────────────────────────────────────────────────────────
    if run_clicked and active_bytes:
        # Save credentials
        CREDENTIALS_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(CREDENTIALS_PATH, "w", encoding="utf-8") as f:
            json.dump({"credentials": {"username": info["email"], "password": info["password"]}}, f, indent=4)

        # Save Excel to both expected paths
        EXCEL_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(EXCEL_PATH, "wb") as f:
            f.write(active_bytes)
        with open(EXCEL_PATH_3, "wb") as f:
            f.write(active_bytes)

        st.session_state.running     = True
        st.session_state.logs        = ""
        st.session_state.success     = None
        st.session_state.last_run_id = None

        cmd = [sys.executable, "-m", "pytest",
               "tests/e2e/timesheets/phase1/test_upload_and_push.py",
               "-s", "--tb=short"]
        if headed:
            cmd.append("--headed")

        env_vars = os.environ.copy()
        env_vars["NODE_ENV"]         = env
        env_vars["PYTHONIOENCODING"] = "utf-8"
        env_vars["PYTHONUTF8"]       = "1"
        env_vars["COMPANY_DAY"]      = selected   # passed through for Phase 2 awareness

        st.subheader("4. Live Output")
        log_box = st.empty()
        lines: list[str] = [
            f"\n{'=' * 60}",
            f"Company : {selected}  ({info['email']})",
            f"File    : {active_name}  [{active_src}]",
            f"{'=' * 60}",
        ]
        log_box.code("\n".join(lines[-200:]), language="text")

        try:
            proc = subprocess.Popen(
                cmd, cwd=str(BASE_DIR), env=env_vars,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace", bufsize=1,
            )
            for line in proc.stdout:
                lines.append(line.rstrip())
                log_box.code("\n".join(lines[-200:]), language="text")
            proc.wait()
            ok = proc.returncode == 0
            lines.append(f"\n[{'PASSED' if ok else 'FAILED'}]")
        except Exception as e:
            lines.append(f"ERROR: {e}")
            ok = False

        log_box.code("\n".join(lines[-200:]), language="text")

        try:
            if JOBS_FILE.exists():
                jobs = json.loads(JOBS_FILE.read_text(encoding="utf-8"))
                if jobs:
                    st.session_state.last_run_id = jobs[-1]["run_id"]
        except Exception:
            pass

        st.session_state.logs    = "\n".join(lines)
        st.session_state.success = ok
        st.session_state.running = False
        st.rerun()

    # ── Previous run output ────────────────────────────────────────────────────
    if st.session_state.logs and not st.session_state.running:
        st.subheader("4. Output")
        with st.expander("Show full log", expanded=(st.session_state.success is False)):
            st.code(st.session_state.logs, language="text")

    if st.session_state.success is True:
        st.success("Phase 1 completed! Payroll push submitted.")
        if st.session_state.last_run_id:
            st.info(
                f"**run_id:** `{st.session_state.last_run_id}`  \n"
                "Run Phase 2 in 4-5 hours once the payroll overview is ready."
            )
    elif st.session_state.success is False:
        st.error("Phase 1 failed. Check the output log above.")


# ══════════════════════════════════════════════════════════════════════════════
# ══════════════════════════════════════════════════════════════════════════════
# TAB 2 — Compare Paystubs
# ══════════════════════════════════════════════════════════════════════════════
with tab_compare:
    st.markdown("Compare two paystub PDFs — select from **Google Drive** or upload from your device.")

    # ── Drive browser helpers ──────────────────────────────────────────────────

    def _list_folders(svc, parent_id: str) -> list[dict]:
        """List all subfolders inside a parent folder."""
        q = f"'{parent_id}' in parents and mimeType='application/vnd.google-apps.folder' and trashed=false"
        r = svc.files().list(q=q, fields="files(id, name)", orderBy="name").execute()
        return r.get("files", [])

    def _list_pdfs(svc, parent_id: str) -> list[dict]:
        """List all PDF files inside a folder."""
        q = f"'{parent_id}' in parents and mimeType='application/pdf' and trashed=false"
        r = svc.files().list(q=q, fields="files(id, name)", orderBy="name").execute()
        return r.get("files", [])

    def _build_drive_pdf_picker(key_prefix: str, label: str) -> tuple[bytes | None, str | None]:
        """
        Render a Drive folder browser for picking a PDF.
        Returns (pdf_bytes, filename) or (None, None).
        """
        svc, err = _gdrive_service()
        if err:
            st.warning(f"Drive not connected: {err}")
            return None, None

        # Find root folder
        root_id = _find_folder(svc, GDRIVE_ROOT)
        if not root_id:
            st.warning(f"'{GDRIVE_ROOT}' folder not found in Drive.")
            return None, None

        # ── Level 1: Day folder (Monday/Tuesday/etc) ──────────────────────────
        day_folders = _list_folders(svc, root_id)
        if not day_folders:
            st.warning("No day folders found in Payroll_Automation.")
            return None, None

        day_options = {f["name"]: f["id"] for f in day_folders}
        selected_day = st.selectbox(
            f"📁 Company folder",
            options=list(day_options.keys()),
            key=f"{key_prefix}_day",
        )
        day_id = day_options[selected_day]

        # ── Level 2: Output folder ────────────────────────────────────────────
        output_id = _find_folder(svc, "Output", day_id)
        if not output_id:
            st.warning(f"No 'Output' folder found in {selected_day}.")
            return None, None

        # ── Level 3: Pay period folders ───────────────────────────────────────
        period_folders = _list_folders(svc, output_id)
        if not period_folders:
            st.warning(f"No pay period folders found in {selected_day}/Output/.")
            return None, None

        period_options = {f["name"]: f["id"] for f in period_folders}
        selected_period = st.selectbox(
            f"📅 Pay period folder",
            options=list(period_options.keys()),
            key=f"{key_prefix}_period",
        )
        period_id = period_options[selected_period]

        # ── Level 4: PDF files ────────────────────────────────────────────────
        pdf_files = _list_pdfs(svc, period_id)
        if not pdf_files:
            st.warning(f"No PDF files found in {selected_day}/Output/{selected_period}/.")
            return None, None

        pdf_options = {f["name"]: f["id"] for f in pdf_files}
        selected_pdf = st.selectbox(
            f"📄 Select PDF file",
            options=list(pdf_options.keys()),
            key=f"{key_prefix}_pdf",
        )

        # Download button
        if st.button(f"📥 Load from Drive", key=f"{key_prefix}_load"):
            with st.spinner(f"Downloading {selected_pdf}..."):
                try:
                    data = _download(svc, pdf_options[selected_pdf])
                    st.session_state[f"{key_prefix}_bytes"] = data
                    st.session_state[f"{key_prefix}_name"]  = selected_pdf
                    st.success(f"✅ Loaded: **{selected_pdf}**")
                except Exception as e:
                    st.error(f"Download failed: {e}")
                    st.session_state[f"{key_prefix}_bytes"] = None
                    st.session_state[f"{key_prefix}_name"]  = None

        if st.session_state.get(f"{key_prefix}_bytes"):
            st.caption(f"✅ Ready: **{st.session_state[f'{key_prefix}_name']}**")
            return st.session_state[f"{key_prefix}_bytes"], st.session_state[f"{key_prefix}_name"]

        return None, None

    # ── Session state for compare tab ──────────────────────────────────────────
    for _k in ["cmp_a_bytes", "cmp_a_name", "cmp_b_bytes", "cmp_b_name",
               "cmp_report_data", "cmp_report_markdown", "cmp_report_docx_bytes", "cmp_report_company",
               "cmp_log_text", "cmp_log_name"]:
        if _k not in st.session_state:
            st.session_state[_k] = None

    # ── PDF A ──────────────────────────────────────────────────────────────────
    st.subheader("Paystub 1 — This Week")
    source_a = st.radio(
        "Source for Paystub 1",
        options=["Google Drive", "Upload from device"],
        horizontal=True,
        key="source_a",
    )

    pdf_a_bytes, pdf_a_name = None, None

    if source_a == "Google Drive":
        with st.container():
            pdf_a_bytes, pdf_a_name = _build_drive_pdf_picker("cmp_a", "Paystub 1")
    else:
        local_a = st.file_uploader("Upload Paystub 1 PDF", type=["pdf"], key="local_pdf_a")
        if local_a:
            pdf_a_bytes = local_a.read()
            pdf_a_name  = local_a.name
            st.session_state["cmp_a_bytes"] = pdf_a_bytes
            st.session_state["cmp_a_name"]  = pdf_a_name
            st.success(f"✅ Loaded: **{pdf_a_name}**")
        elif st.session_state["cmp_a_bytes"]:
            pdf_a_bytes = st.session_state["cmp_a_bytes"]
            pdf_a_name  = st.session_state["cmp_a_name"]

    st.divider()

    # ── PDF B ──────────────────────────────────────────────────────────────────
    st.subheader("Paystub 2 — Previous Week")
    source_b = st.radio(
        "Source for Paystub 2",
        options=["Google Drive", "Upload from device"],
        horizontal=True,
        key="source_b",
    )

    pdf_b_bytes, pdf_b_name = None, None

    if source_b == "Google Drive":
        with st.container():
            pdf_b_bytes, pdf_b_name = _build_drive_pdf_picker("cmp_b", "Paystub 2")
    else:
        local_b = st.file_uploader("Upload Paystub 2 PDF", type=["pdf"], key="local_pdf_b")
        if local_b:
            pdf_b_bytes = local_b.read()
            pdf_b_name  = local_b.name
            st.session_state["cmp_b_bytes"] = pdf_b_bytes
            st.session_state["cmp_b_name"]  = pdf_b_name
            st.success(f"✅ Loaded: **{pdf_b_name}**")
        elif st.session_state["cmp_b_bytes"]:
            pdf_b_bytes = st.session_state["cmp_b_bytes"]
            pdf_b_name  = st.session_state["cmp_b_name"]

    st.divider()

    # ── Phase 2 Run Log (optional) ─────────────────────────────────────────────
    st.subheader("Phase 2 Run Log *(optional)*")
    st.caption(
        "Load `phase2_run.log` from Google Drive (same Output folder as the paystubs) "
        "or upload from your device. The log is included in the generated report."
    )
    _log_source = st.radio(
        "Log source", ["Google Drive", "Upload from device", "None"],
        horizontal=True, key="log_source",
    )

    if _log_source == "Google Drive":
        _log_svc, _log_err = _gdrive_service()
        if _log_err:
            st.warning(f"Drive not connected: {_log_err}")
        else:
            _log_root = _find_folder(_log_svc, GDRIVE_ROOT)
            if _log_root:
                _log_days = _log_svc.files().list(
                    q=f"'{_log_root}' in parents and mimeType='application/vnd.google-apps.folder' and trashed=false",
                    fields="files(id, name)", orderBy="name",
                ).execute().get("files", [])
                _log_day_opts = {f["name"]: f["id"] for f in _log_days}
                _log_day_sel = st.selectbox("Company folder", list(_log_day_opts), key="log_day")
                _log_out = _find_folder(_log_svc, "Output", _log_day_opts[_log_day_sel])
                if _log_out:
                    _log_periods = _log_svc.files().list(
                        q=f"'{_log_out}' in parents and mimeType='application/vnd.google-apps.folder' and trashed=false",
                        fields="files(id, name)", orderBy="name",
                    ).execute().get("files", [])
                    _log_per_opts = {f["name"]: f["id"] for f in _log_periods}
                    if _log_per_opts:
                        _log_per_sel = st.selectbox("Pay period folder", list(_log_per_opts), key="log_period")
                        _log_fid = _find_file(_log_svc, "phase2_run.log", _log_per_opts[_log_per_sel])
                        if _log_fid:
                            if st.button("📥 Load log from Drive", key="load_log_drive"):
                                with st.spinner("Downloading log..."):
                                    _lbytes = _download(_log_svc, _log_fid)
                                st.session_state["cmp_log_text"] = _lbytes.decode("utf-8", errors="replace")
                                st.session_state["cmp_log_name"] = "phase2_run.log"
                                st.success("✅ Log loaded from Drive")
                        else:
                            st.caption("No `phase2_run.log` found in that folder.")
    elif _log_source == "Upload from device":
        _log_upload = st.file_uploader("Upload phase2_run.log", type=["log", "txt"], key="log_upload")
        if _log_upload:
            st.session_state["cmp_log_text"] = _log_upload.read().decode("utf-8", errors="replace")
            st.session_state["cmp_log_name"] = _log_upload.name
            st.success(f"✅ Log loaded: **{_log_upload.name}**")
    else:
        st.session_state["cmp_log_text"] = None
        st.session_state["cmp_log_name"] = None

    if st.session_state.get("cmp_log_text"):
        st.caption(f"📄 Log ready: **{st.session_state['cmp_log_name']}**")
        with st.expander("Preview log"):
            st.code(st.session_state["cmp_log_text"][:3000], language="text")

    st.divider()

    # ── Compare button ─────────────────────────────────────────────────────────
    compare_ready = pdf_a_bytes is not None and pdf_b_bytes is not None
    compare_clicked = st.button(
        "🔍 Compare Paystubs",
        disabled=not compare_ready,
        type="primary",
        use_container_width=True,
    )
    if not compare_ready:
        missing = []
        if not pdf_a_bytes: missing.append("Paystub 1")
        if not pdf_b_bytes: missing.append("Paystub 2")
        st.caption(f"Still needed: {', '.join(missing)}")

    # ── Comparison logic ───────────────────────────────────────────────────────
    if compare_clicked and pdf_a_bytes and pdf_b_bytes:
        try:
            with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f1:
                f1.write(pdf_a_bytes); path1 = f1.name
            with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f2:
                f2.write(pdf_b_bytes); path2 = f2.name
            stubs1 = parse_all_paystubs(path1)
            stubs2 = parse_all_paystubs(path2)
        except Exception as e:
            st.error(f"Failed to parse PDFs: {e}"); st.stop()
        finally:
            for p in (path1, path2):
                try: os.unlink(p)
                except Exception: pass

        map1 = {s.employee_id: s for s in stubs1 if s.employee_id}
        map2 = {s.employee_id: s for s in stubs2 if s.employee_id}
        all_ids = sorted(set(map1) | set(map2))
        if not all_ids:
            st.error("Could not extract any employee IDs from the uploaded PDFs.")
            st.stop()

        import pandas as pd

        def render_summary(col, stub, label):
            with col:
                st.markdown(f"**{label}**")
                st.markdown(f"- **Pay Period:** {stub.pay_period_start} – {stub.pay_period_end}")
                st.markdown(f"- **Pay Day:** {stub.pay_day}")
                st.markdown(f"- **Gross Pay:** ${stub.gross_pay:,.2f}")
                st.markdown(f"- **Net Pay:** ${stub.net_pay:,.2f}")

        employees_for_report = []

        for emp_id in all_ids:
            s1, s2 = map1.get(emp_id), map2.get(emp_id)
            st.subheader(f"👤 {(s1 or s2).employee_name} (ID: {emp_id})")
            if not s1 or not s2:
                st.warning(f"Employee only in {'Paystub 2' if not s1 else 'Paystub 1'}")
                _vw = (validate_stub(s1, f"Paystub1/{emp_id}") if s1
                       else validate_stub(s2, f"Paystub2/{emp_id}"))
                employees_for_report.append({
                    "employee_id":         emp_id,
                    "employee_name":       (s1 or s2).employee_name,
                    "current_stub":        _stub_to_dict(s1) if s1 else None,
                    "previous_stub":       _stub_to_dict(s2) if s2 else None,
                    "differences":         [],
                    "validation_warnings": _vw,
                    "comparison_warnings": [],
                    "status":              "NEW" if not s2 else "MISSING",
                })
                continue
            c1, c2 = st.columns(2)
            render_summary(c1, s1, f"Paystub 1 — {pdf_a_name}")
            render_summary(c2, s2, f"Paystub 2 — {pdf_b_name}")
            diffs, warns = compare_stubs(s1, s2)
            val_warns = validate_stub(s1, "Paystub1") + validate_stub(s2, "Paystub2")
            if diffs:
                st.dataframe(pd.DataFrame(diffs), use_container_width=True, hide_index=True)
            else:
                st.success("No differences.")
            for w in (val_warns + warns):
                st.warning(w)
            st.divider()
            employees_for_report.append({
                "employee_id":         emp_id,
                "employee_name":       (s1 or s2).employee_name,
                "current_stub":        _stub_to_dict(s1),
                "previous_stub":       _stub_to_dict(s2),
                "differences":         diffs,
                "validation_warnings": val_warns,
                "comparison_warnings": warns,
                "status":              "OK" if not diffs else "CHANGED",
            })

        # ── Store comparison results for report generation ─────────────────────
        _cg = sum(s.gross_pay for s in map1.values())
        _cn = sum(s.net_pay   for s in map1.values())
        _pg = sum(s.gross_pay for s in map2.values())
        _pn = sum(s.net_pay   for s in map2.values())
        st.session_state["cmp_report_data"] = {
            "company_day":     "",
            "reviewer":        "",
            "generated_at":    datetime.now().strftime("%B %d, %Y %I:%M %p"),
            "current_period":  f"{stubs1[0].pay_period_start} – {stubs1[0].pay_period_end}" if stubs1 else "Unknown",
            "previous_period": f"{stubs2[0].pay_period_start} – {stubs2[0].pay_period_end}" if stubs2 else "No previous paystub",
            "total_employees": len(all_ids),
            "employees":       employees_for_report,
            "totals": {
                "current_gross":  _cg,
                "current_net":    _cn,
                "previous_gross": _pg,
                "previous_net":   _pn,
                "gross_delta":    _cg - _pg,
                "net_delta":      _cn - _pn,
            },
            "has_previous": bool(stubs2),
            "run_log": st.session_state.get("cmp_log_text") or "",
        }
        st.session_state["cmp_report_markdown"]   = None
        st.session_state["cmp_report_docx_bytes"] = None
        st.session_state["cmp_report_company"]    = None


    # ── Generate Report ────────────────────────────────────────────────────────
    if st.session_state.get("cmp_report_data"):
        st.divider()
        st.subheader("Generate Report")

        report_company = st.selectbox(
            "Company",
            options=list(REVIEWERS.keys()),
            key="report_company",
        )

        gen_clicked = st.button(
            "Generate Report",
            type="primary",
            use_container_width=True,
            key="gen_report_btn",
        )

        if gen_clicked:
            _rdata = dict(st.session_state["cmp_report_data"])
            _rdata["company_day"] = report_company
            _rdata["reviewer"]    = REVIEWERS[report_company]
            with st.spinner("Calling Claude API — generating report..."):
                try:
                    _md = _call_claude(_rdata)
                    st.session_state["cmp_report_markdown"] = _md
                    st.session_state["cmp_report_company"]  = report_company
                    with tempfile.NamedTemporaryFile(suffix=".docx", delete=False) as _tmp:
                        _tmp_path = _tmp.name
                    _markdown_to_docx(_md, _tmp_path, report_company)
                    with open(_tmp_path, "rb") as _f:
                        st.session_state["cmp_report_docx_bytes"] = _f.read()
                    try: os.unlink(_tmp_path)
                    except Exception: pass
                except Exception as _e:
                    st.error(f"Report generation failed: {_e}")

        if st.session_state.get("cmp_report_markdown"):
            with st.expander("Preview Report", expanded=False):
                st.markdown(st.session_state["cmp_report_markdown"])

        if st.session_state.get("cmp_report_docx_bytes"):
            _cday = st.session_state.get("cmp_report_company", "report")
            _fname = f"payroll_report_{_cday.lower()}_{datetime.now().strftime('%Y%m%d')}.docx"

            st.download_button(
                "Download .docx Report",
                data=st.session_state["cmp_report_docx_bytes"],
                file_name=_fname,
                mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                use_container_width=True,
                key="download_report_btn",
            )

            # ── Send to Slack ──────────────────────────────────────────────────
            st.markdown("**Send to Slack**")
            _slack_token = os.environ.get("SLACK_BOT_TOKEN")
            if not _slack_token:
                st.caption("Add `SLACK_BOT_TOKEN` to your `.env` file to enable Slack sending.")
            else:
                _slack_channel = st.text_input(
                    "Slack channel ID or name (e.g. C01234ABCDE or #payroll-reports)",
                    value="C0AT9GNHFHU",
                    key="slack_channel_input",
                )
                st.caption("Tip: paste the channel **ID** (right-click channel → View channel details → copy ID at the bottom) to avoid rate limits.")
                if st.button("Send to Slack", use_container_width=True, key="slack_send_btn"):
                    try:
                        import re as _re
                        from slack_sdk import WebClient
                        _sc = WebClient(token=_slack_token)
                        _raw = _slack_channel.strip()

                        # If it already looks like a channel ID, use it directly
                        if _re.match(r"^[CGDZ][A-Z0-9]{8,}$", _raw):
                            _channel_id = _raw
                        else:
                            # Resolve channel name → ID via conversations.list
                            _channel_name = _raw.lstrip("#")
                            _channel_id = None
                            _cursor = None
                            while True:
                                _resp = _sc.conversations_list(
                                    limit=200,
                                    cursor=_cursor,
                                    types="public_channel,private_channel",
                                )
                                for _ch in _resp.get("channels", []):
                                    if _ch["name"] == _channel_name:
                                        _channel_id = _ch["id"]
                                        break
                                if _channel_id:
                                    break
                                _cursor = _resp.get("response_metadata", {}).get("next_cursor")
                                if not _cursor:
                                    break
                            if not _channel_id:
                                st.error(
                                    f"Channel '#{_channel_name}' not found. "
                                    "Try pasting the channel ID directly instead."
                                )
                                _channel_id = None

                        if _channel_id:
                            _sc.files_upload_v2(
                                channel=_channel_id,
                                content=st.session_state["cmp_report_docx_bytes"],
                                filename=_fname,
                                title=f"Payroll QA Report — {_cday} — {datetime.now().strftime('%B %d, %Y')}",
                                initial_comment=(
                                    f"Payroll QA report for *{_cday}* — "
                                    f"{datetime.now().strftime('%B %d, %Y')}"
                                ),
                            )
                            st.success(f"Report sent to Slack!")
                    except Exception as _e:
                        st.error(f"Slack send failed: {_e}")


# ══════════════════════════════════════════════════════════════════════════════
# TAB 3 — View Submitted Jobs
# ══════════════════════════════════════════════════════════════════════════════
with tab_jobs:
    st.markdown("All payroll runs submitted by Phase 1.")
    if st.button("Refresh", key="refresh_jobs"):
        st.rerun()

    if not JOBS_FILE.exists():
        st.info("No jobs found yet. Run Phase 1 first.")
    else:
        try:
            jobs = json.loads(JOBS_FILE.read_text(encoding="utf-8"))
        except Exception as e:
            st.error(f"Could not load jobs.json: {e}"); jobs = []

        if not jobs:
            st.info("No jobs found yet.")
        else:
            import pandas as pd
            rows = [{
                "run_id":    j.get("run_id",""),
                "username":  j.get("username",""),
                "period":    f"{j.get('pay_period_start','?')} to {j.get('pay_period_end','?')}",
                "file":      j.get("timesheet_file",""),
                "status":    j.get("status","?"),
                "submitted": j.get("phase1_completed_at",""),
            } for j in reversed(jobs)]
            df = pd.DataFrame(rows)
            def _col(v):
                if v=="COMPLETE": return "background-color:#d4edda;color:#155724"
                if v=="FAILED":   return "background-color:#f8d7da;color:#721c24"
                return "background-color:#fff3cd;color:#856404"
            st.dataframe(df.style.map(_col, subset=["status"]), use_container_width=True, hide_index=True)
            st.caption(f"Total: {len(jobs)} | Waiting: {sum(1 for j in jobs if j.get('status')=='WAITING')} | Complete: {sum(1 for j in jobs if j.get('status')=='COMPLETE')} | Failed: {sum(1 for j in jobs if j.get('status')=='FAILED')}")