"""
Build Broadway_Map.html: an interactive Leaflet map of EVERY application in the latest
Broadway_Claude_<date>.xlsx (all rows are plotted; the boundary is only a visual overlay, points may fall
outside it). Markers are coloured by APPROVAL LIFECYCLE (orange = has a Council Rezoning Approval date;
blue = still under review; grey = withdrawn). Search box, clickable rezoning-page link per popup, and the
official Broadway Plan boundary (Vine St-Clark Dr x 1st Ave-16th Ave rectangle,
broadway_plan_boundary_official.geojson) as an overlay. Coordinates come from the City VanMap rezoning feed
(matched by Reference URL, then by normalized address); any row the feed lacks is filled from
map_coords_override.json, and any still-unplaced row is printed as a warning. A TOGGLEABLE "Zoning (by lot)"
overlay (off by default) colours every CITY PARCEL (broadway_parcels.geojson - ~6,700 lots from the City
open-data "Property parcel polygons" set, each spatially joined to its zoning district; canvas-rendered for
speed) by use/density; click a lot for its district code + description. A base-layer switch offers a light
map or Esri satellite (with street labels). The HTML template lives in map_template.html.
Self-contained single HTML file (tiles/Leaflet via CDN).

  python make_map.py
"""
import os, glob, json, tempfile, datetime
from openpyxl import load_workbook
import discover, dedupe

HERE = os.path.dirname(os.path.abspath(__file__))
COLORS = {'Approved': '#ef7d22', 'Under review': '#4a78c2', 'Withdrawn': '#8a949f'}  # by approval lifecycle
NEW_STATUSES = {'New', 'Approved'}
UNIT_FIELDS = ['Total Strata Residential Units', 'Total Market Rental Units', 'Total Non-Market Rental Units',
               'Total Supportive Housing Units', 'Total Seniors Housing Units']


def latest_xlsx():
    cands = [f for f in glob.glob(os.path.join(HERE, 'Broadway_Claude_*.xlsx'))
             if 'BACKUP' not in f and 'BEFORE' not in f]
    if not cands:
        raise SystemExit('no Broadway_Claude_*.xlsx found')
    return max(cands, key=os.path.getmtime)


def fdate(v):
    return v.strftime('%Y-%m-%d') if isinstance(v, (datetime.datetime, datetime.date)) else None


def hasdate(v):
    return isinstance(v, (datetime.datetime, datetime.date)) or (isinstance(v, (int, float)) and v > 40000)


def num(v):
    if isinstance(v, (int, float)):
        return int(v) if float(v).is_integer() else round(v, 2)
    return None


def _asdate(x):
    if isinstance(x, datetime.datetime):
        return x.date()
    return x if isinstance(x, datetime.date) else None


def _stall_days(rzapp, rzappr, dpapp):
    """Same logic as the sheet's Stall formula, computed at build time (the cached
    formula value is often absent because openpyxl writes formulas without it)."""
    today = datetime.date.today()
    ap, dp, rz = _asdate(rzappr), _asdate(dpapp), _asdate(rzapp)
    if ap:
        return (dp - ap).days if dp else (today - ap).days
    if rz:
        return (today - rz).days
    return None


