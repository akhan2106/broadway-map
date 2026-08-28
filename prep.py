"""
PREP (Broadway Plan, deterministic): discover Broadway apps, classify vs the tracker, download + slice the
booklets that need extraction, and emit a work order. AFTER prep, a Claude Code session (this one or a fresh
one) goes through the sliced PDFs in slices/ ONE AT A TIME and populates a review xlsx — no headless claude -p.

  python prep.py classify [--new-only]   -> classify; write prep_manifest.json (apps needing a booklet),
                                            prep_pending.json (all), prep_slugs.txt
  python prep.py finalize                -> write workorder.json, tracker_reference.csv, CLAUDE_CODE_INSTRUCTIONS.md
(run_prep.sh chains: classify -> download_and_slice.py -> download_referrals.py -> finalize)
"""
import os, re, sys, json, csv, tempfile, datetime
from urllib.error import HTTPError
import discover, dedupe
import select_and_scrape as sc
from shapely.geometry import shape, Point
from pyxlsb import open_workbook

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, 'prep_state.json')
BOUNDARY = os.path.join(HERE, 'broadway_boundary.geojson')
MANIFEST = os.path.join(HERE, 'prep_manifest.json')        # apps needing a booklet (new + revised-stats)
PENDING = os.path.join(HERE, 'prep_pending.json')          # ALL classified apps
WORKORDER = os.path.join(HERE, 'workorder.json')
REFCSV = os.path.join(HERE, 'tracker_reference.csv')
INSTRUCTIONS = os.path.join(HERE, 'CLAUDE_CODE_INSTRUCTIONS.md')
SLUGS = os.path.join(HERE, 'prep_slugs.txt')

def map_date_label(label):
    """Map a scraped Key-Date label to a tracker date column (or None to ignore). ORDER MATTERS:
    - a 'referral'/'referred' label is the REFERRAL milestone, NEVER the approval — even 'Referred to
      Council meeting', which also contains 'council' (this was the old bug: it counted as an approval).
    - 'Revised application' is a resubmission, NOT the original rezoning-application date, so it is IGNORED
      (we track the original 'Application received' date)."""
    l = label.lower()
    if 'referr' in l:                                  # Referral / Referred to (Public Hearing / Council)
        return 'Referral to Public Hearing'
    if 'public hearing' in l:
        return 'Public Hearing'
    if 'council' in l or 'approved' in l:              # 'Council meeting' = the approval (referrals handled above)
        return 'Rezoning Approval'
    if 'revised' in l:                                 # 'Revised application' resubmission -> ignore
        return None
    if 'rezoning application' in l or 'application received' in l or 'intake' in l:
        return 'Rezoning Application'                   # 'Application Intake' = application received
    return None

def load_state(): return json.load(open(STATE)) if os.path.exists(STATE) else {}
def save_state(s): json.dump(s, open(STATE, 'w'), indent=2, default=str)

def parse_date(s):
    for f in ('%B %d, %Y', '%b %d, %Y', '%B %d %Y', '%b %d %Y'):
        try: return datetime.datetime.strptime(s.strip(), f).date()
        except ValueError: pass
    return None

def latest_revision(pairs):
    revs = [parse_date(v) for l, v in pairs if 'revis' in l.lower()]
    revs = [d for d in revs if d]
    return max(revs).isoformat() if revs else None

def council_approval(text):
    """CONFIRMED Council approval date from the page blurb 'This application was approved by Council on
    <date>' (text = tag-stripped, whitespace-collapsed page). Returns a date or None. This is the key signal
    the plain key-dates logic misses: an approval usually lives in this past-tense blurb, NOT as a labelled
    Key Date. Requiring 'was approved' avoids matching a scheduled 'Council meeting <future date>' or a
    'will be considered' line, so a hit is always a real, past approval. Handles: '... on July 21, 2026',
    '... at the Council meeting on July 14, 2026', 'approved with one amendment by Council on July 29, 2026',
    'approved by Council following the Public Hearings on July 23 and July 27, 2026' (-> July 27)."""
    m = re.search(r'\bwas approved\b[^.]{0,60}?\bby Council\b([^.]{0,150})', text, re.I)
    if not m:
        return None
    dm = re.search(r'([A-Z][a-z]+\.?\s+\d{1,2},?\s+\d{4})', m.group(1))
    return parse_date(dm.group(1)) if dm else None

