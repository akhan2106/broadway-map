"""
Referral-report path for APPROVED rezoning apps. After Council approval the City removes the application
booklet, so there's no PROJECT STATISTICS sheet to slice. The final numbers instead live in the Council
REFERRAL REPORT (linked on the shapeyourcity page as "Referral report" -> council.vancouver.ca/<date>/
documents/rr<N>.pdf). Its last appendices carry a "Development Statistics" table (Appendix H: site area,
FSR, height, floor area, unit mix + tenure, architect, registered owner) and a "Public Benefits Summary"
(Appendix G). This module: find that link, download the PDF (Cloudflare needs a Referer + cookie jar),
and slice the stats appendix pages to a compact image-PDF the extraction session can read.

  find_referral_link(page_html) -> (url, label) | (None, None)
  download_referral(url)        -> bytes
  slice_referral(pdf_bytes, out_path) -> dict(pages, method, kb)
"""
import os, re, time, html as ihtml, urllib.request, http.cookiejar
import fitz

REF_HOST = 'council.vancouver.ca'
H = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) '
                   'Chrome/124.0 Safari/537.36',
     'Accept': 'text/html,application/xhtml+xml,application/pdf,*/*;q=0.8',
     'Accept-Language': 'en-US,en;q=0.9',
     'Referer': 'https://council.vancouver.ca/',
     'Connection': 'keep-alive'}
_cj = http.cookiejar.CookieJar()
_op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(_cj))

# pages whose TITLE marks the stats appendix, and the keywords that score a stats table
TITLE_RX = re.compile(r'DEVELOPMENT STATISTICS|PUBLIC BENEFITS SUMMARY|REZONING APPLICATION SUMMARY|'
                      r'APPLICANT,?\s+PROPERTY,?\s+AND\s+DEVELOPMENT\s+PROPOSAL', re.I)
KW = ['development statistics', 'public benefits summary', 'site area', 'maximum fsr', 'floor space ratio',
      'buildable floor area', 'floor area', 'unit mix', 'secured rental', 'below-market', 'below market',
      'strata', 'registered owner', 'architect', 'parking', 'bicycle', 'land use', 'maximum height']


def find_referral_link(page_html):
    """Return (absolute_url, label) of the Council referral/report PDF on a shapeyourcity page, else
    (None, None). The link is a council.vancouver.ca/<date>/documents/<rr|r><N>.pdf. Older approved apps
    label it 'Referral report'; recent (2026) ones label it just 'Report'. Priority: a 'referral'-labelled
    link, then an rr*.pdf, then a plain 'Report'/r*.pdf — so we never grab an agenda or a policy guideline."""
    cands = []
    for href, inner in re.findall(r'<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', page_html, re.I | re.S):
        label = ihtml.unescape(re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', inner))).strip()
        if REF_HOST not in href or not href.lower().endswith('.pdf'):
            continue
        fn = href.rsplit('/', 1)[-1].lower()
        if re.search(r'referral', label, re.I):
            pr = 0
        elif re.match(r'rr\d+\.pdf$', fn):
            pr = 1
        elif label.strip().lower() == 'report' or re.match(r'r\d+\.pdf$', fn):
            pr = 2
        else:
            continue
        cands.append((pr, ihtml.unescape(href), label))
    if not cands:
        return (None, None)
    cands.sort(key=lambda x: x[0])
    return (cands[0][1], cands[0][2])


def download_referral(url, tries=4, timeout=90):
    last = None
    for k in range(tries):
        try:
            return _op.open(urllib.request.Request(url, headers=H), timeout=timeout).read()
        except urllib.error.HTTPError as e:        # Cloudflare is flaky; back off and retry
            last = e; time.sleep(1.5 * (k + 1))
    raise last


def _stats_pages(doc):
    titled, scored = [], []
    for i in range(doc.page_count):
        t = doc[i].get_text(); tl = t.lower()
        if TITLE_RX.search(t):
            titled.append(i)
        scored.append((sum(tl.count(k) for k in KW), i))
    return titled, scored


def slice_referral(pdf_bytes, out_path, cap=2400, max_pages=8):
    doc = fitz.open(stream=pdf_bytes, filetype='pdf'); n = doc.page_count
    titled, scored = _stats_pages(doc)
    keep = set(titled)
    # the stats appendices are adjacent; pull a strongly-scoring neighbour right after a titled page
    score_by = {i: s for s, i in scored}
    for t in list(titled):
        for j in (t - 1, t + 1):
            if 0 <= j < n and score_by.get(j, 0) >= 5:
                keep.add(j)
    if not keep:                                   # no explicit title -> top-scoring pages in the back half
        back = [(s, i) for s, i in scored if i >= n // 2]
        back.sort(reverse=True)
        keep = set(i for s, i in back[:3] if s >= 6)
    method = 'titled-appendix' if titled else ('scored-back-half' if keep else 'none')
    keep = sorted(keep)[:max_pages]
    out = fitz.open()
    for i in keep:
        page = doc[i]; r = page.rect
        scale = min(cap / (max(r.width, r.height) or 1.0), 2.5)
        pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
        p = out.new_page(width=pix.width, height=pix.height)
        p.insert_image(p.rect, pixmap=pix)
    if keep:
        out.save(out_path, deflate=True, garbage=3)
    res = {'pages': [i + 1 for i in keep], 'report_pages': n, 'method': method,
           'kb': round(os.path.getsize(out_path) / 1024, 1) if keep and os.path.exists(out_path) else 0}
    out.close(); doc.close()
    return res
