"""
Parse the raw `claude -p` envelopes in extracted_raw/ into extracted/<slug>.json keyed by the
tracker's column names (so compare.py can diff against ground truth).
"""
import os, json, re

HERE=os.path.dirname(os.path.abspath(__file__))
RAW=os.path.join(HERE,'extracted_raw'); OUT=os.path.join(HERE,'extracted'); os.makedirs(OUT,exist_ok=True)

KEYMAP={
 'area':'Area',
 'current_zoning':'Current Zoning','proposed_zoning':'Proposed Zoning','architect':'Architect',
 'developer':'Developer','asset_class':'Asset Class',
 'site_area_sf':'Site Area (sf)','total_gfa_sf':'Total GFA (sf)','fsr':'FSR','fsr_area_sf':'FSR Area (sf)',
 'height_storeys':'Height (Storeys)','total_market_rental':'Total Market Rental Units',
 'market_studio':'Market Rental Studios','market_1br':'Market Rental 1 Bedroom','market_2br':'Market Rental 2 Bedroom',
 'market_3br':'Market Rental 3 Bedroom','market_4br':'Market Rental 4 Bedroom','market_th':'Market Rental TH',
 'total_non_market':'Total Non-Market Rental Units','nonmarket_studio':'Non-Market Rental Studio',
 'nonmarket_1br':'Non-Market Rental 1 Bedroom','nonmarket_2br':'Non-Market Rental 2 Bedroom',
 'nonmarket_3br':'Non-Market Rental 3 Bedroom','nonmarket_4br':'Non-Market Rental 4 Bedroom',
 'total_supportive':'Total Supportive Housing Units','total_strata':'Total Strata Residential Units',
 'strata_studio':'Strata Studio','strata_1br':'Strata 1 Bedroom','strata_2br':'Strata 2 Bedroom',
 'strata_3br':'Strata 3 Bedroom','strata_th':'Strata TH','total_seniors':'Total Seniors Housing Units',
 'total_live_work':'Total Live-Work Units','total_hotel':'Total Hotel Units',
 'total_commercial_area':'Total Commercial Area','grocery_area':'Grocery Store Area','childcare_area':'Childcare Area',
 'retail_area':'Retail Commercial Area','office_area':'Total Office Area','parking_stalls':'Parking Stalls','bike_stalls':'Bike Stalls'}

# --- Fix 1: zoning-code validation (snap OCR misreads to the Vancouver code set) ---
VANCOUVER_ZONE_PREFIXES = ('RS','RT','RM','RA','FM','FC','CD','C','DD','HA','IC','I','M','MC','FCCDD','DEOD','RR')
ZONE_OCR_FIX = {'3M':'RM','RNI':'RM','RIVI':'RM','RIN':'RM','I2M':'RM','RIM':'RM'}  # leading OCR slips
def normalize_zoning(z):
    if not z: return z
    s = str(z).upper().strip()
    for bad, good in ZONE_OCR_FIX.items():        # fix a known leading misread, e.g. "3M-3" -> "RM-3"
        if s.startswith(bad): s = good + s[len(bad):]; break
    if '(' in s and 'DISTRICT' in s: return s     # already a full district name -> keep
    code = re.split(r'[ /]', s)[0]                 # take the bare code token (e.g. "C-2 / CD-1" -> "C-2")
    if code.startswith('CD'):                t = 'Comprehensive Development'   # expand to tracker form
    elif code.startswith('C'):               t = 'Commercial'                  # "<code> (<type>) District"
    elif code[:1] == 'R' or code.startswith('FM'): t = 'Residential'
    elif code[:1] in ('I', 'M'):             t = 'Industrial'
    elif code.startswith('HA'):              t = 'Historic Area'
    else: return s                            # unknown prefix -> leave the raw code
    return f'{code} ({t}) District'

# --- Fix 3: architect spacing normalization (e.g. stylized "Studioone" -> "Studio One") ---
ARCHITECT_FIX = {'studioone': 'Studio One'}
def normalize_architect(a):
    if not a: return a
    s = str(a).strip()
    for bad, good in ARCHITECT_FIX.items():
        s = re.sub(bad, good, s, flags=re.I)
    return s

def inner_json(envelope_text):
    env=json.loads(envelope_text)
    res=env.get('result', env if isinstance(env,dict) else '')
    if isinstance(res,dict): return res
    s=str(res).strip()
    s=re.sub(r'^```(json)?','',s).strip(); s=re.sub(r'```$','',s).strip()
    m=re.search(r'\{.*\}', s, re.S)
    return json.loads(m.group(0)) if m else {}

ok=bad=0
for fn in sorted(os.listdir(RAW)):
    if not fn.endswith('.json'): continue
    slug=fn[:-5]
    try:
        data=inner_json(open(os.path.join(RAW,fn),encoding='utf-8').read())
    except Exception as e:
        print("PARSE FAIL", slug, type(e).__name__, str(e)[:60]); bad+=1; continue
    mapped={KEYMAP[k]:v for k,v in data.items() if k in KEYMAP}
    for zc in ('Current Zoning','Proposed Zoning'):       # Fix 1
        if mapped.get(zc): mapped[zc]=normalize_zoning(mapped[zc])
    if mapped.get('Architect'): mapped['Architect']=normalize_architect(mapped['Architect'])   # Fix 3
    mapped['_flags']=data.get('_flags'); mapped['_notes']=data.get('_notes')
    json.dump(mapped, open(os.path.join(OUT,slug+'.json'),'w'), indent=2)
    ok+=1
print(f"parsed {ok} ok, {bad} failed -> extracted/")
