"""All-columns validation: extracted (new schema) vs tracker, across the validation apps."""
import os, re, json, sys, dedupe
from pyxlsb import open_workbook
from collections import defaultdict
def p(s): sys.stdout.buffer.write((str(s)+chr(10)).encode('utf-8','replace'))

APPS = {'401-kingsway':'401 Kingsway','421-kingsway':'421 Kingsway','1065-w-12-ave':'1065 W 12th Ave and 2772 Spruce St',
        '1088-w-12-ave':'1088 W 12th Ave','2538-birch':'2538 Birch Street'}

# columns we do NOT validate from booklet extraction (manual / computed / id / page-sourced dates)
NOT_EXTRACTABLE = {'Plan','Address','Developer Tier','Reference','Stall',
 'Rezoning Application','UDP','Referral to Public Hearing','Public Hearing','Rezoning Approval',
 'DP Application','Prior-to Letter','DP Issued','Demo Permit Application','Demo Permit Issued'}
TEXT_COLS = {'Area','Current Zoning','Proposed Zoning','Architect','Developer','Asset Class'}

def num(x):
    try: return float(x)
    except: return None
def close(col, tv, ev):
    if col in TEXT_COLS:
        a=str(tv or '').lower().strip(); b=str(ev or '').lower().strip()
        if not a and not b: return True
        if not a or not b: return False
        return a in b or b in a or a.split()[0]==b.split()[0]
    a,b=num(tv),num(ev)
    a=0.0 if a is None else a; b=0.0 if b is None else b   # 0 == null
    if col=='FSR': return abs(a-b)<=0.05
    if any(w in col for w in ('Units','Studio','Bedroom','TH','Stall','Storey')): return abs(a-b)<1
    return abs(a-b)<=max(1.0,0.01*max(abs(a),abs(b)))

dedupe._robust_copy(dedupe.TRACKER, os.path.join(os.environ['TEMP'],'allcol.xlsb'))
with open_workbook(os.path.join(os.environ['TEMP'],'allcol.xlsb')) as wb:
    with wb.get_sheet('Data') as ws: rows=[[c.v for c in r] for r in ws.rows()]
hdr=[h for h in rows[0] if h]
def trow(addr):
    for r in rows[1:]:
        if r[3]==addr: return dict(zip(rows[0],r))
    return None

STALE={('1088 W 12th Ave',):'revised scheme', ('401 Kingsway',):'strata-vs-market tenure'}
colstat=defaultdict(lambda:[0,0]); diffs=[]; per_app={}
for slug,addr in APPS.items():
    exf=f'extracted/{slug}.json'
    if not os.path.exists(exf): continue
    ex={k:v for k,v in json.load(open(exf)).items() if not k.startswith('_')}
    t=trow(addr)
    if not t: p('NO TRACKER ROW for '+addr); continue
    m=tot=0
    for col in hdr:
        if col in NOT_EXTRACTABLE: continue
        tv=t.get(col)
        if tv in (None,''): continue          # only score where tracker has a value
        tot+=1; colstat[col][1]+=1
        if close(col, tv, ex.get(col)):
            m+=1; colstat[col][0]+=1
        else:
            diffs.append((slug,col,tv,ex.get(col)))
    per_app[slug]=(m,tot)

p('='*64); p('PER-APP extractable-column accuracy'); p('='*64)
M=T=0
for slug,(m,t) in per_app.items():
    M+=m; T+=t; p(f'  {slug:16s} {m:2d}/{t:2d}  ({100*m/t:5.1f}%)')
p('-'*64); p(f'  OVERALL extractable-column match: {M}/{T} = {100*M/T:.1f}%')
p(''); p('='*64); p('PER-COLUMN (match/total across apps) — only <100% shown'); p('='*64)
for col,(m,t) in sorted(colstat.items()):
    if m<t: p(f'  {col:32s} {m}/{t}')
p(''); p('='*64); p(f'REMAINING DIFFS ({len(diffs)})'); p('='*64)
for slug,col,tv,ev in diffs:
    note=' [likely tracker-stale]' if (slug.startswith('1088') or (slug.startswith('401') and 'Strata' in col or 'Market' in col)) else ''
    p(f'  {slug:14s} {col:28s} tracker={str(tv)[:18]:18s} extracted={str(ev)[:18]}{note}')