def load_full_tracker():
    tmp = os.path.join(tempfile.gettempdir(), 'prep_tracker.xlsb')
    dedupe._robust_copy(dedupe.TRACKER, tmp)
    with open_workbook(tmp) as wb:
        with wb.get_sheet('Data') as ws:
            rows = [[c.v for c in r] for r in ws.rows()]
    hdr = rows[0]; cols = [h for h in hdr if h]
    data = [dict((h, r[i]) for i, h in enumerate(hdr) if h) for r in rows[1:] if r[3]]
    return cols, data

def load_processed():
    """Normalized addresses + Reference URLs already in the latest Broadway_Claude_<date>.xlsx working sheet.
    Used so an INCREMENTAL re-run does not re-surface apps already extracted there (the .xlsb tracker may not
    have been updated yet). Returns (addr_set, url_set, filename) or (set(), set(), None) if no sheet."""
    import glob
    from openpyxl import load_workbook
    cands = [f for f in glob.glob(os.path.join(HERE, 'Broadway_Claude_*.xlsx'))
             if 'BACKUP' not in f and 'BEFORE' not in f]
    if not cands:
        return set(), set(), None
    latest = max(cands, key=os.path.getmtime)
    tmp = os.path.join(tempfile.gettempdir(), 'bpt_processed.xlsx')
    dedupe._robust_copy(latest, tmp)
    ws = load_workbook(tmp, read_only=True).active
    rows = ws.iter_rows(values_only=True)
    hdr = list(next(rows))
    ai = hdr.index('Address') if 'Address' in hdr else None
    ri = hdr.index('Reference') if 'Reference' in hdr else None
    addrs, urls = set(), set()
    for r in rows:
        if ai is not None and r[ai]:
            addrs.add(dedupe.norm(r[ai]))
        if ri is not None and r[ri] and isinstance(r[ri], str):
            urls.add(r[ri].rstrip('/').lower())
    return addrs, urls, os.path.basename(latest)

def load_sheet_dates():
    """From the latest Broadway_Claude_<date>.xlsx working sheet, map each app (by Reference URL AND by
    normalized address) to its CURRENT milestone dates — so `dates-update` is judged against the working
    sheet (the user's source of truth), not the stale .xlsb. Returns (by_url, by_addr) dicts of {col: date}."""
    import glob
    from openpyxl import load_workbook
    cands = [f for f in glob.glob(os.path.join(HERE, 'Broadway_Claude_*.xlsx'))
             if 'BACKUP' not in f and 'BEFORE' not in f]
    if not cands:
        return {}, {}
    latest = max(cands, key=os.path.getmtime)
    tmp = os.path.join(tempfile.gettempdir(), 'bpt_sheetdates.xlsx')
    dedupe._robust_copy(latest, tmp)
    ws = load_workbook(tmp, read_only=True, data_only=True).active
    rows = ws.iter_rows(values_only=True); hdr = list(next(rows))
    idx = {h: i for i, h in enumerate(hdr)}
    DATE_COLS = ['Rezoning Application', 'Referral to Public Hearing', 'Public Hearing',
                 'Rezoning Approval', 'DP Application']
    def nd(v):
        if isinstance(v, datetime.datetime): return v.date()
        if isinstance(v, datetime.date): return v
        if isinstance(v, (int, float)) and v > 40000:
            return datetime.date(1899, 12, 30) + datetime.timedelta(days=int(v))
        return None
    by_url, by_addr = {}, {}
    ai = idx.get('Address'); ri = idx.get('Reference')
    for r in rows:
        if ai is None or not r[ai]:
            continue
        dates = {c: nd(r[idx[c]]) for c in DATE_COLS if c in idx}
        by_addr[dedupe.norm(r[ai])] = dates
        if ri is not None and r[ri] and isinstance(r[ri], str):
            by_url[r[ri].rstrip('/').lower()] = dates
    return by_url, by_addr

