"""
Step 2 (v2): For each app, drive REAL Chrome (past Cloudflare) to fetch the booklet, then slice
the statistics pages using the #page=N anchor from the Statistics download redirect (fast: copies
a small page window by index, NO full-document text extraction). Resumable; reuses booklets already
downloaded to TEMP.
"""
import os, json, base64, asyncio, re
from patchright.async_api import async_playwright
import slice_lib   # PyMuPDF-based: full-booklet stats-page scan + resolution-capped rendering

HERE = os.path.dirname(os.path.abspath(__file__))
TEMP = os.environ["TEMP"]
PROFILE = os.path.join(TEMP, "pw_profile")
SLICES = os.path.join(HERE, "slices"); os.makedirs(SLICES, exist_ok=True)
BOOKLET_CACHE = os.path.join(HERE, "booklets_cache"); os.makedirs(BOOKLET_CACHE, exist_ok=True)
ONLY = set(s for s in os.environ.get("SLUGS","").split(",") if s)   # optional subset filter

FETCH_JS = """async (url) => {
  try {
    const r = await fetch(url, {credentials:'include'});
    if(!r.ok) return {err:'http '+r.status};
    const buf = await r.arrayBuffer(); const bytes = new Uint8Array(buf);
    let bin=''; const CH=0x8000;
    for(let i=0;i<bytes.length;i+=CH){ bin += String.fromCharCode.apply(null, bytes.subarray(i,i+CH)); }
    return {b64: btoa(bin), len: bytes.length};
  } catch(e){ return {err:String(e)}; }
}"""

STAT_KW=['statistic','dwelling unit','gross floor area','floor space ratio','unit mix','unit count','f.s.r','site area']

def anchor_page(booklet_url):
    m=re.search(r'#page=(\d+)', booklet_url or '')
    return int(m.group(1)) if m else None

def slice_pages(reader, indices, slug):
    w=PdfWriter()
    for i in indices:
        if 0<=i<len(reader.pages): w.add_page(reader.pages[i])
    out=os.path.join(SLICES, f"{slug}__stats.pdf")
    with open(out,'wb') as f: w.write(f)
    return out

def make_slice(bpath, slug, anchor):
    r=PdfReader(bpath); n=len(r.pages)
    if anchor:
        # bounded scan around the anchor to capture the FULL contiguous PROJECT STATISTICS run
        # (unit mix + parking/bike + commercial-area sheets), not just a fixed window.
        si=anchor-1; lo=max(0,si-2); hi=min(n, si+12)
        keep=[]
        for i in range(lo,hi):
            try: t=(r.pages[i].extract_text() or '')
            except Exception: t=''
            U=t.upper()
            if 'PROJECT STATISTIC' in U or 'PROJECT STATS' in U or sum(t.lower().count(k) for k in STAT_KW)>=3:
                keep.append(i)
        if keep:
            keep=list(range(min(keep), max(keep)+1))[:16]      # contiguous, capped
            method='anchor-scan'
        else:
            keep=list(range(max(0,si-1), min(n, si+5))); method='anchor-window'  # fallback
        return slice_pages(r, keep, slug), n, [i+1 for i in keep], method
    if n<=12:                                     # dedicated statistics.pdf -> take whole file
        return slice_pages(r, list(range(n)), slug), n, list(range(1,n+1)), 'whole'
    # bounded fallback: scan first 30 pages for the title
    titled=[]
    for i in range(min(30,n)):
        try: t=(r.pages[i].extract_text() or '').upper()
        except Exception: t=''
        if 'PROJECT STATISTIC' in t or 'PROJECT STATS' in t: titled.append(i)
    if not titled:
        for i in range(min(30,n)):
            try: t=(r.pages[i].extract_text() or '').lower()
            except Exception: t=''
            if sum(t.count(k) for k in STAT_KW)>=3: titled.append(i)
    if not titled: return None, n, [], 'scan-miss'
    lo,hi=min(titled),max(titled)
    idx=list(range(lo, min(n, hi+1)))[:8]
    return slice_pages(r, idx, slug), n, [i+1 for i in idx], 'scan'

