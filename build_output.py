"""
Phase (b) output: write a review XLSX mirroring the tracker's 68 columns + Needs_Review / Review_Notes.
New rows get a light fill; rows needing manual review get a stronger (yellow) highlight.
`Stall` is written as a live Excel formula. Never touches the original .xlsb.
"""
import os, datetime
from openpyxl import Workbook
from openpyxl.styles import PatternFill, Font
from openpyxl.utils import get_column_letter
from write_tracker import COLUMNS, stall_formula   # reuse the 68-col layout + formula

OUT_COLUMNS = COLUMNS + ['Needs_Review', 'Review_Notes']
NEW_FILL = PatternFill('solid', fgColor='E8F0FE')      # light blue = newly added
REVIEW_FILL = PatternFill('solid', fgColor='FFF2CC')   # yellow = needs manual review
HEADER_FONT = Font(bold=True)

def write_xlsx(rows, path):
    wb = Workbook(); ws = wb.active; ws.title = 'New_Apps'
    ws.append(OUT_COLUMNS)
    for c in range(1, len(OUT_COLUMNS) + 1):
        ws.cell(1, c).font = HEADER_FONT
    for i, row in enumerate(rows, start=2):
        review = bool(row.get('Needs_Review'))
        out = []
        for c in COLUMNS:
            out.append(stall_formula(i) if c == 'Stall' else row.get(c))
        out.append('TRUE' if review else 'FALSE')
        out.append(row.get('Review_Notes', '') or '')
        ws.append(out)
        fill = REVIEW_FILL if review else NEW_FILL
        for c in range(1, len(OUT_COLUMNS) + 1):
            ws.cell(i, c).fill = fill
    ws.freeze_panes = 'A2'
    # if the target is open in Excel (locked), fall back to a timestamped name instead of crashing
    try:
        wb.save(path)
        return path
    except PermissionError:
        base, ext = os.path.splitext(path)
        for n in range(2, 50):
            alt = f"{base}_v{n}{ext}"
            try:
                wb.save(alt)
                print(f"NOTE: {os.path.basename(path)} was open/locked - wrote {os.path.basename(alt)} instead")
                return alt
            except PermissionError:
                continue
        raise

if __name__ == '__main__':
    demo = [{'Address': '1 Clean St', 'Needs_Review': False},
            {'Address': '2 Flag St', 'Needs_Review': True, 'Review_Notes': 'auto-extract failed'}]
    p = write_xlsx(demo, os.path.join(os.path.dirname(__file__), '_demo_output.xlsx'))
    print('wrote', p)
