"""
Step 1 of the Broadway Plan tracker pipeline.
- Reads the existing tracker (ground truth).
- Picks applications that (a) have a shapeyourcity URL and (b) already have stats filled in.
- Scrapes each shapeyourcity page for: the "Statistics" document /download link, key dates text,
  and a few header facts (developer/architect/zoning) for secondary validation.
- Emits manifest.json with ground-truth stat values for later comparison.
"""
import os, re, json, urllib.request, urllib.error, html as ihtml

TEMP = os.environ["TEMP"]
HERE = os.path.dirname(os.path.abspath(__file__))
TRACKER_COPY = os.path.join(TEMP, "bpt_copy.xlsb")

STAT_FIELDS = [
 'Site Area (sf)','Total GFA (sf)','FSR','FSR Area (sf)','Height (Storeys)',
 'Total Market Rental Units','Market Rental Studios','Market Rental 1 Bedroom','Market Rental 2 Bedroom','Market Rental 3 Bedroom','Market Rental 4 Bedroom','Market Rental TH',
 'Total Non-Market Rental Units','Non-Market Rental Studio','Non-Market Rental 1 Bedroom','Non-Market Rental 2 Bedroom','Non-Market Rental 3 Bedroom','Non-Market Rental 4 Bedroom',
 'Total Supportive Housing Units','Total Strata Residential Units','Strata Studio','Strata 1 Bedroom','Strata 2 Bedroom','Strata 3 Bedroom','Strata TH',
 'Total Seniors Housing Units','Total Live-Work Units','Total Hotel Units',
 'Total Commercial Area','Grocery Store Area','Childcare Area','Retail Commercial Area','Total Office Area',
 'Parking Stalls','Bike Stalls']
DATE_FIELDS = ['Rezoning Application','UDP','Referral to Public Hearing','Public Hearing','Rezoning Approval',
 'DP Application','Prior-to Letter','DP Issued','Demo Permit Application','Demo Permit Issued']

UA = {'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36'}

def get(url, timeout=30):
    req = urllib.request.Request(url, headers=UA)
    return urllib.request.urlopen(req, timeout=timeout).read().decode('utf-8','ignore')

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*a,**k): return None
_op = urllib.request.build_opener(NoRedirect)

def resolve_download(dl_url, timeout=30):
    req = urllib.request.Request(dl_url, headers=UA)
    try:
        r=_op.open(req, timeout=timeout); return r.status, r.headers.get('Location')
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get('Location')

def find_statistics_link(page_html):
    # all document anchors with their visible label
    anchors = re.findall(r'<a[^>]*href="([^"]*documents/\d+)"[^>]*>(.*?)</a>', page_html, re.I|re.S)
    labeled = []
    for href, inner in anchors:
        label = re.sub(r'<[^>]+>',' ', inner)
        label = ihtml.unescape(re.sub(r'\s+',' ',label)).strip()
        labeled.append((label, href))
    # prefer a label containing 'statistic'
    for label, href in labeled:
        if re.search(r'statistic', label, re.I):
            return ('statistics', label, href, labeled)
    # fallback: application booklet (stats live inside it)
    for label, href in labeled:
        if re.search(r'booklet|application', label, re.I):
            return ('booklet', label, href, labeled)
    return (None, None, None, labeled)

def page_status(page_html):
    """Detect application lifecycle status from the shapeyourcity page text."""
    txt = ihtml.unescape(re.sub(r'<[^>]+>', ' ', page_html))
    txt = re.sub(r'\s+', ' ', txt).lower()
    if 'withdrawn' in txt: return 'withdrawn'
    if re.search(r'\bcancell?ed\b', txt): return 'cancelled'
    if 'approved by council' in txt or 'application was approved' in txt: return 'approved'
    return 'active'

def extract_key_dates(page_html):
    # grab the chunk around "Key Dates" and pull "Label: Month DD, YYYY" pairs
    txt = re.sub(r'<[^>]+>',' ', page_html)
    txt = ihtml.unescape(re.sub(r'\s+',' ',txt))
    m = re.search(r'Key Dates(.{0,600})', txt, re.I)
    chunk = m.group(1) if m else ''
    pairs = re.findall(r'([A-Z][A-Za-z &/\-]{3,40}?)\s*[:\-]?\s*([A-Z][a-z]+ \d{1,2},? \d{4})', chunk)
    return chunk[:400], pairs

def main():
    from pyxlsb import open_workbook
    with open_workbook(TRACKER_COPY) as wb:
        with wb.get_sheet('Data') as ws:
            rows=[[c.v for c in r] for r in ws.rows()]
    hdr = rows[0]
    idx = {h:i for i,h in enumerate(hdr) if h}
    data = [r for r in rows[1:] if r[3] and r[idx['Reference']]]

    # candidates: have URL + have Site Area (ground truth present)
    cand = [r for r in data if r[idx['Site Area (sf)']] not in (None,'',0)]
    print(f"{len(data)} rows w/ URL; {len(cand)} have Site Area ground-truth")

    manifest=[]
    TARGET=22
    for r in cand:
        if len(manifest) >= TARGET: break
        url = r[idx['Reference']]
        addr = r[idx['Address']]
        slug = url.rstrip('/').split('/')[-1]
        try:
            page = get(url)
        except Exception as e:
            print("  skip (page err)", addr, type(e).__name__); continue
        kind, label, href, labeled = find_statistics_link(page)
        if not href:
            print("  skip (no doc link)", addr, "| docs:", [l for l,_ in labeled][:4]); continue
        dl = href.rstrip('/') + '/download'
        status, loc = resolve_download(dl)
        dates_chunk, date_pairs = extract_key_dates(page)
        gt = {f: r[idx[f]] for f in STAT_FIELDS}
        gtd = {f: r[idx[f]] for f in DATE_FIELDS}
        manifest.append({
            'address': addr, 'slug': slug, 'url': url,
            'doc_kind': kind, 'doc_label': label,
            'download_url': dl, 'redirect_status': status, 'booklet_url': loc,
            'key_dates_raw': dates_chunk, 'key_date_pairs': date_pairs,
            'ground_truth_stats': gt, 'ground_truth_dates': gtd,
        })
        print(f"  [{len(manifest):2d}] {addr[:42]:42s} -> {kind} -> {(loc or '')[:60]}")

    out = os.path.join(HERE, 'manifest.json')
    with open(out,'w',encoding='utf-8') as f:
        json.dump(manifest, f, indent=2, default=str)
    print("WROTE", out, "with", len(manifest), "applications")

if __name__=='__main__':
    main()
