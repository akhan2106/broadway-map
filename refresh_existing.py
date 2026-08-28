"""
Deterministic refresh of the EXISTING tracker rows into a new review sheet. For each existing row, re-scrape
its shapeyourcity page and refresh the key-date columns (e.g. fill Rezoning Approval once a project is
approved). Writes Broadway_Claude_<date>.xlsx with all existing rows (Status=Existing/Updated). A Claude
Code session then APPENDS the new/revised apps from the work order to this same sheet.

  python refresh_existing.py
"""
import os, re, sys, datetime
from urllib.error import HTTPError
import prep, select_and_scrape as sc
from openpyxl import Workbook
from openpyxl.styles import PatternFill, Font
from write_tracker import COLUMNS, stall_formula

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_COLUMNS = COLUMNS + ['Status', 'Review_Notes']
DATE_COLS = ['Rezoning Application', 'UDP', 'Referral to Public Hearing', 'Public Hearing', 'Rezoning Approval',
             'DP Application', 'Prior-to Letter', 'DP Issued', 'Demo Permit Application', 'Demo Permit Issued']
EXIST_FILL = PatternFill('solid', fgColor='F2F2F2')   # grey  = unchanged existing
UPDATED_FILL = PatternFill('solid', fgColor='E2EFDA')  # green = dates refreshed
REVIEW_FILL = PatternFill('solid', fgColor='FFF2CC')   # yellow = needs review

def serial_to_date(v):
    if isinstance(v, (int, float)) and v > 40000:
        return (datetime.date(1899, 12, 30) + datetime.timedelta(days=int(v)))
    return v

def refresh_dates(pairs, page_text, row):
    changed = []
    for label, val in pairs:
        d = prep.parse_date(val)
        if not d:
            continue
        col = prep.map_date_label(label)
        if col and not row.get(col):    # only FILL a missing milestone (never overwrite)
            row[col] = d; changed.append(col)
    m = re.search(r'approved by Council on ([A-Z][a-z]+ \d{1,2},? \d{4})', page_text)
    if m and not row.get('Rezoning Approval'):
        d = prep.parse_date(m.group(1))
        if d: row['Rezoning Approval'] = d; changed.append('Rezoning Approval')
    return changed

def main():
    cols, tracker = prep.load_full_tracker()
    wb = Workbook(); ws = wb.active; ws.title = 'Broadway'
    ws.append(OUT_COLUMNS)
    for c in range(1, len(OUT_COLUMNS) + 1):
        ws.cell(1, c).font = Font(bold=True)
    n_updated = 0
    for i, row in enumerate(tracker, start=2):
        status = 'Existing'; notes = []
        url = row.get('Reference')
        if url:
            try:
                page = sc.get(url)
                txt = re.sub(r'<[^>]+>', ' ', page)
                _, pairs = sc.extract_key_dates(page)
                changed = refresh_dates(pairs, txt, row)
                st = sc.page_status(page)
                if changed:
                    status = 'Updated'; n_updated += 1; notes.append('dates refreshed: ' + ', '.join(changed))
                if st in ('cancelled', 'withdrawn'):
                    notes.append(f'page now shows {st}'); status = 'Needs Review'
            except HTTPError as e:
                if e.code == 404:
                    notes.append('app no longer on site (404)'); status = 'Needs Review'
            except Exception as e:
                notes.append('scrape error: ' + type(e).__name__)
        out = []
        for c in COLUMNS:
            if c == 'Stall':
                out.append(stall_formula(i))
            elif c in DATE_COLS:
                out.append(serial_to_date(row.get(c)))
            else:
                out.append(row.get(c))
        out.append(status); out.append('; '.join(notes))
        ws.append(out)
        fill = REVIEW_FILL if status == 'Needs Review' else (UPDATED_FILL if status == 'Updated' else EXIST_FILL)
        for c in range(1, len(OUT_COLUMNS) + 1):
            ws.cell(i, c).fill = fill
        if i % 15 == 0:
            print(f"  ...{i-1} rows", flush=True)
    # formatting: column widths (so dates don't show as ####) + Stall as a plain number
    from openpyxl.utils import get_column_letter
    widths = {'Plan': 14, 'Area': 34, 'Address': 32, 'Current Zoning': 26, 'Proposed Zoning': 32,
              'Asset Class': 12, 'Developer': 26, 'Architect': 24, 'Reference': 46, 'Review_Notes': 42}
    for d in DATE_COLS: widths[d] = 13
    for ci, name in enumerate(OUT_COLUMNS, start=1):
        if name in widths:
            ws.column_dimensions[get_column_letter(ci)].width = widths[name]
        if name == 'Stall':
            for r in range(2, len(tracker) + 2):
                ws.cell(r, ci).number_format = '0'
    # make the Reference column clickable hyperlinks (blue/underlined)
    link_font = Font(color='0563C1', underline='single')
    ref_ci = OUT_COLUMNS.index('Reference') + 1
    for r in range(2, len(tracker) + 2):
        cell = ws.cell(r, ref_ci)
        if isinstance(cell.value, str) and cell.value.startswith('http'):
            cell.hyperlink = cell.value
            cell.font = link_font
    ws.freeze_panes = 'A2'
    out_path = os.path.join(HERE, f"Broadway_Claude_{datetime.date.today().isoformat()}.xlsx")
    wb.save(out_path)
    print(f"WROTE {out_path}: {len(tracker)} existing rows ({n_updated} updated). "
          f"A Claude Code session now APPENDS the new/revised apps from workorder.json to this sheet.")

if __name__ == '__main__':
    main()
