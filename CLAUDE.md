# Broadway Plan Tracker — automation project

Automates filling **`../Broadway Plan Tracker.xlsb`** (a 68-column Excel tracker of City of Vancouver
Broadway Plan rezoning applications). The manual workflow this replaces: go to shapeyourcity.ca/rezoning,
filter the map to the Broadway Plan area, open each rezoning app, read its "Key Dates" + the "Project
Statistics" booklet PDF, and type ~68 columns per app into the tracker.

**Pipeline:** discover Broadway apps → download each app's booklet → slice to the stats + directory pages →
extract ~40 stats + identity + key dates → write a NEW review `.xlsx` (the original `.xlsb` is NEVER touched).

## Golden rules

1. **NEVER modify `../Broadway Plan Tracker.xlsb`.** It is read-only (via `pyxlsb`) and usually locked by
   Excel/OneDrive — always read off a temp copy (`dedupe._robust_copy`). All output goes to a separate
   `Broadway_Claude_<date>.xlsx`. The user pastes verified rows into the live tracker themselves.
2. **Incremental — never re-process existing projects.** Discovery classifies each app against the tracker
   and only downloads/extracts booklets for apps that are NEW or whose stats were REVISED. (HARD requirement.)
3. **Extraction follows `broadway_extraction_skill.md` (v2) exactly.** It is the single source of truth for
   field rules. Don't improvise the schema.

## Two pathways (both additive; the original automated one still works)

### A. Deterministic prep + Claude Code extraction (PREFERRED, built 2026-06-08)
Download is fully deterministic; the *extraction* is done by a Claude Code session reading the sliced PDFs
one at a time (NOT headless `claude -p`) — so dense single-sheet booklets (e.g. 2000 W 12th) can be
zoomed/re-read, which headless extraction can't do.

```
bash run_prep.sh            # classify → booklets → referral reports (approved) → finalize work order
python refresh_existing.py  # refresh the ~90 EXISTING rows' dates into Broadway_Claude_<date>.xlsx
# then: a Claude Code session follows CLAUDE_CODE_INSTRUCTIONS.md to APPEND new/revised rows to that sheet
```

- `run_prep.sh` → `prep.py classify` (discover via VanMap KML + Broadway polygon; classify each app as
  **new / revised-stats / dates-update / unchanged / excluded(cancelled-withdrawn) / gone(404)** using
  `prep_state.json` as the revision baseline) → `download_and_slice.py` (booklets for new+revised) →
  `download_referrals.py` (Council referral reports for APPROVED apps whose booklet was removed) →
  `prep.py finalize` → `apply_outcomes.py` (auto-apply confirmed Council outcomes — see below).
- **Confirmed-outcome auto-apply (`apply_outcomes.py`, step 5/5 of run_prep.sh).** A rezoning's approval
  usually appears ONLY in the page blurb "This application was approved by Council on <date>", NOT as a
  labelled Key Date — so classify's key-date diff never sees it (this bit us three refreshes running).
  `prep.council_approval()` extracts that confirmed date (requires "was approved", so it never matches a
  scheduled "Council meeting <future date>" or "will be considered"); classify stamps every scraped app with
  `page_approval` + `page_referred_back`; `apply_outcomes.py` writes them to the working sheet — fills a BLANK
  Rezoning Approval + Status=Updated + note, flags a DIFFERING date or "referred back to staff" as Needs
  Review. Fill-only / never overwrites / backs up first / idempotent. It does NOT push the map — regenerate +
  push after.
- Emits: `workorder.json` (per app: slug, address, url, classification, `slice` path, **`stats_source`**
  = booklet|referral_report|null, `lifecycle`, `scraped_key_dates`, `existing_row`), `tracker_reference.csv`
  (full tracker — column order + existing-row conventions), `CLAUDE_CODE_INSTRUCTIONS.md` (the kickoff
  prompt, which now branches on `stats_source` and tells the session to highlight approved rows orange),
  `slices/` (the stats PDFs: `<slug>__stats.pdf` = booklet, `<slug>__referral.pdf` = referral appendix).
- `refresh_existing.py` re-scrapes every existing row's Reference URL and FILLS missing milestone dates
  (e.g. Rezoning Approval once approved — never overwrites) → writes `Broadway_Claude_<date>.xlsx` with all
  ~90 existing rows (Status = Existing/Updated/Needs Review), correct column widths, `Stall` number-format.
  Run this FIRST so the extraction session has a template + sheet to append to.