async def main():
    manifest=json.load(open(os.path.join(HERE, os.environ.get('MANIFEST_FILE','manifest.json')),encoding='utf-8'))
    log=[]
    async with async_playwright() as p:
        ctx=await p.chromium.launch_persistent_context(PROFILE, channel="chrome", headless=False,
                                                        no_viewport=True, accept_downloads=True)
        page=ctx.pages[0] if ctx.pages else await ctx.new_page()
        try:
            await page.goto("https://rezoning.vancouver.ca/", wait_until="domcontentloaded", timeout=60000)
            await page.wait_for_timeout(4000)
        except Exception as e: print("warmup:",type(e).__name__)

        for app in manifest:
            slug=app['slug']
            if ONLY and slug not in ONLY: continue
            rec={'slug':slug,'address':app['address']}
            spath=os.path.join(SLICES, f"{slug}__stats.pdf")
            if os.path.exists(spath):
                rec.update(status='ok',note='resume-existing'); log.append(rec); print("  RESUME",slug); continue
            anchor=anchor_page(app.get('booklet_url'))
            bpath=os.path.join(BOOKLET_CACHE, f"{slug}.pdf")   # cached (kept for free re-slices)
            # reuse booklet on disk if present & valid
            need_dl=True
            if os.path.exists(bpath):
                try:
                    with open(bpath,'rb') as f: need_dl = f.read(4)!=b'%PDF'
                except Exception: need_dl=True
            if need_dl:
                target=app.get('booklet_url') or app.get('download_url')
                if not target:
                    rec.update(status='no_stats_url'); log.append(rec); print("  NOURL",slug); continue
                try:
                    await page.goto(target, wait_until="load", timeout=60000)
                except Exception as e:
                    rec.update(status='nav_fail',err=type(e).__name__); log.append(rec); print("  NAVFAIL",slug); continue
                await page.wait_for_timeout(3000)
                try: res=await page.evaluate(FETCH_JS, page.url)
                except Exception as e:
                    rec.update(status='fetch_exc',err=str(e)[:60]); log.append(rec); print("  FETCHEXC",slug); continue
                if 'b64' not in res:
                    rec.update(status='fetch_fail',err=res.get('err')); log.append(rec); print("  FETCHFAIL",slug,res.get('err')); continue
                data=base64.b64decode(res['b64']); del res
                if data[:4]!=b'%PDF':
                    rec.update(status='not_pdf',size=len(data)); log.append(rec); print("  NOTPDF",slug); continue
                with open(bpath,'wb') as f: f.write(data)
                del data
            # slice (PyMuPDF: all PROJECT STATS sheets, rendered at capped resolution)
            try:
                info=slice_lib.render_slice(bpath, spath, anchor, cap=int(os.environ.get("CAP","2400")))
                sp=spath; npages=info['booklet_pages']; statpages=info['pages']; method=info['method']
            except Exception as e:
                rec.update(status='slice_fail',err=str(e)[:80]); log.append(rec); print("  SLICEFAIL",slug,str(e)[:60]); continue
            # booklet kept in BOOKLET_CACHE for free re-slicing
            if not sp:
                rec.update(status='no_stats',booklet_pages=npages,method=method); log.append(rec); print("  NOSTATS",slug); continue
            kb=round(os.path.getsize(sp)/1024,1)
            rec.update(status='ok',booklet_pages=npages,stat_pages=statpages,method=method,
                       anchor=anchor,slice=os.path.basename(sp),slice_kb=kb)
            log.append(rec)
            print(f"  OK {slug:34s} n={npages:3d} anchor={anchor} pages={statpages} {kb}KB ({method})")
        await ctx.close()
    json.dump(log, open(os.path.join(HERE,'download_log.json'),'w',encoding='utf-8'), indent=2, default=str)
    print("DONE:", sum(1 for r in log if r['status']=='ok'),"/",len(log),"ok")

if __name__=='__main__':
    asyncio.run(main())