def _dates_advanced(pairs, existing):
    for label, val in pairs:
        col = map_date_label(label)
        if col and parse_date(val) and not existing.get(col):
            return True
    return False

def cmd_classify(argv):
    new_only = '--new-only' in argv
    poly = shape(json.load(open(BOUNDARY)))
    apps = [a for a in discover.discover() if poly.contains(Point(a['lon'], a['lat']))]
    cols, tracker = load_full_tracker()
    by_addr = {dedupe.norm(r['Address']): r for r in tracker}
    by_url = {(r.get('Reference') or '').rstrip('/').lower(): r for r in tracker if r.get('Reference')}
    proc_addr, proc_url, proc_name = load_processed()
    sheet_du, sheet_da = load_sheet_dates()          # current dates from the working sheet (for dates-update)
    if proc_name:
        print(f"  (also deduping against {len(proc_addr)} rows already extracted in {proc_name})")
    state = load_state(); pending = []; seen = set()
    for a in apps:
        url = a['url']; slug = url.rstrip('/').split('/')[-1]
        if url in seen: continue
        seen.add(url)
        existing = by_addr.get(dedupe.norm(a['address'])) or by_url.get(url.rstrip('/').lower())
        rec = {'slug': slug, 'address': a['address'], 'url': url, 'lifecycle': 'active',
               'classification': None, 'scraped_key_dates': [], 'booklet_url': None, 'download_url': None,
               'existing_row': existing}
        if 'archive-it.org' in url or 'wayback' in url or slug == 'index.htm':
            rec['classification'] = 'excluded'; rec['lifecycle'] = 'archived'   # old pre-shapeyourcity app
            pending.append(rec); print(f"  {'excluded':13s} {slug[:38]:38s} [archived]"); continue
        try:
            page = sc.get(url)
        except HTTPError as e:
            rec['classification'] = 'gone' if e.code == 404 else 'scrape_error'; pending.append(rec); continue
        except Exception as e:
            rec['classification'] = 'scrape_error'; rec['error'] = type(e).__name__; pending.append(rec); continue
        rec['lifecycle'] = sc.page_status(page)
        _txt = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', page))     # confirmed-outcome signals (apply_outcomes.py)
        _ap = council_approval(_txt)
        rec['page_approval'] = _ap.isoformat() if _ap else None
        rec['page_referred_back'] = bool(re.search(r'referred back to staff', _txt, re.I))
        if rec['lifecycle'] in ('cancelled', 'withdrawn'):
            rec['classification'] = 'excluded'; pending.append(rec); continue
        chunk, pairs = sc.extract_key_dates(page); rec['scraped_key_dates'] = pairs
        rev = latest_revision(pairs)
        already_extracted = (dedupe.norm(a['address']) in proc_addr
                             or url.rstrip('/').lower() in proc_url)
        if not existing and already_extracted:
            rec['classification'] = 'already-extracted'   # in the working sheet, just not the .xlsb yet
        elif not existing:
            rec['classification'] = 'new'
        elif new_only:
            rec['classification'] = 'unchanged'
        else:
            base = state.get(url, {})
            # judge dates-update against the WORKING SHEET (current truth), falling back to the .xlsb row
            cur = sheet_du.get(url.rstrip('/').lower()) or sheet_da.get(dedupe.norm(a['address'])) or existing
            if rev and base.get('last_revision') and rev > base['last_revision']:
                rec['classification'] = 'revised-stats'
            else:
                rec['classification'] = 'dates-update' if _dates_advanced(pairs, cur) else 'unchanged'
        if rec['classification'] in ('new', 'revised-stats'):
            kind, label, href, _ = sc.find_statistics_link(page)
            rec['download_url'] = (href.rstrip('/') + '/download') if href else None
            rec['booklet_url'] = sc.resolve_download(rec['download_url'])[1] if href else None
            if rec['lifecycle'] == 'approved' and not rec['booklet_url']:
                rec['approved_no_booklet'] = True
        state[url] = {'last_revision': rev or state.get(url, {}).get('last_revision'),
                      'last_seen': datetime.date.today().isoformat()}
        pending.append(rec)
        print(f"  {rec['classification']:13s} {slug[:38]:38s} [{rec['lifecycle']}]")
    json.dump(pending, open(PENDING, 'w'), indent=2, default=str)
    need = [r for r in pending if r['classification'] in ('new', 'revised-stats')]
    json.dump(need, open(MANIFEST, 'w'), indent=2, default=str)
    open(SLUGS, 'w').write(','.join(r['slug'] for r in need))
    save_state(state)
    from collections import Counter
    print('SUMMARY:', dict(Counter(r['classification'] for r in pending)))
    print(f'{len(need)} need a booklet download (new + revised-stats)')

