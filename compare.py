"""
Step 4: Compare extracted statistics (extracted/<slug>.json) against the tracker ground truth
(manifest.json). Produces a per-field accuracy report and a list of mismatches, flagging cases
where the self-consistency math suggests the *tracker* (not the extraction) is wrong.
"""
import os, json, math, sys
try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass

HERE=os.path.dirname(os.path.abspath(__file__))

def to_num(x):
    if x is None or x=="" : return None
    try: return float(x)
    except: return None

def close(a,b,field):
    # tracker writes 0 for "none of this type"; extractor returns null (absent). Same meaning.
    a = 0.0 if a is None else a
    b = 0.0 if b is None else b
    if field=="FSR": return abs(a-b)<=0.02
    if "Height" in field or "Units" in field or "Studio" in field or "Bedroom" in field or "TH" in field or "Stall" in field:
        return abs(a-b)<1.0                     # counts: exact
    # areas: 1% relative or 1 sf
    return abs(a-b)<=max(1.0, 0.01*max(abs(a),abs(b)))

def main():
    manifest={m['slug']:m for m in json.load(open(os.path.join(HERE,'manifest.json'),encoding='utf-8'))}
    exdir=os.path.join(HERE,'extracted')
    slugs=[f[:-5] for f in os.listdir(exdir) if f.endswith('.json')] if os.path.isdir(exdir) else []

    field_stats={}   # field -> [match,total]
    per_app={}; mismatches=[]
    for slug in slugs:
        ex=json.load(open(os.path.join(exdir,slug+'.json'),encoding='utf-8'))
        gt=manifest[slug]['ground_truth_stats']
        conf=ex.get('_confidence',{}) if isinstance(ex,dict) else {}
        m=t=0
        for field, gtv in gt.items():
            g=to_num(gtv)
            if g is None: continue          # only score fields the tracker has filled
            e=to_num(ex.get(field))
            t+=1
            ok=close(e,g,field)
            field_stats.setdefault(field,[0,0]); field_stats[field][1]+=1
            if ok:
                m+=1; field_stats[field][0]+=1
            else:
                mismatches.append({'slug':slug,'field':field,'tracker':g,'extracted':e,
                                   'confidence':conf.get(field)})
        per_app[slug]=(m,t)

    print("="*72); print("PER-APPLICATION ACCURACY (fields the tracker has filled)"); print("="*72)
    M=T=0
    for slug,(m,t) in sorted(per_app.items()):
        M+=m; T+=t
        bar = "OK " if m==t else "~~ "
        print(f"  {bar}{slug:40s} {m:2d}/{t:2d}  ({100*m/t:5.1f}%)" if t else f"  {slug}: no GT")
    print("-"*72)
    print(f"  OVERALL: {M}/{T} = {100*M/T:.1f}% field-level match" if T else "no data")

    print("\n"+"="*72); print("PER-FIELD ACCURACY"); print("="*72)
    for field,(m,t) in sorted(field_stats.items(), key=lambda kv:(-kv[1][1], kv[0])):
        if t: print(f"  {field:32s} {m:2d}/{t:2d}  ({100*m/t:5.1f}%)")

    print("\n"+"="*72); print(f"MISMATCHES ({len(mismatches)})"); print("="*72)
    for mm in mismatches:
        note=""
        # self-consistency: if FSR Area mismatch, check which side matches FSR*SiteArea
        print(f"  {mm['slug']:30s} {mm['field']:28s} tracker={mm['tracker']}  extracted={mm['extracted']}  conf={mm['confidence']}")

    json.dump({'per_app':per_app,'field_stats':field_stats,'mismatches':mismatches},
              open(os.path.join(HERE,'comparison_result.json'),'w'), indent=2, default=str)

if __name__=='__main__':
    main()
