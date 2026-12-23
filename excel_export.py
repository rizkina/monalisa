# excel_export.py
# Catatan CS50 AI Policy: Helper export Excel (.xlsx) ringan berbasis openpyxl
# dengan dukungan multi-sheet, freeze header, dan auto-width kolom dibuat bersama AI.

import io
from flask import send_file
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter


def build_xlsx_download(sheets_data, filename):
    """
    sheets_data: list of tuple (sheet_title, headers_list, rows_list)
    Mengembalikan Flask send_file Response berformat .xlsx.
    """
    wb = Workbook()
    # Hapus sheet default kosong setelah kita mengisi sheet pertama
    default_ws = wb.active

    header_font = Font(bold=True, color="FFFFFF", size=10)
    header_fill = PatternFill(start_color="0D6EFD", end_color="0D6EFD", fill_type="solid")
    header_align = Alignment(horizontal="center", vertical="center")

    for idx, (title, headers, rows) in enumerate(sheets_data):
        ws = default_ws if idx == 0 else wb.create_sheet()
        ws.title = title[:31]  # Batas maksimal nama sheet Excel adalah 31 karakter

        ws.append(headers)
        for col_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=1, column=col_idx)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = header_align

        for row in rows:
            ws.append(["" if v is None else v for v in row])

        ws.freeze_panes = "A2"

        # Auto-fit lebar kolom agar teks tidak terpotong ###
        for col_idx in range(1, len(headers) + 1):
            col_letter = get_column_letter(col_idx)
            max_len = len(str(headers[col_idx - 1]))
            for row_idx in range(2, len(rows) + 2):
                val = ws.cell(row=row_idx, column=col_idx).value
                if val is not None:
                    max_len = max(max_len, len(str(val)))
            ws.column_dimensions[col_letter].width = min(max_len + 4, 48)

    bio = io.BytesIO()
    wb.save(bio)
    bio.seek(0)
    return send_file(
        bio,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=filename,
    )