- **Incremental top-up (re-running later):** just re-run `bash run_prep.sh` — do NOT re-run
  `refresh_existing.py` (it rebuilds from the 91-row `.xlsb` and would wipe the rows already extracted into
  the working sheet). `prep.classify` dedupes against BOTH the `.xlsb` AND the latest `Broadway_Claude_*.xlsx`
  working sheet (`load_processed()`), so already-extracted apps are tagged `already-extracted` and only
  genuinely-new ones surface as `new`. Archived Wayback links (`archive-it.org` / slug `index.htm`) are
  auto-`excluded`. `finalize` points `CLAUDE_CODE_INSTRUCTIONS.md` at the ACTUAL latest working sheet (not
  today's date). `dates-update` apps are overlaid IN PLACE on their existing row; only `new`/`revised` are
  appended (deduped). **`dates-update` is judged against the WORKING SHEET's dates** (`load_sheet_dates()`,
  matched by Reference URL then address), NOT the stale `.xlsb` — so a current sheet yields 0 dates-update
  instead of phantom flags. Key-date labels are mapped by `map_date_label()`: "Referred to Council meeting"
  → Referral (NOT approval), "Revised application" → ignored (keep original "Application received" date).
- **Map:** `python make_map.py` builds the interactive Leaflet map from the latest `Broadway_Claude_*.xlsx`
  (coords from the VanMap feed; markers coloured by APPROVAL — orange = has a Council approval date, blue =
  under review; search box + clickable rezoning link per popup). It writes to **`deploy/index.html`**, which
  is a **git repo deploying to GitHub Pages** (`akhan2106/broadway-map`, `main` branch →
  https://akhan2106.github.io/broadway-map/). To publish updates: regenerate, then `git -C deploy add
  index.html && git -C deploy commit && git -C deploy push origin HEAD`.

### B. Fully automated (older; headless extraction)
```
bash run_phase_b.sh         # discover NEW Broadway apps → download/slice → claude -p extract → write xlsx
```
`discover.py` → `dedupe.py` → `download_and_slice.py` → `run_extract*.sh` (`claude -p`) →
`parse_extracted.py` → `build_output.py` → `Broadway_New_Apps_<date>.xlsx`. Works, but headless `claude -p`
throttles under load and can't handle dense single sheets. Prefer pathway A for review-quality output.

## Output sheet conventions (`Broadway_Claude_<date>.xlsx`)

- Columns = the tracker's 68 columns (see `write_tracker.COLUMNS`) **in exact order**, then two extra:
  `Status`, `Review_Notes`. Existing rows are the template — match them (zoning full-names, Area codes, etc.).
- **Dates** are written as real dates; date columns are widened to 13 so they don't render as `####`.
- **`Reference`** cells are CLICKABLE HYPERLINKS: `cell.hyperlink = url` + `Font(color='0563C1',
  underline='single')`. Both generators (`refresh_existing.py`, `write_tracker.py`) do this, and the
  extraction session must do it for appended rows too.
- **`Stall`** (col P) is a LIVE formula using **date subtraction, NOT `DAYS()`** — `DAYS()` is a post-2007
  "future function" openpyxl writes without the `_xlfn.` prefix, so Excel shows `#NAME?`. Use plain `-`:
  ```
  =IF(N{r}>0,IF(O{r}>0,O{r}-N{r},TODAY()-N{r}),IF(J{r}>0,TODAY()-J{r},""))
  ```
  (date cols: Rezoning Application = J, Rezoning Approval = N, DP Application = O). Set the cell's number
  format to `0`. Never use `[bracketed]` structured references in a plain sheet — they also show `#NAME?`.
- **Status colours:** Existing = grey `F2F2F2`, Updated (dates refreshed) = green `E2EFDA`,
  New = light blue, Needs Review = yellow `FFF2CC`.
- **Conditional formatting** (carried over from the original tracker):
  1. `Stall > 250` → red fill `FFC7CE` / text `9C0006` on the Stall column.
  2. Duplicate `Address` values → red, on the Address column (`Rule(type='duplicateValues')`).
- The user adds an Excel Table ("Table1") over the data — preserve it; don't reorder/rebuild existing rows.
- **No summary block** (it was removed 2026-06-08 as not useful). Append new rows straight at the next empty
  row after the data; then extend Table1's ref + the two CF ranges (Stall `P`, Address `C`) to the new last
  row. Status colours: New = light blue, Approved = light orange FCE4D6, Needs Review = yellow. Caller dedupes
  addresses already in the sheet.
- Always keep a `_BACKUP.xlsx` copy before structural edits to the output sheet.

## Extraction spec essentials (full detail in `broadway_extraction_skill.md`, v2)

- **TENURE decides the unit-mix bucket** (most important rule): Strata/Ownership → `strata_*`; Secured Market
  Rental → `market_*` (+ below-market/inclusionary portion → `nonmarket_*`); Social/Supportive/SRO →
  `total_supportive`; Seniors → `total_seniors`. The "MARKET / BELOW-MARKET UNIT MIX" table titles are PRICE
  TIERS, not tenure (e.g. 401 Kingsway is Strata even though its table says "MARKET UNIT MIX").
- `asset_class` is **use-based** (separate axis): Mixed-Use / Rental / Hotel / Office / Commercial.
- `area` = Broadway Plan policy area name + code, e.g. `"Mount Pleasant Centre - Area C (MCEC)"`.
- Zoning: extract the bare CODE; it's expanded downstream to full district names (C→Commercial,
  CD→Comprehensive Development, R*/FM→Residential, I*/M*→Industrial) by `parse_extracted.normalize_zoning`.