def cmd_finalize(argv):
    pending = json.load(open(PENDING, encoding='utf-8'))
    for r in pending:
        bp = os.path.join('slices', f"{r['slug']}__stats.pdf")          # application booklet stats sheet
        rp = os.path.join('slices', f"{r['slug']}__referral.pdf")       # approved -> Council referral report
        if os.path.exists(os.path.join(HERE, bp)):
            r['slice'] = bp.replace('\\', '/'); r['stats_source'] = 'booklet'
        elif os.path.exists(os.path.join(HERE, rp)):
            r['slice'] = rp.replace('\\', '/'); r['stats_source'] = 'referral_report'
        else:
            r['slice'] = None; r['stats_source'] = None
    json.dump(pending, open(WORKORDER, 'w'), indent=2, default=str)
    cols, tracker = load_full_tracker()
    with open(REFCSV, 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f); w.writerow(cols)
        for r in tracker: w.writerow([r.get(c) for c in cols])
    _, _, sheet = load_processed()                         # point the session at the ACTUAL working sheet
    if not sheet:                                           # (first run: refresh_existing makes today's file)
        sheet = f"Broadway_Claude_{datetime.date.today().isoformat()}.xlsx"
    open(INSTRUCTIONS, 'w', encoding='utf-8').write(_instructions(sheet))
    todo = [r for r in pending if r['classification'] in ('new', 'revised-stats', 'dates-update')]
    have_slice = [r for r in pending if r.get('slice')]
    print(f"WROTE workorder.json ({len(todo)} apps to process, {len(have_slice)} with a sliced PDF), "
          f"tracker_reference.csv, CLAUDE_CODE_INSTRUCTIONS.md")

