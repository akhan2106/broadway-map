"""
Download + slice the Council REFERRAL REPORT for every APPROVED app that has no application booklet
(approved_no_booklet). Writes slices/<slug>__referral.pdf (the Development-Statistics appendix pages) and
annotates prep_pending.json with referral_url / referral_pages so finalize() picks them up. Run AFTER
run_prep.sh (which leaves those apps with a null booklet), BEFORE the extraction session.

  python download_referrals.py
"""
import os, json
import select_and_scrape as sc, referral

HERE = os.path.dirname(os.path.abspath(__file__))
PENDING = os.path.join(HERE, 'prep_pending.json')
SLICES = os.path.join(HERE, 'slices')


def needs_referral(r):
    """An approved app we should try the referral report for: approved lifecycle, to be added (new/revised),
    and no application-booklet slice already on disk."""
    if r.get('lifecycle') != 'approved':
        return False
    if r.get('classification') not in ('new', 'revised-stats'):
        return False
    return not os.path.exists(os.path.join(SLICES, f"{r['slug']}__stats.pdf"))


def main():
    os.makedirs(SLICES, exist_ok=True)
    pending = json.load(open(PENDING, encoding='utf-8'))
    todo = [r for r in pending if needs_referral(r)]
    print(f"{len(todo)} approved apps need a referral report")
    ok = nolink = err = 0
    for r in todo:
        slug = r['slug']
        try:
            page = sc.get(r['url'])
        except Exception as e:
            print(f"  {slug[:36]:36s} page-error {type(e).__name__}"); err += 1; continue
        url, label = referral.find_referral_link(page)
        if not url:
            print(f"  {slug[:36]:36s} NO referral/report link"); r['referral_url'] = None; nolink += 1; continue
        try:
            data = referral.download_referral(url)
            out = os.path.join(SLICES, f"{slug}__referral.pdf")
            res = referral.slice_referral(data, out)
            r['referral_url'] = url
            r['referral_pages'] = res['pages']
            r['referral_method'] = res['method']
            tag = 'OK ' if res['pages'] else 'EMPTY'
            print(f"  {tag} {slug[:36]:36s} p{res['pages']} [{res['method']}] {res['kb']}KB  {url.split('/')[-1]}")
            ok += 1 if res['pages'] else 0
        except Exception as e:
            print(f"  {slug[:36]:36s} dl/slice-error {type(e).__name__}: {e}"); r['referral_url'] = url; err += 1
    json.dump(pending, open(PENDING, 'w'), indent=2, default=str)
    print(f"\nDONE: {ok} referral slices written, {nolink} no-link, {err} errors. "
          f"Re-run `python prep.py finalize` to fold them into workorder.json.")


if __name__ == '__main__':
    main()