- `fsr` / `fsr_area_sf` = the **GROSS FSR** (proposed). `total_commercial_area` = the **Commercial FSR area**
  (not gross/leasable; office & industrial are separate). `height_storeys` = storeys (not metres).
  `parking_stalls` / `bike_stalls` = total PROVIDED. `developer` = Project Directory OWNER row.

## Access mechanics (why this is non-trivial)

- **shapeyourcity.ca** (Granicus EngagementHQ) — plain server-rendered HTML, scrapable (`select_and_scrape`).
  The doc "Statistics" link 302-redirects to `rezoning.vancouver.ca/.../application-booklet.pdf#page=N`.
- **Cloudflare** guards `rezoning.vancouver.ca` — 403s urllib, headless Chromium, WebFetch, patchright.
  The only thing that works: a **real headful Chrome** (playwright/patchright `channel="chrome"`,
  `headless=False`, persistent context) navigates the page, then a same-origin in-page `fetch()` →
  base64 → bytes (in `download_and_slice.py`). Booklets are cached in `booklets_cache/` for free re-slicing.
- **Discovery feed:** VanMap KML `https://vanmapp1.vancouver.ca/googleKml/rezoning_applications.kml`
  (~383 placemarks; `<phoneNumber>` carries status `rezoning_*` under-review / `upcoming_*` / `approved_*`;
  each links straight to the shapeyourcity URL). Filtered to the Broadway Plan area by
  `broadway_boundary.geojson`. **`discover.py` keeps all three statuses** (`KEEP_STATUSES`) — `approved_` is
  NOT optional: the boundary holds **117** rezonings (75 approved + 42 under-review), and dropping approved
  (the old bug) cut it to 42 and hid ~15 approved Broadway apps that weren't in the tracker yet. Dedupe
  removes already-logged apps; `prep.classify` re-derives the true lifecycle from the live page, so the KML
  status is only a coarse pre-filter. **Boundary verified correct** (≈10 km², 117 in-polygon vs 91 tracker rows
  → 22 classified `new` as of 2026-06-08). The boundary is intentionally a hull of the **original ~90 tracker
  rows** (per the user: "based on what we already had"); their extent is lon [-123.157, -123.080],
  lat [49.257, 49.271] = Vine St→Clark Dr, ~1st Ave→16th Ave, which IS the official Broadway Plan footprint.
  Every app the hull excludes is genuinely out of scope — N of 1st (downtown/False Creek North), S of 16th
  (Cambie/Kingsway plans), E of Clark (Grandview-Woodland), or W of Vine (Kitsilano) — so no swap to an
  "official" polygon is needed (and the City doesn't publish one in its open-data catalog anyway).
- **Slicing** (`slice_lib.render_slice`, PyMuPDF): grab all "PROJECT STATISTICS"/"PROJECT STATS" titled pages
  + forward continuation pages (score ≥ 4, stop at FLOOR PLAN/ELEVATION) + 1 Project Directory page; render
  at capped resolution. Single dense sheets stay compact (don't pad with floor-plan pages). 133MB booklets
  are handled via `#page=N` anchor + fast PyMuPDF text scan (never `pypdf.extract_text` over all pages).

## Environment

- Python 3.14; pkgs: `pyxlsb, pandas, openpyxl, playwright(+chromium), patchright, pypdf, pymupdf(fitz),
  shapely`. `claude` CLI at `~/.local/bin/claude`.
- `claude -p` (headless) runs on the user's **subscription** (no Anthropic API key); each call is a full
  agent (~30–45k token overhead) → throttles under heavy batches (use `run_extract_batch.sh`, BATCH=5).
  `extract_stats.py` is an optional Anthropic-API backend (no throttle, needs `ANTHROPIC_API_KEY`).
- Windows + PowerShell shell (Bash also available). `.xlsb` reads must go through a robust temp copy.

## Edge cases to remember

- **Cancelled/withdrawn** apps → classified `excluded`, no row added.
- **Approved apps → booklet removed → use the Referral Report (BUILT).** After Council approval the City
  takes down the application booklet (`find_statistics_link` returns nothing → `NOURL`/`approved_no_booklet`).
  Final stats live in the **Council Referral Report** (`council.vancouver.ca/<date>/documents/<rr|r><N>.pdf`,
  linked on the page as "Referral report" or, on recent 2026 apps, just "Report"). `referral.py` +
  `download_referrals.py` find that link, download it (Cloudflare needs a `Referer: council.vancouver.ca`
  header + cookie jar + retry), and slice the **Development-Statistics appendix** (Appendix G "Public Benefits
  Summary" + Appendix H "Development Statistics": site area, FSR, height, floor area, land use, unit mix +
  tenure, architect, registered owner). Parking/bike are usually "as per By-law" → null. The extraction
  session marks these rows **Status=Approved + orange (FCE4D6)**. Of the 22 newly-found apps (2026-06-08):
  5 booklet + 11 referral-report = 16 extractable; 3 are early active apps with no documents posted yet
  (→ identity+dates row); 3 are **Wayback Machine** `index.htm` ghosts
  (`wayback.archive-it.org/.../rezoning.vancouver.ca/.../index.htm`, slug collides on `index.htm`) — these are
  pre-shapeyourcity/pre-Broadway-Plan and out of scope (the session SKIPs them).
- **Sparse rows** were a real complaint — always fill identity (Developer/Architect/Zoning); the Developer
  comes from the Project Directory page, so that page MUST be in the slice.
- `0` ≡ `null` when comparing against the tracker (don't inflate mismatches).
- **North Vancouver = separate sub-project, NOT built** (different municipality/portal/format). Out of scope.

## File map

| File | Role |
|---|---|
| `broadway_extraction_skill.md` | **v2 extraction spec** — read by every extraction (A and B) |
| `prep.py` | classify (vs tracker) + finalize (work order, ref csv, instructions) + `council_approval()` |
| `apply_outcomes.py` | auto-apply confirmed Council approvals / referred-back to the working sheet |
| `run_prep.sh` | orchestrates pathway A download |
| `refresh_existing.py` | refresh existing rows' dates → seed `Broadway_Claude_<date>.xlsx` |
| `CLAUDE_CODE_INSTRUCTIONS.md` | kickoff prompt for the extraction session (auto-generated by prep) |
| `download_and_slice.py` | Chrome in-page-fetch booklet download + slice |
| `referral.py` | find/download/slice the Council referral report (approved apps) |
| `download_referrals.py` | run referral.py over all approved-no-booklet apps → `<slug>__referral.pdf` |
| `slice_lib.py` | PyMuPDF page selection/rendering |
| `select_and_scrape.py` | shapeyourcity scrape: key dates, statistics link, page status |
| `discover.py` / `dedupe.py` | VanMap discovery + polygon filter + match-against-tracker |
| `parse_extracted.py` | snake→tracker keymap, zoning/architect normalization |
| `write_tracker.py` | `COLUMNS` (the 68), `stall_formula` (date-subtraction) |
| `make_map.py` | build `Broadway_Map.html` — interactive Leaflet map (coloured by approval, search, links) |
| `phase_b.py` / `run_phase_b.sh` / `build_output.py` | pathway B (automated) |
| `extract_stats.py` | optional Anthropic-API extraction backend |
| `compare_allcols.py` / `compare.py` | validate output vs the tracker |

Persistent state: `prep_state.json` (revision baseline), `state.json` (phase-b), `booklets_cache/`, `slices/`.
