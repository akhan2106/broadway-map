"""
Phase (b) discovery + assembly (the Python half; run_phase_b.sh chains the stages).

  python phase_b.py discover [--refresh-existing|--all]
      -> writes phase_b_manifest.json (new apps + scraped statistics link/key dates) and
         phase_b_slugs.txt (comma-separated slugs for run_extract.sh SLUGS=).
  python phase_b.py assemble
      -> reads manifest + extracted/<slug>.json -> Broadway_New_Apps_<date>.xlsx + updates state.json
"""
import os, re, sys, json, datetime
import discover, dedupe, build_output
import select_and_scrape as sc                      # get, find_statistics_link, extract_key_dates, resolve_download
from shapely.geometry import shape, Point

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, 'state.json')
BOUNDARY = os.path.join(HERE, 'broadway_boundary.geojson')
MANIFEST_B = os.path.join(HERE, 'phase_b_manifest.json')
SLUGS_FILE = os.path.join(HERE, 'phase_b_slugs.txt')

DATE_MAP = [('rezoning application', 'Rezoning Application'), ('application received', 'Rezoning Application'),
            ('referral', 'Referral to Public Hearing'), ('public hearing', 'Public Hearing'),
            ('council', 'Rezoning Approval'), ('rezoning approved', 'Rezoning Approval'),
            ('rezoning enacted', 'Rezoning Approval'), ('dp application', 'DP Application')]

def load_state():
    return json.load(open(STATE)) if os.path.exists(STATE) else {'processed': {}}
def save_state(s):
    json.dump(s, open(STATE, 'w'), indent=2, default=str)

def parse_date(s):
    for fmt in ('%B %d, %Y', '%b %d, %Y', '%B %d %Y', '%b. %d, %Y'):
        try: return datetime.datetime.strptime(s.strip(), fmt).date()
        except ValueError: pass
    return None

def discover_new(refresh_existing=False, include_all=False):
    poly = shape(json.load(open(BOUNDARY)))
    apps = discover.discover()
    inb = [a for a in apps if poly.contains(Point(a['lon'], a['lat']))]
    rows = dedupe.load_tracker_rows()
    new = inb if (refresh_existing or include_all) else dedupe.new_only(inb, rows)
    if not (refresh_existing or include_all):
        st = load_state()
        new = [a for a in new if a['url'] not in st['processed']]
    return new

def cmd_discover(argv):
    new = discover_new('--refresh-existing' in argv, '--all' in argv)
    print(f"{len(new)} new Broadway apps to process")
    manifest = []
    for a in new:
        slug = a['url'].rstrip('/').split('/')[-1]
        rec = {'slug': slug, 'address': a['address'], 'url': a['url'], 'status': a['status'],
               'download_url': None, 'booklet_url': None, 'key_date_pairs': []}
        try:
            page = sc.get(a['url'])
            rec['lifecycle'] = sc.page_status(page)
            if rec['lifecycle'] in ('cancelled', 'withdrawn'):
                print(f"  EXCLUDED {slug[:34]:34s} ({rec['lifecycle']})")
                continue                                      # dead application -> keep out of the tracker
            kind, label, href, _ = sc.find_statistics_link(page)
            rec['doc_kind'] = kind
            rec['download_url'] = (href.rstrip('/') + '/download') if href else None
            rec['booklet_url'] = sc.resolve_download(rec['download_url'])[1] if href else None
            chunk, pairs = sc.extract_key_dates(page)
            rec['key_date_pairs'] = pairs
            if rec['lifecycle'] == 'approved' and not rec['booklet_url']:
                rec['approved_no_booklet'] = True             # booklet often removed -> referral report
        except Exception as e:
            rec['scrape_error'] = type(e).__name__
        manifest.append(rec)
        print(f"  {slug[:34]:34s} [{rec.get('lifecycle','?')}] stats={'Y' if rec.get('booklet_url') else 'N'}")
    json.dump(manifest, open(MANIFEST_B, 'w'), indent=2, default=str)
    open(SLUGS_FILE, 'w').write(','.join(m['slug'] for m in manifest))
    print('wrote phase_b_manifest.json +', len(manifest), 'slugs')

def cmd_assemble(argv):
    manifest = json.load(open(MANIFEST_B, encoding='utf-8'))
    state = load_state(); rows = []
    for m in manifest:
        slug = m['slug']; notes = []
        row = {'Plan': 'Broadway Plan', 'Address': m['address'], 'Reference': m['url']}
        exf = os.path.join(HERE, 'extracted', slug + '.json')
        needs = False; has_stats = False; has_identity = False   # only flag genuinely-missing data
        if os.path.exists(exf):
            ex = json.load(open(exf)); has_stats = True
            for k, v in ex.items():
                if not k.startswith('_') and v is not None:
                    row[k] = v
            has_identity = any(row.get(c) for c in ('Architect', 'Current Zoning', 'Asset Class'))
            if not has_identity:
                notes.append('identity pending - will re-extract on next run')
            if ex.get('_flags'):
                notes.append('flags: ' + '; '.join(ex['_flags'][:2]))   # advisory, not a blocker
        elif m.get('booklet_url'):
            notes.append('auto-extract failed (e.g. throttle/rasterized) - enter stats manually'); needs = True
        if not m.get('booklet_url'):
            if m.get('approved_no_booklet'):
                notes.append('approved - final stats in the Referral Report (booklet removed)')
            else:
                notes.append('no Statistics PDF posted yet')
            needs = True
        for label, val in (m.get('key_date_pairs') or []):
            for kw, col in DATE_MAP:
                if kw in label.lower():
                    d = parse_date(val)
                    if d: row[col] = d
                    break
        row['Needs_Review'] = needs; row['Review_Notes'] = '; '.join(notes)
        rows.append(row)
        if has_stats and has_identity and not needs:    # "done" only when stats AND identity are filled
            state['processed'][m['url']] = datetime.date.today().isoformat()
        else:
            state['processed'].pop(m['url'], None)       # incomplete -> ensure it re-runs next time
    out = os.path.join(HERE, f"Broadway_New_Apps_{datetime.date.today().isoformat()}.xlsx")
    build_output.write_xlsx(rows, out)
    save_state(state)
    flagged = sum(1 for r in rows if r['Needs_Review'])
    print(f"WROTE {out} | {len(rows)} rows, {flagged} flagged for review")

if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'discover'
    {'discover': cmd_discover, 'assemble': cmd_assemble}[cmd](sys.argv[2:])
