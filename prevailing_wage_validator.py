"""
Prevailing wage PDF comparison utilities.

Compares current vs previous week PDFs for each prevailing wage project,
producing a side-by-side diff PDF with highlights:
  Red   = text removed from previous report (File A)
  Green = text added in current report (File B)

Uses the same word-level diff algorithm as compare_pdf_3.py.
"""

from __future__ import annotations

import difflib
import io
import sys

try:
    import fitz  # PyMuPDF
except ImportError:
    sys.exit("Missing dependency. Run:  pip install pymupdf")


# ── Internal helpers ───────────────────────────────────────────────────────────

def _get_words(page: fitz.Page) -> list:
    return [(w[0], w[1], w[2], w[3], w[4]) for w in page.get_text("words")]


def _diff_word_lists(words_a: list, words_b: list) -> tuple[set, set]:
    seq_a = [w[4] for w in words_a]
    seq_b = [w[4] for w in words_b]
    sm = difflib.SequenceMatcher(None, seq_a, seq_b, autojunk=False)
    deleted: set[int]  = set()
    inserted: set[int] = set()
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag in ("delete", "replace"):
            deleted.update(range(i1, i2))
        if tag in ("insert", "replace"):
            inserted.update(range(j1, j2))
    return deleted, inserted


def _build_combined_page(
    out_doc: fitz.Document,
    doc_a: fitz.Document,
    doc_b: fitz.Document,
    page_num: int,
    total_pages: int,
) -> None:
    has_a = page_num < len(doc_a)
    has_b = page_num < len(doc_b)

    ref_page = doc_a[page_num] if has_a else doc_b[page_num]
    pw = ref_page.rect.width
    ph = ref_page.rect.height

    DIVIDER = 2
    LABEL_H = 22
    canvas_w = pw * 2 + DIVIDER
    canvas_h = ph + LABEL_H

    new_page = out_doc.new_page(width=canvas_w, height=canvas_h)
    new_page.draw_rect(
        fitz.Rect(0, 0, canvas_w, canvas_h),
        color=None, fill=(0.96, 0.95, 0.93),
    )

    font_size = 9
    label_y   = LABEL_H - 5
    new_page.insert_text(
        (8, label_y),
        f"PREVIOUS  (page {page_num + 1}/{total_pages})  — removed text highlighted red",
        fontsize=font_size, color=(0.5, 0.1, 0.1),
    )
    new_page.insert_text(
        (pw + DIVIDER + 8, label_y),
        f"CURRENT  (page {page_num + 1}/{total_pages})  — added text highlighted green",
        fontsize=font_size, color=(0.1, 0.4, 0.1),
    )

    new_page.draw_line(
        (pw + DIVIDER / 2, 0),
        (pw + DIVIDER / 2, canvas_h),
        color=(0.7, 0.7, 0.7), width=1,
    )

    left_rect  = fitz.Rect(0,            LABEL_H, pw,       canvas_h)
    right_rect = fitz.Rect(pw + DIVIDER, LABEL_H, canvas_w, canvas_h)

    if has_a:
        new_page.show_pdf_page(left_rect,  doc_a, page_num)
    if has_b:
        new_page.show_pdf_page(right_rect, doc_b, page_num)

    words_a = _get_words(doc_a[page_num]) if has_a else []
    words_b = _get_words(doc_b[page_num]) if has_b else []
    deleted, inserted = _diff_word_lists(words_a, words_b)

    for idx in deleted:
        if idx < len(words_a):
            w = words_a[idx]
            rect = fitz.Rect(w[0], w[1] + LABEL_H, w[2], w[3] + LABEL_H)
            new_page.draw_rect(rect, color=None, fill=(1.0, 0.2, 0.2), fill_opacity=0.3, overlay=True)

    for idx in inserted:
        if idx < len(words_b):
            w = words_b[idx]
            rect = fitz.Rect(
                w[0] + pw + DIVIDER, w[1] + LABEL_H,
                w[2] + pw + DIVIDER, w[3] + LABEL_H,
            )
            new_page.draw_rect(rect, color=None, fill=(0.2, 0.85, 0.2), fill_opacity=0.3, overlay=True)


