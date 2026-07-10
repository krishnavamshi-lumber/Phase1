"""
Comparison utilities for PDFs and CSVs.
"""

from __future__ import annotations

import difflib
import io
import os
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
        f"TRUTH  (page {page_num + 1}/{total_pages})  — removed text highlighted red",
        fontsize=font_size, color=(0.5, 0.1, 0.1),
    )
    new_page.insert_text(
        (pw + DIVIDER + 8, label_y),
        f"COMPARE  (page {page_num + 1}/{total_pages})  — added text highlighted green",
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
        (24, 38), "PDF COMPARISON",
        fontsize=16, color=(1, 1, 1), fontname="helv",
    )

    y = [90]

    def line(text, x=24, size=11, color=(0.15, 0.15, 0.15)):
        pg.insert_text((x, y[0]), text, fontsize=size, color=color, fontname="helv")
        y[0] += size + 8

    line(f"Project: {project_name}  |  Report type: {report_type}", size=10, color=(0.2, 0.2, 0.6))
    y[0] += 6

    line("Files compared", size=9, color=(0.5, 0.5, 0.5))
    line(f"  Truth (A) :  {previous_label}", size=10)
    line(f"  Compare  (B) :  {current_label}",  size=10)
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
    pg.insert_text((50, y[0]), "Red   = text removed from Truth report",
                   fontsize=10, color=(0.15, 0.15, 0.15), fontname="helv")
    y[0] += 18

    pg.draw_rect(fitz.Rect(24, y[0] - 10, 44, y[0] + 2), color=None, fill=(0.2, 0.85, 0.2), fill_opacity=0.5)
    pg.insert_text((50, y[0]), "Green = text added in Compare report",
                   fontsize=10, color=(0.15, 0.15, 0.15), fontname="helv")
    y[0] += 30

    line("Side-by-side comparison follows on the next pages.", size=9, color=(0.5, 0.5, 0.5))


# ── Public API ─────────────────────────────────────────────────────────────────

def _get_file_extension(filename: str) -> str:
    return os.path.splitext(filename or "")[1].strip().lower()


