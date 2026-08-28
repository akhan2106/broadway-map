"""
Phase (b) discovery: fetch the VanMap rezoning KML and parse rezoning applications.
We keep 'rezoning_' (under review), 'upcoming_' (public consultation) AND 'approved_' — approved
Broadway-area rezonings are real tracker entries (the tracker is a running log, not just in-flight
apps). Without 'approved_' the in-polygon count drops from 117 to 42 and ~15 approved Broadway apps
that aren't in the tracker yet would be missed. Dedupe (against the tracker) removes the ones already
logged; classify() sets the true lifecycle from the live page, so the KML status is only a coarse filter.
Each app: {id, address, status, lon, lat, url(shapeyourcity link)}.
"""
import re, html, urllib.request

KML_URL = "https://vanmapp1.vancouver.ca/googleKml/rezoning_applications.kml"
UA = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36'}

def fetch_kml(url=KML_URL, timeout=40):
    req = urllib.request.Request(url, headers=UA)
    return urllib.request.urlopen(req, timeout=timeout).read().decode('utf-8', 'ignore')

def parse_kml(kml):
    apps = []
    for pm in re.findall(r'<Placemark\b.*?</Placemark>', kml, re.S):
        coord = re.search(r'<coordinates>\s*([-\d.]+)\s*,\s*([-\d.]+)', pm)
        if not coord:
            continue
        def g(tag):
            m = re.search(rf'<{tag}>([^<]*)</{tag}>', pm)
            return m.group(1).strip() if m else ''
        idm = re.search(r'id="([^"]+)"', pm)
        desc = html.unescape(pm)
        link = re.search(r"href=['\"]?(https?://[^'\" >]+)", desc)
        apps.append({
            'id': idm.group(1) if idm else '',
            'address': html.unescape(g('name')),
            'status': g('phoneNumber'),
            'lon': float(coord.group(1)),
            'lat': float(coord.group(2)),
            'url': link.group(1) if link else '',
        })
    return apps

KEEP_STATUSES = ('rezoning_', 'upcoming_', 'approved_')

def discover():
    return [a for a in parse_kml(fetch_kml())
            if a['status'].startswith(KEEP_STATUSES)]

if __name__ == '__main__':
    a = discover()
    print(f"{len(a)} rezonings city-wide (under-review + upcoming + approved)")
    for x in a[:3]:
        print(' ', x)