def _build_summary_page(
    out_doc: fitz.Document,
    doc_a: fitz.Document,
    doc_b: fitz.Document,
    previous_label: str,
    current_label: str,
    project_name: str,
    report_type: str,
) -> None:
    total_del = total_ins = total_eq = 0
    max_pages = max(len(doc_a), len(doc_b))

    for i in range(max_pages):
        wa = _get_words(doc_a[i]) if i < len(doc_a) else []
        wb = _get_words(doc_b[i]) if i < len(doc_b) else []
        deleted, inserted = _diff_word_lists(wa, wb)
        sm = difflib.SequenceMatcher(
            None, [w[4] for w in wa], [w[4] for w in wb], autojunk=False,
        )
        eq = sum(i2 - i1 for tag, i1, i2, _, _ in sm.get_opcodes() if tag == "equal")
        total_del += len(deleted)
        total_ins += len(inserted)
        total_eq  += eq

    total_words = total_del + total_eq
    pct = round((total_del + total_ins) / max(total_words + total_ins, 1) * 100, 1)

    pg = out_doc.new_page(width=595, height=842)
    pg.draw_rect(fitz.Rect(0, 0, 595, 60), color=None, fill=(0.1, 0.1, 0.1))
    pg.insert_text(
        (24, 38), "PREVAILING WAGE REPORT — PDF COMPARISON",
        fontsize=16, color=(1, 1, 1), fontname="helv",
    )

    y = [90]

    def line(text, x=24, size=11, color=(0.15, 0.15, 0.15)):
        pg.insert_text((x, y[0]), text, fontsize=size, color=color, fontname="helv")
        y[0] += size + 8

    line(f"Project: {project_name}  |  Report type: {report_type}", size=10, color=(0.2, 0.2, 0.6))
    y[0] += 6

    line("Files compared", size=9, color=(0.5, 0.5, 0.5))
    line(f"  Previous (A) :  {previous_label}", size=10)
    line(f"  Current  (B) :  {current_label}",  size=10)
    y[0] += 10

    line("Summary", size=9, color=(0.5, 0.5, 0.5))
    line(f"  Pages compared   :  {max_pages}",    size=10)
    line(f"  Words added      :  +{total_ins}",   size=10, color=(0.1, 0.45, 0.1))
    line(f"  Words removed    :  -{total_del}",   size=10, color=(0.6, 0.1, 0.1))
    line(f"  Words unchanged  :  {total_eq}",     size=10)
    line(f"  % changed        :  {pct}%",         size=10)
    y[0] += 14

    line("Highlight legend", size=9, color=(0.5, 0.5, 0.5))
    pg.draw_rect(fitz.Rect(24, y[0] - 10, 44, y[0] + 2), color=None, fill=(1.0, 0.2, 0.2), fill_opacity=0.5)
    pg.insert_text((50, y[0]), "Red   = text removed from Previous report",
                   fontsize=10, color=(0.15, 0.15, 0.15), fontname="helv")
    y[0] += 18

    pg.draw_rect(fitz.Rect(24, y[0] - 10, 44, y[0] + 2), color=None, fill=(0.2, 0.85, 0.2), fill_opacity=0.5)
    pg.insert_text((50, y[0]), "Green = text added in Current report",
                   fontsize=10, color=(0.15, 0.15, 0.15), fontname="helv")
    y[0] += 30

    line("Side-by-side comparison follows on the next pages.", size=9, color=(0.5, 0.5, 0.5))


# ── Public API ─────────────────────────────────────────────────────────────────

def compare_prevailing_wage_pdfs(
    previous_pdf_bytes: bytes,
    current_pdf_bytes: bytes,
    project_name: str,
    report_type: str,
    previous_label: str = "Previous",
    current_label: str = "Current",
) -> bytes:
    """
    Compare two prevailing wage PDFs and return a highlighted diff PDF as bytes.

    Args:
        previous_pdf_bytes: PDF bytes from the previous pay period (File A — left column).
        current_pdf_bytes:  PDF bytes from the current pay period  (File B — right column).
        project_name:       Human-readable project name shown on the summary page.
        report_type:        "federal" or "CPR" — shown on the summary page.
        previous_label:     Column A label (e.g. a period date string).
        current_label:      Column B label (e.g. a period date string).

    Returns:
        Bytes of the generated diff PDF (summary page + side-by-side pages).
    """
    doc_a = fitz.open(stream=previous_pdf_bytes, filetype="pdf")
    doc_b = fitz.open(stream=current_pdf_bytes,  filetype="pdf")
    out_doc = fitz.open()

    try:
        _build_summary_page(
            out_doc, doc_a, doc_b,
            previous_label, current_label,
            project_name, report_type,
        )
        max_pages = max(len(doc_a), len(doc_b))
        for i in range(max_pages):
            _build_combined_page(out_doc, doc_a, doc_b, i, max_pages)

        buf = io.BytesIO()
        out_doc.save(buf)
        return buf.getvalue()
    finally:
        out_doc.close()
        doc_a.close()
        doc_b.close()