def compare_pdfs(
    truth_pdf_bytes: bytes,
    compare_pdf_bytes: bytes,
    project_name: str = "Project",
    report_type: str = "Report",
    truth_label: str = "Truth",
    compare_label: str = "Compare",
) -> bytes:
    doc_a = fitz.open(stream=truth_pdf_bytes, filetype="pdf")
    doc_b = fitz.open(stream=compare_pdf_bytes,  filetype="pdf")
    out_doc = fitz.open()

    try:
        _build_summary_page(
            out_doc, doc_a, doc_b,
            truth_label, compare_label,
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


_WORKER_COMP_KEY_COLUMNS = [
    "SSN",
    "Date Worked",
    "Project Code",
    "Cost Code",
    "Task Code",
    "Regular Hours",
    "Overtime Hours",
    "Double Overtime Hours",
]


def compare_worker_comp_csvs(
    truth_csv_bytes: bytes,
    compare_csv_bytes: bytes,
    truth_label: str = "Truth",
    compare_label: str = "Compare",
) -> bytes:
    try:
        import pandas as pd
        from collections import defaultdict
        from openpyxl import Workbook
        from openpyxl.styles import PatternFill, Font, Alignment
    except ImportError as exc:
        raise ImportError(
            f"Missing dependency for tabular comparison: {exc}. "
            "Run:  pip install pandas openpyxl"
        ) from exc

    RED_FILL    = PatternFill(start_color="FFC7CE", end_color="FFC7CE", fill_type="solid")
    GREEN_FILL  = PatternFill(start_color="C6EFCE", end_color="C6EFCE", fill_type="solid")
    YELLOW_FILL = PatternFill(start_color="FFEB9C", end_color="FFEB9C", fill_type="solid")

    def _read_csv(file_bytes: bytes):
        return pd.read_csv(io.BytesIO(file_bytes), dtype=str, keep_default_na=False).fillna("")

    df_a = _read_csv(truth_csv_bytes)
    df_b = _read_csv(compare_csv_bytes)

    columns = list(dict.fromkeys(list(df_a.columns) + list(df_b.columns)))
    df_a = df_a.reindex(columns=columns, fill_value="")
    df_b = df_b.reindex(columns=columns, fill_value="")

    active_key_cols = [c for c in _WORKER_COMP_KEY_COLUMNS if c in columns]

    def _row_key(row: dict) -> str:
        return "|".join(str(row.get(col, "")).strip() for col in active_key_cols)

    def _group_by_key(df):
        groups: dict[str, list[dict]] = defaultdict(list)
        key_order: list[str] = []
        for _, row in df.iterrows():
            k = _row_key(row.to_dict())
            if k not in groups:
                key_order.append(k)
            groups[k].append(row.to_dict())
        return groups, key_order

    groups_a, order_a = _group_by_key(df_a)
    groups_b, order_b = _group_by_key(df_b)

    seen: set[str] = set(order_a)
    all_keys = list(order_a)
    for k in order_b:
        if k not in seen:
            all_keys.append(k)
            seen.add(k)

    wb = Workbook()
    ws = wb.active
    ws.title = "Worker Comp Comparison"

    headers = ["Row", "Status"]
    for col in columns:
        headers.append(f"{truth_label}  {col}")
        headers.append(f"{compare_label}  {col}")
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.alignment = Alignment(wrap_text=True)

    output_row_num = 0
    empty_row = {col: "" for col in columns}

    for key in all_keys:
        rows_a = groups_a.get(key, [])
        rows_b = groups_b.get(key, [])
        max_count = max(len(rows_a), len(rows_b))

        for i in range(max_count):
            row_a = rows_a[i] if i < len(rows_a) else empty_row
            row_b = rows_b[i] if i < len(rows_b) else empty_row

            output_row_num += 1

            if i >= len(rows_a):
                status = "ADDED"
            elif i >= len(rows_b):
                status = "REMOVED"
            elif any(row_a.get(col, "") != row_b.get(col, "") for col in columns):
                status = "CHANGED"
            else:
                status = "UNCHANGED"

            row_data = [output_row_num, status]
            changed_flags = []
            for col in columns:
                row_data.append(row_a.get(col, ""))
                row_data.append(row_b.get(col, ""))
                changed_flags.append(row_a.get(col, "") != row_b.get(col, ""))

            ws.append(row_data)
            excel_row = ws.max_row

            if status == "ADDED":
                for col_idx in range(3, len(headers) + 1):
                    ws.cell(excel_row, col_idx).fill = GREEN_FILL
            elif status == "REMOVED":
                for col_idx in range(3, len(headers) + 1):
                    ws.cell(excel_row, col_idx).fill = RED_FILL
            elif status == "CHANGED":
                col_pointer = 3
                for changed in changed_flags:
                    if changed:
                        ws.cell(excel_row, col_pointer).fill = YELLOW_FILL
                        ws.cell(excel_row, col_pointer + 1).fill = YELLOW_FILL
                    col_pointer += 2

    for col in ws.columns:
        max_len = max((len(str(cell.value)) for cell in col if cell.value), default=0)
        ws.column_dimensions[col[0].column_letter].width = min(max_len + 2, 40)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def compare_any_files(
    truth_bytes: bytes,
    compare_bytes: bytes,
    truth_filename: str,
    compare_filename: str,
    project_name: str = "Project",
    report_type: str = "Report",
    truth_label: str = "Truth",
    compare_label: str = "Compare",
) -> tuple[bytes, str, str]:
    truth_ext = _get_file_extension(truth_filename)
    compare_ext = _get_file_extension(compare_filename)

    if truth_ext != compare_ext:
        raise ValueError(
            f"Truth and compare files must have the same extension: "
            f"{truth_ext} != {compare_ext}"
        )

    if truth_ext == ".pdf":
        return (
            compare_pdfs(
                truth_bytes,
                compare_bytes,
                project_name=project_name,
                report_type=report_type,
                truth_label=truth_label,
                compare_label=compare_label,
            ),
            "pdf",
            "application/pdf",
        )

    if truth_ext in (".csv", ".xlsx", ".xls"):
        _fname_lower = (truth_filename or "").lower()
        is_worker_comp = (
            report_type == "Worker Compensation"
            or "worker_compensation" in _fname_lower
            or "worker_comp" in _fname_lower
        )
        compare_fn = compare_worker_comp_csvs if is_worker_comp else compare_csvs
        return (
            compare_fn(
                truth_bytes,
                compare_bytes,
                truth_label=truth_label,
                compare_label=compare_label,
            ),
            "xlsx",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    raise ValueError(f"Unsupported file type for comparison: {truth_ext}")


def _read_tabular_file(file_bytes: bytes) -> dict[str, object]:
    import pandas as pd

    if file_bytes.startswith(b'PK\x03\x04'):
        sheets = pd.read_excel(io.BytesIO(file_bytes), sheet_name=None, dtype=str)
        return {name: df.fillna("") for name, df in sheets.items()}

    df = pd.read_csv(io.BytesIO(file_bytes), dtype=str, keep_default_na=False).fillna("")
    return {"Sheet1": df}


def _normalize_sheet_title(name: str, existing: set[str]) -> str:
    safe = name[:31].replace('/', '_').replace('\\', '_').replace('*', '_').replace('?', '_')
    candidate = safe or 'Sheet'
    suffix = 1
    while candidate in existing:
        candidate = f"{safe[:28]}_{suffix}" if len(safe) > 28 else f"{safe}_{suffix}"
        suffix += 1
    existing.add(candidate)
    return candidate


def compare_csvs(
    truth_csv_bytes: bytes,
    compare_csv_bytes: bytes,
    truth_label: str = "Truth",
    compare_label: str = "Compare",
    primary_key_cols: list | None = None,
) -> bytes:
    try:
        import pandas as pd
        from openpyxl import Workbook
        from openpyxl.styles import PatternFill, Font, Alignment
    except ImportError as exc:
        raise ImportError(
            f"Missing dependency for tabular comparison: {exc}. "
            "Run:  pip install pandas openpyxl"
        ) from exc

    RED_FILL = PatternFill(start_color="FFC7CE", end_color="FFC7CE", fill_type="solid")
    GREEN_FILL = PatternFill(start_color="C6EFCE", end_color="C6EFCE", fill_type="solid")
    YELLOW_FILL = PatternFill(start_color="FFEB9C", end_color="FFEB9C", fill_type="solid")

    tabs_a = _read_tabular_file(truth_csv_bytes)
    tabs_b = _read_tabular_file(compare_csv_bytes)
    sheet_names = list(dict.fromkeys(list(tabs_a) + list(tabs_b)))

    wb = Workbook()
    existing_titles: set[str] = set()
    first_sheet = True

    for sheet_name in sheet_names:
        df_a = tabs_a.get(sheet_name, pd.DataFrame())
        df_b = tabs_b.get(sheet_name, pd.DataFrame())

        columns = sorted(set(df_a.columns) | set(df_b.columns))
        df_a = df_a.reindex(columns=columns, fill_value="")
        df_b = df_b.reindex(columns=columns, fill_value="")

        if first_sheet:
            ws = wb.active
            first_sheet = False
        else:
            ws = wb.create_sheet()

        ws.title = _normalize_sheet_title(sheet_name, existing_titles)

        headers = ["Row", "Status"]
        for col in columns:
            headers.append(f"{truth_label}  {col}")
            headers.append(f"{compare_label}  {col}")
        ws.append(headers)
        for cell in ws[1]:
            cell.font = Font(bold=True)
            cell.alignment = Alignment(wrap_text=True)

        # Build list of (row_a, row_b) pairs — either by primary key or by position
        if primary_key_cols and all(k in columns for k in primary_key_cols):
            def _make_key(row_dict):
                return tuple(str(row_dict.get(k, "")).strip() for k in primary_key_cols)

            map_a = {_make_key(r): r for r in df_a.to_dict(orient="records")}
            map_b = {_make_key(r): r for r in df_b.to_dict(orient="records")}
            all_keys = list(map_a.keys()) + [k for k in map_b if k not in map_a]

            pairs = []
            for key in all_keys:
                if key in map_a and key in map_b:
                    pairs.append((map_a[key], map_b[key]))
                elif key in map_a:
                    pairs.append((map_a[key], {col: "" for col in columns}))
                else:
                    pairs.append(({col: "" for col in columns}, map_b[key]))
        else:
            max_rows = max(len(df_a), len(df_b))
            pairs = []
            for i in range(max_rows):
                row_a = df_a.iloc[i].to_dict() if i < len(df_a) else {col: "" for col in columns}
                row_b = df_b.iloc[i].to_dict() if i < len(df_b) else {col: "" for col in columns}
                pairs.append((row_a, row_b))

        for row_index, (row_a, row_b) in enumerate(pairs):
            a_empty = all(row_a.get(col, "") == "" for col in columns)
            b_empty = all(row_b.get(col, "") == "" for col in columns)

            if a_empty:
                status = "ADDED"
            elif b_empty:
                status = "REMOVED"
            else:
                status = "CHANGED" if any(row_a.get(col, "") != row_b.get(col, "") for col in columns) else "UNCHANGED"

            row = [row_index + 1, status]
            changed_flags = []
            for col in columns:
                row.append(row_a.get(col, ""))
                row.append(row_b.get(col, ""))
                changed_flags.append(row_a.get(col, "") != row_b.get(col, ""))

            ws.append(row)
            excel_row = ws.max_row

            if status == "ADDED":
                for col_idx in range(3, len(headers) + 1):
                    ws.cell(excel_row, col_idx).fill = GREEN_FILL
            elif status == "REMOVED":
                for col_idx in range(3, len(headers) + 1):
                    ws.cell(excel_row, col_idx).fill = RED_FILL
            else:
                col_pointer = 3
                for changed in changed_flags:
                    if changed:
                        ws.cell(excel_row, col_pointer).fill = YELLOW_FILL
                        ws.cell(excel_row, col_pointer + 1).fill = YELLOW_FILL
                    col_pointer += 2

        for col in ws.columns:
            max_len = max((len(str(cell.value)) for cell in col if cell.value), default=0)
            ws.column_dimensions[col[0].column_letter].width = min(max_len + 2, 40)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
