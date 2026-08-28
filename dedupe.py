"""
Phase (b) dedupe: keep only discovered apps NOT already in the tracker.
Matches by normalized address and by shapeyourcity URL.
"""
import os, re, shutil, tempfile
from pyxlsb import open_workbook

# Path to the ground-truth Broadway Plan tracker .xlsb. Resolution order:
#   1. BROADWAY_TRACKER env var, if set
#   2. the author's local master, if present (so the author's own runs use their live tracker)
#   3. the copy bundled in this repo (so a fresh clone works with zero config)
_HERE = os.path.dirname(os.path.abspath(__file__))
_AUTHOR_TRACKER = r"C:\Users\Ahmed.Khan\OneDrive - Townline Homes Inc\Desktop\zach dev\Broadway Plan Tracker.xlsb"
_BUNDLED_TRACKER = os.path.join(_HERE, 'Broadway Plan Tracker.xlsb')
TRACKER = os.environ.get(
    'BROADWAY_TRACKER',
    _AUTHOR_TRACKER if os.path.exists(_AUTHOR_TRACKER) else _BUNDLED_TRACKER)

_ABBR = {'east': 'e', 'west': 'w', 'north': 'n', 'south': 's',
         'avenue': 'ave', 'av': 'ave', 'street': 'st', 'boulevard': 'blvd',
         'road': 'rd', 'drive': 'dr', 'place': 'pl', 'and': '&'}

def norm(addr):
    s = (addr or '').lower()
    s = re.sub(r'[^a-z0-9 ]', ' ', s)
    s = re.sub(r'\b(\d+)(st|nd|rd|th)\b', r'\1', s)      # 6th -> 6
    toks = [_ABBR.get(t, t) for t in s.split()]
    return ' '.join(toks)

def _robust_copy(src, tmp):
    """Copy a file that Excel/OneDrive may hold a lock on (shutil fails; PowerShell -Force works)."""
    try:
        shutil.copy(src, tmp); return
    except PermissionError:
        import subprocess
        subprocess.run(["powershell", "-NoProfile", "-Command",
                        f"Copy-Item -LiteralPath '{src}' -Destination '{tmp}' -Force"],
                       check=True, capture_output=True)

def load_tracker_rows(path=None):
    src = path or TRACKER
    tmp = os.path.join(tempfile.gettempdir(), 'bpt_dedupe.xlsb')
    _robust_copy(src, tmp)
    with open_workbook(tmp) as wb:
        with wb.get_sheet('Data') as ws:
            rows = [[c.v for c in r] for r in ws.rows()]
    hdr = rows[0]; ai = hdr.index('Address'); ri = hdr.index('Reference')
    return [{'Address': r[ai], 'Reference': r[ri]} for r in rows[1:] if r[ai]]

def new_only(apps, tracker_rows):
    seen_addr = {norm(r['Address']) for r in tracker_rows}
    seen_url = {(r.get('Reference') or '').rstrip('/').lower() for r in tracker_rows if r.get('Reference')}
    out = []
    for a in apps:
        if norm(a['address']) in seen_addr:
            continue
        if (a.get('url') or '').rstrip('/').lower() in seen_url:
            continue
        out.append(a)
    return out