def compare_lcp_tracker_csvs(
    previous_csv_bytes: bytes,
    current_csv_bytes: bytes,
    previous_label: str = "Previous",
    current_label: str = "Current",
) -> bytes:
    """
    Compare two LCP Tracker CSV files and return a highlighted Excel workbook as bytes.

    Rows are matched by employee key (first_name|last_name).
    Colour coding:
      Red    = employee present in previous but removed in current
      Green  = employee added in current but absent from previous
      Yellow = employee present in both but with changed cell values

    Args:
        previous_csv_bytes: Raw bytes of the previous period LCP Tracker CSV.
        current_csv_bytes:  Raw bytes of the current period LCP Tracker CSV.
        previous_label:     Label used in header for the A (previous) columns.
        current_label:      Label used in header for the B (current) columns.

    Returns:
        Bytes of an .xlsx workbook with highlighted differences.
    """
    try:
        import pandas as pd
        from openpyxl import Workbook
        from openpyxl.styles import PatternFill, Font, Alignment
    except ImportError as exc:
        raise ImportError(
            f"Missing dependency for CSV comparison: {exc}. "
            "Run:  pip install pandas openpyxl"
        ) from exc

    RED_FILL    = PatternFill(start_color="FFC7CE", end_color="FFC7CE", fill_type="solid")
    GREEN_FILL  = PatternFill(start_color="C6EFCE", end_color="C6EFCE", fill_type="solid")
    YELLOW_FILL = PatternFill(start_color="FFEB9C", end_color="FFEB9C", fill_type="solid")

    df_a = pd.read_csv(io.BytesIO(previous_csv_bytes), dtype=str).fillna("")
    df_b = pd.read_csv(io.BytesIO(current_csv_bytes),  dtype=str).fillna("")

    df_a["_emp_key"] = df_a["first_name"].str.strip() + "|" + df_a["last_name"].str.strip()
    df_b["_emp_key"] = df_b["first_name"].str.strip() + "|" + df_b["last_name"].str.strip()

    a_map = df_a.set_index("_emp_key").to_dict(orient="index")
    b_map = df_b.set_index("_emp_key").to_dict(orient="index")

    columns = [c for c in df_a.columns if c != "_emp_key"]

    wb = Workbook()
    ws = wb.active
    ws.title = "LCP Tracker Comparison"

    # Header row
    headers = ["Employee", "Status"]
    for col in columns:
        headers.append(f"{previous_label}  {col}")
        headers.append(f"{current_label}  {col}")
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.alignment = Alignment(wrap_text=True)

    all_keys = sorted(set(a_map) | set(b_map))

    for key in all_keys:
        row_a = a_map.get(key, {})
        row_b = b_map.get(key, {})
        base_row = [key]

        if row_a and not row_b:
            base_row.append("REMOVED")
            for col in columns:
                base_row.extend([row_a.get(col, ""), ""])
            ws.append(base_row)
            for col_idx in range(3, len(headers) + 1):
                ws.cell(ws.max_row, col_idx).fill = RED_FILL
            continue

        if row_b and not row_a:
            base_row.append("ADDED")
            for col in columns:
                base_row.extend(["", row_b.get(col, "")])
            ws.append(base_row)
            for col_idx in range(3, len(headers) + 1):
                ws.cell(ws.max_row, col_idx).fill = GREEN_FILL
            continue

        # Present in both — compare cell by cell
        base_row.append("")
        data_cells: list[str] = []
        changed_flags: list[bool] = []
        for col in columns:
            val_a = row_a.get(col, "")
            val_b = row_b.get(col, "")
            data_cells.extend([val_a, val_b])
            changed_flags.append(val_a != val_b)

        ws.append(base_row + data_cells)
        excel_row = ws.max_row
        col_pointer = 3
        for changed in changed_flags:
            if changed:
                ws.cell(excel_row, col_pointer).fill     = YELLOW_FILL
                ws.cell(excel_row, col_pointer + 1).fill = YELLOW_FILL
            col_pointer += 2

    # Basic column width
    for col in ws.columns:
        max_len = max((len(str(cell.value)) for cell in col if cell.value), default=0)
        ws.column_dimensions[col[0].column_letter].width = min(max_len + 2, 40)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
