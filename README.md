# Broadway Plan Tracker

Automates keeping a tracker of City of Vancouver **Broadway Plan** rezoning applications up to date, and
publishes an interactive map of them. It discovers applications, downloads each one's statistics booklet,
extracts the numbers, and — on every later run — pulls in new projects, advancing milestone dates, and
confirmed Council approvals, then regenerates a shareable Leaflet map.

The manual workflow this replaces: go to shapeyourcity.ca, filter the map to the Broadway Plan area, open each
rezoning application, read its Key Dates + the Project Statistics PDF, and type ~68 columns per app into a
spreadsheet.

> **What's automated vs. not.** Discovery, booklet download/slicing, **date changes, and confirmed Council
> outcomes (approvals / referred-back) are fully automated** — one command. Extracting the ~40 statistics
> fields from a *new* booklet's PDF is the one semi-manual step: booklet layouts vary per architect, so a
> person (or an LLM agent) reads the sliced PDF and fills the row, guided by an auto-generated instruction
> file. Most refreshes have no new booklet and are 100% automatic.

---

## What you provide (not in this repo)

This repo is the **code**. Your data stays local and is git-ignored:

1. **A ground-truth tracker** `Broadway Plan Tracker.xlsb` — the 68-column master sheet (sheet name `Data`).
   The pipeline reads it (never writes it) to know which applications are already tracked. Point at it with
   the `BROADWAY_TRACKER` environment variable.
2. **A working sheet** `Broadway_Claude_<date>.xlsx` — the reviewable output the pipeline appends to and the
   map is built from. Seed it once with `refresh_existing.py` (below).

Neither file is committed; provide your own.

---

## Setup

```bash
python -m venv .venv && . .venv/Scripts/activate      # (Git Bash on Windows; use bin/activate on macOS/Linux)
pip install -r requirements.txt
playwright install chrome                              # real Chrome — needed to fetch Cloudflare-protected booklets
export BROADWAY_TRACKER="/path/to/Broadway Plan Tracker.xlsb"
```

Requirements: **Python 3.11+**, **Google Chrome** (the City's booklet host is behind Cloudflare, which only a
real headful Chrome gets past), and the tracker `.xlsb`.

---

## Usage

### 1. Seed the working sheet (first time only)

```bash
python refresh_existing.py
```

Re-scrapes every existing tracker row's page, fills missing milestone dates, and writes
`Broadway_Claude_<today>.xlsx` (Stall formula, hyperlinks, column widths). This is your working sheet. **Do
not re-run it later** — it rebuilds from the `.xlsb` and would discard rows you've since added.

### 2. Refresh (run this any time)

```bash
bash run_prep.sh
```

Five steps:

1. **classify** — discover every rezoning in the Broadway Plan area (VanMap KML → polygon filter), dedupe
   against the `.xlsb` **and** the working sheet, and classify each as `new` / `revised-stats` /
   `dates-update` / `already-extracted` / `unchanged` / `excluded` / `gone`. It also stamps each app with any
   confirmed Council approval / referred-back status read from the page.
2. **download + slice** booklets for `new` / `revised` apps (headful Chrome fetch → PDF stats pages sliced out).
3. **referral reports** — for approved apps whose booklet the City has removed, fetch the Council referral
   report and slice its Development-Statistics appendix.
4. **finalize** — write `workorder.json`, `tracker_reference.csv`, and `CLAUDE_CODE_INSTRUCTIONS.md`.
5. **apply outcomes** — auto-write confirmed Council approvals ("This application was approved by Council
   on ⟨date⟩") and referred-back flags into the working sheet (fill-only, never overwrites, backs up first).

If there are **no** `new`/`revised` apps, you're done — the refresh has already updated dates and outcomes.

### 3. Extract new booklets (only when step 2 downloaded one)

Open `CLAUDE_CODE_INSTRUCTIONS.md` (auto-generated) — it lists each new app, its sliced PDF, and the exact
field rules from `broadway_extraction_skill.md`. Read each PDF, extract the stats, and append the row to the
working sheet. This is designed to be run by an interactive **Claude Code** session (which can view the PDF
pages), but any method that fills the row per the skill works.

### 4. Update the map

```bash
python make_map.py                                    # writes index.html at the repo root
git add index.html && git commit -m "update map" && git push
```

`make_map.py` builds a self-contained Leaflet map from the working sheet — markers coloured by approval
status, a search box, per-app popups with a link to the rezoning page, and a toggleable city-zoning overlay.
Coordinates come from the VanMap feed and are cached (`map_coords_override.json`) so a pin survives after the
City drops the project from its active feed. See **Map hosting** below.

---

## How the incremental logic works

- **Never re-processes what's already tracked.** `classify` dedupes discovered apps against both the `.xlsb`
  and the latest `Broadway_Claude_*.xlsx`, so only genuinely-new applications surface as `new`.
- **Date changes are judged against the working sheet**, not the stale `.xlsb`, so a current sheet reports 0
  changes instead of phantom flags.
- **Confirmed approvals are read from the page blurb, not just Key Dates.** A rezoning's approval usually
  appears only in "This application was approved by Council on ⟨date⟩" — `prep.council_approval()` extracts
  that (it requires "was approved", so it never fires on a *scheduled* future council date), and
  `apply_outcomes.py` writes it in.

## Map hosting (GitHub Pages)

The published map is `index.html` at the repo root, served by **GitHub Pages** from this repo's default
branch. Enable it once (repo Settings → Pages → deploy from `main`, `/root`); after that every
`python make_map.py` + `git push` updates the live page. The code and the published map live in the one repo.

## File map

| File | Role |
|---|---|
| `run_prep.sh` | the refresh — orchestrates the 5 steps |
| `prep.py` | classify (discovery + dedupe + outcome detection) and finalize; `council_approval()` |
| `apply_outcomes.py` | auto-apply confirmed Council approvals / referred-back to the working sheet |
| `discover.py` / `dedupe.py` | VanMap KML discovery; match against the tracker (`BROADWAY_TRACKER`) |
| `download_and_slice.py` / `slice_lib.py` | headful-Chrome booklet download; PDF stats-page slicing |
| `download_referrals.py` / `referral.py` | Council referral reports for approved apps |
| `select_and_scrape.py` | shapeyourcity page scraping (key dates, statistics link, page status) |
| `refresh_existing.py` | seed / refresh the working sheet from the `.xlsb` |
| `write_tracker.py` | tracker column order + the Stall formula |
| `make_map.py` / `map_template.html` | build the interactive Leaflet map |
| `broadway_extraction_skill.md` | the extraction spec (field-by-field rules) |
| `CLAUDE.md` | in-depth architecture / conventions doc |
| `*.geojson` | Broadway Plan boundary + city parcels/zoning for the map |

`phase_b.py`, `build_output.py`, `run_phase_b.sh`, `extract_stats.py`, `parse_extracted.py`, `compare*.py` are
an older fully-automated pathway kept for reference; the `run_prep.sh` flow above supersedes it.

## Caveats

- **Cloudflare:** booklet hosts (`rezoning.vancouver.ca`, `council.vancouver.ca`) block plain HTTP; downloads
  use real headful Chrome (`playwright install chrome`). Council PDFs also need a `Referer` header (handled).
- **Extraction is not fully automatic** — a new booklet's stats are read by a person/agent (see step 3).
- **Data is local.** The `.xlsb`, the working sheet, `booklets_cache/`, and `slices/` are git-ignored.
- Built and used on Windows with Git Bash; paths and the Chrome channel assume that but aren't Windows-only.