def build_points():
    src = latest_xlsx()
    tmp = os.path.join(tempfile.gettempdir(), 'bpt_map.xlsx')
    dedupe._robust_copy(src, tmp)
    ws = load_workbook(tmp, data_only=True).active
    hdr = [c.value for c in ws[1]]; ci = {h: i for i, h in enumerate(hdr)}
    def g(vals, name):
        i = ci.get(name); return vals[i] if i is not None else None

    allpm = discover.parse_kml(discover.fetch_kml())
    by_addr = {}; by_url = {}
    for a in allpm:
        by_addr.setdefault(dedupe.norm(a['address']), a)
        if a.get('url'):
            by_url[a['url'].rstrip('/').lower()] = a

    # manual coordinate overrides for apps the City VanMap feed lacks (address -> [lat, lon])
    ovr_path = os.path.join(HERE, 'map_coords_override.json')
    override = {}
    if os.path.exists(ovr_path):
        override = {dedupe.norm(k): v for k, v in json.load(open(ovr_path)).items()
                    if not k.startswith('_')}

    pts = []; unplaced = []; resolved = {}
    for r in range(2, ws.max_row + 1):
        vals = [c.value for c in ws[r]]
        addr = g(vals, 'Address')
        if not addr:
            continue
        ref = str(g(vals, 'Reference') or '')
        a = by_url.get(ref.rstrip('/').lower()) or by_addr.get(dedupe.norm(addr))
        if a:
            lat, lon = a['lat'], a['lon']
            resolved[addr] = (lat, lon)        # remember it, so the pin survives leaving the feed
        elif dedupe.norm(addr) in override:
            lat, lon = override[dedupe.norm(addr)]
        else:
            unplaced.append((r, addr))     # no City pin and no manual override -> not on map
            continue
        units = sum(int(g(vals, f)) for f in UNIT_FIELDS if num(g(vals, f)))
        status = g(vals, 'Status') or 'Existing'
        stall = _stall_days(g(vals, 'Rezoning Application'), g(vals, 'Rezoning Approval'), g(vals, 'DP Application'))
        pts.append({
            'addr': addr, 'lat': lat, 'lon': lon, 'status': status,
            'approved': bool(hasdate(g(vals, 'Rezoning Approval'))),
            'withdrawn': status == 'Withdrawn',
            'isnew': status in NEW_STATUSES,
            'review': status == 'Needs Review',
            'notes': g(vals, 'Review_Notes') or None,
            'area': g(vals, 'Area'), 'czone': g(vals, 'Current Zoning'), 'pzone': g(vals, 'Proposed Zoning'),
            'asset': g(vals, 'Asset Class'), 'dev': g(vals, 'Developer'), 'arch': g(vals, 'Architect'),
            'rzapp': fdate(g(vals, 'Rezoning Application')),
            'referral': fdate(g(vals, 'Referral to Public Hearing')),
            'ph': fdate(g(vals, 'Public Hearing')),
            'rzappr': fdate(g(vals, 'Rezoning Approval')),
            'dpapp': fdate(g(vals, 'DP Application')), 'stall': stall,
            'site': num(g(vals, 'Site Area (sf)')), 'fsr': num(g(vals, 'FSR')),
            'storeys': num(g(vals, 'Height (Storeys)')), 'units': units or None,
            'ref': ref or None,
        })
    # AUTO-CACHE: persist every coordinate resolved from the live feed. The VanMap feed only carries
    # ACTIVE applications, so once a project is approved/enacted the City drops it and its pin would
    # otherwise vanish from the map even though the tracker still lists it. Caching on first sight makes
    # pins permanent. Never overwrites an existing (possibly hand-corrected) entry or a "_" comment key.
    raw = json.load(open(ovr_path)) if os.path.exists(ovr_path) else {}
    have = {dedupe.norm(k) for k in raw if not k.startswith('_')}
    added = 0
    for addr, (lat, lon) in resolved.items():
        if dedupe.norm(addr) not in have:
            raw[addr] = [round(lat, 7), round(lon, 7)]; have.add(dedupe.norm(addr)); added += 1
    if added:
        json.dump(raw, open(ovr_path, 'w'), indent=2, sort_keys=True)
        print(f"  [cache] stored {added} new coordinate(s) in map_coords_override.json")

    if unplaced:
        print(f"  [!] {len(unplaced)} row(s) NOT on map (no City pin + no override) - "
              f"add to map_coords_override.json:")
        for r, addr in unplaced:
            print(f"      row {r}: {addr}")
    return pts, os.path.basename(src)


TEMPLATE = open(os.path.join(HERE, 'map_template.html'), encoding='utf-8').read()


def main():
    pts, src = build_points()
    counts = {'Approved': sum(1 for p in pts if p['approved'] and not p['withdrawn']),
              'Under review': sum(1 for p in pts if not p['approved'] and not p['withdrawn']),
              'Withdrawn': sum(1 for p in pts if p['withdrawn'])}
    boundary = json.load(open(os.path.join(HERE, 'broadway_plan_boundary_official.geojson')))
    zpath = os.path.join(HERE, 'broadway_parcels.geojson')   # per-lot zoning (canvas-rendered)
    zoning = open(zpath, encoding='utf-8').read() if os.path.exists(zpath) else '{"type":"FeatureCollection","features":[]}'
    html = (TEMPLATE.replace('__PTS__', json.dumps(pts))
                    .replace('__BOUNDARY__', json.dumps(boundary))
                    .replace('__ZONING__', zoning)
                    .replace('__COLORS__', json.dumps(COLORS))
                    .replace('__COUNTS__', json.dumps(counts))
                    .replace('__N__', str(len(pts))))
    out = os.path.join(HERE, 'Broadway_Map.html')          # local preview (git-ignored)
    open(out, 'w', encoding='utf-8').write(html)
    # index.html at the repo root IS the GitHub Pages site — commit + push it to publish
    site = os.path.join(HERE, 'index.html')
    open(site, 'w', encoding='utf-8').write(html)
    print(f"WROTE {out}  ({len(pts)} points from {src}; approved {counts['Approved']}, "
          f"under review {counts['Under review']}, withdrawn {counts['Withdrawn']})")
    print(f"WROTE {site}  (commit + push this repo to update GitHub Pages)")


if __name__ == '__main__':
    main()