def _instructions(sheet):
    return f"""# Claude Code session — populate the Broadway Plan tracker

Everything is downloaded and prepared in this folder. **{sheet} ALREADY EXISTS** and
contains all previously-tracked + already-extracted rows. Your job is to APPEND only the NEW / revised apps
from the work order to that same sheet (DEDUPING against rows already present — see step 5), matching the
existing rows' exact format. Do NOT rebuild, reorder, or re-extract the existing rows — they are your
template. (Run in a fresh Claude Code session in this repo, or the current one — same instructions.)

1. Read **broadway_extraction_skill.md** — the EXACT extraction spec; follow it precisely. Key rules:
   TENURE decides the unit-mix bucket (Strata vs Market Rental vs Non-Market); `area` = the Broadway Plan
   policy area + code (e.g. "Mount Pleasant Centre - Area C (MCEC)"); zoning codes; total_commercial_area =
   the COMMERCIAL FSR area; FSR/FSR-area = the GROSS FSR (proposed); height = storeys.
2. Read **workorder.json** — the apps to process. Each: slug, address, url, `classification`
   (new / revised-stats / dates-update / already-extracted / gone / excluded), `slice` (the stats PDF path,
   or null), `stats_source` (booklet | referral_report | null), `scraped_key_dates`, `lifecycle`,
   `existing_row` (current tracker values, for updates).
3. Reference **tracker_reference.csv** (the tracker's 68 columns + existing rows). The output spreadsheet's
   columns MUST be EXACTLY this header row, in this order, then two extra columns: `Status`, `Review_Notes`.
   Use the existing rows to match conventions (zoning full-names, Area codes, how each field is written).
4. Process each app ONE AT A TIME (open its PDF individually with your Read tool — do NOT call claude -p;
   you can zoom/re-read dense sheets like 2000 W 12th, which is why we use a session, not headless). Each
   app carries `stats_source` = "booklet" | "referral_report" | null and `lifecycle` (active/approved).
   - **new / revised-stats with `stats_source` = "booklet"**: read its `slice` PDF, extract per the skill,
     build a full 68-column row: all extraction fields + Plan="Broadway Plan" + Area + Reference=url + map
     `scraped_key_dates` to the date columns [ "Application received"/"Rezoning application"/"Application
     Intake" -> Rezoning Application; "Referral"/"Referred to..." -> Referral to Public Hearing; "Public
     Hearing" -> Public Hearing; "Council meeting"/"approved" -> Rezoning Approval ] written as real dates;
     leave Developer Tier blank; set
     `Stall` to this A1 formula (date columns: Rezoning Application=J, Rezoning Approval=N, DP Application=O;
     replace <r> with the row number) and number-format that cell 0:
     =IF(N<r>>0,IF(O<r>>0,O<r>-N<r>,TODAY()-N<r>),IF(J<r>>0,TODAY()-J<r>,"")) — NEVER DAYS() or [bracketed]
     structured refs (both show #NAME? in a plain sheet). Make Reference a clickable hyperlink (see step 5).
     A rasterized booklet (slice is an image with no selectable text) is fine — read it visually/zoomed.
   - **new / revised-stats with `stats_source` = "referral_report"** (these are APPROVED apps — the City
     removed the booklet, so the slice is the Council Referral Report's Development-Statistics appendix
     "Appendix G/H"): extract the SAME fields from that table — Site Area, Maximum FSR -> fsr, Floor Area ->
     fsr_area/total_gfa, Maximum Height (metres -> convert to storeys if only metres given, else leave the
     storeys if stated), Land Use -> asset_class, the Unit Mix table -> unit buckets by its stated TENURE
     ("Secured Rental" -> market_*, with the below-market/BMR share -> nonmarket_*; "Strata" -> strata_*),
     Architect, and Registered Owner -> Developer; zoning from the "Proposed Zoning / CD-1" line. Parking &
     bicycle are usually written "as per Parking By-law" (no number) -> leave null. Fill dates + Stall as
     above. Set **Status = "Approved"** and **highlight the row a distinct colour (light ORANGE, FCE4D6)** so
     it's clearly an already-approved project; put "stats from Council Referral Report (Appendix G/H)" in
     Review_Notes.
   - **new with `slice` = null and lifecycle "active"** (early application — no statistics document posted
     yet): create an identity + key-dates row only, Status = "Needs Review", Review_Notes = "no statistics
     document posted yet (early application)".
   - **slug "index.htm" / classification "already-extracted" / archived**: SKIP — already handled or out of
     scope; list in the summary, do not add a row.
   - **dates-update** (an EXISTING project whose key dates advanced): find its row already in the sheet (match
     on address) and overlay ONLY the changed key dates / status IN PLACE — do NOT append a new row and do NOT
     skip it. If no matching row exists, treat it as new.
   - **gone / excluded**: list in the summary; do not add rows.
5. For **new / revised-stats** apps, APPEND each as a NEW row at the bottom of **{sheet}**,
   matching the existing rows' column order exactly (they're your template; there is NO summary block — append
   straight at the next empty row). **First DEDUPE: drop any new app whose Address already matches a row in the
   sheet** (a prior run may have added it). (dates-update apps are updated in place per step 4, NOT appended.)
   For each appended row set `Status` + `Review_Notes`, write the dates + the
   Stall formula (step 4), make the **Reference** cell a clickable hyperlink (`cell.hyperlink = url`;
   `Font(color='0563C1', underline='single')`), and colour the row by Status: New = light BLUE, Approved =
   light ORANGE (FCE4D6), Needs Review = YELLOW. Then extend **Table1**'s range and the two conditional-format
   ranges (Stall `P`, Address `C`) down to the new last row. Do NOT touch the existing rows or the original
   .xlsb. Close the file in Excel first (Excel locks it).
6. Summarize: counts of new / updated / needs-review / gone, and list anything flagged with the reason.
"""

if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'classify'
    {'classify': cmd_classify, 'finalize': cmd_finalize}[cmd](sys.argv[2:])
