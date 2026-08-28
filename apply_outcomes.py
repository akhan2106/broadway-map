"""
apply_outcomes.py — auto-apply CONFIRMED Council outcomes to the working sheet, catching the changes the
plain dates-update logic structurally misses. A rezoning's approval usually appears only in the page BLURB
("This application was approved by Council on <date>"), not as a labelled Key Date, so classify's key-date
diff never sees it. classify now stamps every scraped app with `page_approval` (the confirmed blurb date)
and `page_referred_back`; this script reads prep_pending.json, matches each to a row in the latest
Broadway_Claude_*.xlsx, and:
  - fills a BLANK Rezoning Approval with the confirmed date, sets Status=Updated + a note;
  - if the sheet already has a DIFFERENT approval date, does NOT overwrite -> flags Needs Review;
  - flags "referred back to staff" as Needs Review with a note.
Only fills blanks / appends notes (never overwrites data). Backs up first. Idempotent (safe to re-run).
After it runs, regenerate + push the map to publish. Run by run_prep.sh as the last step.

  python apply_outcomes.py
"""
import os, glob, json, shutil, datetime
from openpyxl import load_workbook
from openpyxl.styles import PatternFill
import dedupe

HERE = os.path.dirname(os.path.abspath(__file__))
PENDING = os.path.join(HERE, 'prep_pending.json')
UPD = PatternFill('solid', fgColor='E2EFDA')      # green = dates confirmed/updated
REV = PatternFill('solid', fgColor='FFF2CC')      # yellow = needs review (discrepancy / referred back)


def latest_sheet():
    c = [f for f in glob.glob(os.path.join(HERE, 'Broadway_Claude_*.xlsx'))
         if 'BACKUP' not in f and 'BEFORE' not in f]
    return max(c, key=os.path.getmtime) if c else None


def _asdate(v):
    if isinstance(v, datetime.datetime):
        return v.date()
    return v if isinstance(v, datetime.date) else None


def main():
    if not os.path.exists(PENDING):
        print("[apply_outcomes] no prep_pending.json - run classify first"); return
    pend = json.load(open(PENDING, encoding='utf-8'))
    src = latest_sheet()
    if not src:
        print("[apply_outcomes] no Broadway_Claude_*.xlsx"); return
    try:
        wb = load_workbook(src)
    except PermissionError:
        print(f"[apply_outcomes] {os.path.basename(src)} is open in Excel - skipping; re-run when closed.")
        return
    ws = wb.active
    hdr = [c.value for c in ws[1]]; ci = {h: i for i, h in enumerate(hdr)}; ncol = len(hdr)
    appr = ci['Rezoning Approval']; si = ci['Status']; ni = ci['Review_Notes']; ri = ci['Reference']

    by_url = {}; by_addr = {}
    for r in range(2, ws.max_row + 1):
        a = ws.cell(r, ci['Address'] + 1).value
        if not a:
            continue
        by_addr.setdefault(dedupe.norm(a), r)
        ref = ws.cell(r, ri + 1).value
        if ref and isinstance(ref, str):
            by_url[ref.rstrip('/').lower()] = r
    rows_with_ref = set(by_url.values())

    today = datetime.date.today().isoformat()
    applied = flagged = 0

    def add_note(row, text):
        cell = ws.cell(row, ni + 1); cur = cell.value or ''
        cell.value = (cur + '; ' + text) if cur else text

    def fill(row, pf):
        for c in range(1, ncol + 1):
            ws.cell(row, c).fill = pf

    for rec in pend:
        ap = rec.get('page_approval'); rb = rec.get('page_referred_back')
        if not ap and not rb:
            continue
        row = by_url.get((rec.get('url') or '').rstrip('/').lower())
        if not row:
            cand = by_addr.get(dedupe.norm(rec.get('address', '')))
            # address fallback ONLY when that sheet row has NO Reference of its own; otherwise a DIFFERENT
            # application at the same address (e.g. .../willow-st vs .../willow-st-2) would be matched by
            # mistake and its approval wrongly applied. If the row has a Reference and the URL didn't match,
            # they are different apps - skip.
            if cand and cand not in rows_with_ref:
                row = cand
        if not row:
            continue                                   # not in the sheet yet (e.g. an un-extracted new app)
        addr = ws.cell(row, ci['Address'] + 1).value
        cur_note = (ws.cell(row, ni + 1).value or '')
        if ap:
            apd = datetime.date.fromisoformat(ap); have = _asdate(ws.cell(row, appr + 1).value)
            if not have:
                c = ws.cell(row, appr + 1); c.value = apd; c.number_format = 'yyyy-mm-dd'
                ws.cell(row, si + 1).value = 'Updated'
                add_note(row, f"Approved by Council {ap} (auto-confirmed {today}).")
                fill(row, UPD)
                print(f"  APPLIED     row {row}: {addr} -> approval {ap}"); applied += 1
            elif abs((have - apd).days) > 14 and f"page shows approval {ap}" not in cur_note:
                # >14 days apart = a genuine mismatch worth a human look. A few days' gap is just the
                # Council-meeting date (what the sheet records) vs the by-law enactment date in the blurb
                # ("approved on <enactment> following the Council Meeting on <meeting>") - not an error.
                add_note(row, f"City page shows approval {ap} but sheet has {have.isoformat()} - verify.")
                ws.cell(row, si + 1).value = 'Needs Review'; fill(row, REV)
                print(f"  DISCREPANCY row {row}: {addr} (page {ap} vs sheet {have})"); flagged += 1
        if rb and 'referred back' not in cur_note.lower():
            add_note(row, f"Referred back to staff (auto-detected {today}) - approval delayed, verify.")
            ws.cell(row, si + 1).value = 'Needs Review'; fill(row, REV)
            print(f"  REFERRED-BK row {row}: {addr}"); flagged += 1

    if applied or flagged:
        shutil.copy(src, src[:-5] + '_BEFORE_OUTCOMES_AUTO.xlsx')
        wb.save(src)
        print(f"[apply_outcomes] {applied} approval(s) applied, {flagged} flagged; saved "
              f"{os.path.basename(src)} (backup _BEFORE_OUTCOMES_AUTO.xlsx). Regenerate + push the map.")
    else:
        print("[apply_outcomes] no confirmed outcome changes - sheet already current.")


if __name__ == '__main__':
    main()
