"""
Statistics-page slicer (PyMuPDF).
Fixes two extractor gaps:
  (1) coverage  -> scans the WHOLE booklet for every "PROJECT STATISTICS" sheet (incl. the
                   separate Parking/Bike and Commercial/Childcare sheets), not just a window.
  (2) rasterized -> renders each selected page to ONE flattened, resolution-capped image, so
                   oversized/image-dense booklets (e.g. 111-e-5) no longer blow up claude -p.
Output is a compact image-PDF of just the stats sheets.
"""
import os, sys, fitz

STAT_TITLES = ('PROJECT STATISTIC', 'PROJECT STATS')
# the Project Directory / team page carries the developer/applicant (not on the stats sheets)
DIR_TITLES = ('PROJECT DIRECTORY', 'PROJECT TEAM', 'DEVELOPMENT TEAM', 'PROJECT INFORMATION')
STAT_KW = ['statistic','dwelling unit','gross floor area','floor space ratio','unit mix',
           'unit count','parking','bicycle','site area','f.s.r','below market','amenity','commercial']

def find_stats_pages(doc):
    titled, scored, directory = [], [], []
    for i in range(doc.page_count):
        t = doc[i].get_text()           # fast, even on 100+ MB booklets
        U = t.upper()
        if any(s in U for s in STAT_TITLES):
            titled.append(i)
        if any(s in U for s in DIR_TITLES):
            directory.append(i)
        scored.append((sum(t.lower().count(k) for k in STAT_KW), i))
    return titled, scored, directory

def render_slice(booklet_path, out_path, anchor=None, cap=2400, max_pages=20):
    doc = fitz.open(booklet_path); n = doc.page_count
    titled, scored, directory = find_stats_pages(doc)
    keep_set = set(titled)
    # multi-page stats: extend forward from each titled page over CONTINUATION sheets (dense stats, not a
    # floor plan/elevation/render), so stats spanning e.g. pp.55-57 all get pulled. Stops at the first
    # non-stats drawing (which is why single-sheet booklets like 2000 stay 1 page, not padded).
    EXCLUDE_TITLES = ('FLOOR PLAN', 'ELEVATION', 'SECTION', 'RENDER', 'CONTEXT', 'RATIONALE',
                      'DIAGRAM', 'PERSPECTIVE', 'LANDSCAPE', 'COVER SHEET', 'DRAWING LIST')
    score_by = {i: s for s, i in scored}
    for t in list(titled):
        for j in range(t + 1, min(n, t + 4)):
            if j in keep_set:
                continue
            U = doc[j].get_text().upper()
            if any(x in U for x in EXCLUDE_TITLES):
                break                              # hit a drawing -> stop following this run
            if score_by.get(j, 0) >= 4:            # dense stats continuation page -> include
                keep_set.add(j)
            else:
                break
    keep_set |= set(directory[:1])                 # 1 directory page -> carries developer/applicant
    if not titled and anchor:                      # ONLY backstop with the anchor window when NO stats
        si = anchor-1                              # sheet is titled (e.g. 1110). When titled sheets exist
        keep_set |= set(range(max(0,si-1), min(n, si+5)))   # (e.g. 2000 = 1 sheet), don't pad with dense
                                                   # neighbouring floor-plan pages that time out the reader.
    if keep_set:
        method = 'stats+anchor' if (titled and anchor) else ('all-stats-pages' if titled else 'anchor-window')
    else:                                          # rasterized/garbled, no anchor -> keyword score
        scored.sort(reverse=True)
        keep_set = set(i for sc,i in scored[:6] if sc>=2) or set(range(min(6,n)))
        method = 'scored-fallback'
    keep = sorted(keep_set)[:max_pages]
    out = fitz.open()
    for i in keep:
        page = doc[i]; r = page.rect
        longest = max(r.width, r.height) or 1.0
        scale = min(cap/longest, 2.5)              # cap longest side; never upscale much
        pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
        p = out.new_page(width=pix.width, height=pix.height)
        p.insert_image(p.rect, pixmap=pix)
    out.save(out_path, deflate=True, garbage=3)
    res = {'pages':[i+1 for i in keep], 'booklet_pages':n, 'method':method,
           'kb':round(os.path.getsize(out_path)/1024,1)}
    out.close(); doc.close()
    return res

if __name__ == '__main__':
    bk, outp = sys.argv[1], sys.argv[2]
    anc = int(sys.argv[3]) if len(sys.argv) > 3 and sys.argv[3].isdigit() else None
    cap = int(sys.argv[4]) if len(sys.argv) > 4 else 2400
    print(render_slice(bk, outp, anc, cap))
