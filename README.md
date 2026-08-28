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

## Quick start — render the map (works right after cloning)

The current working sheet (`Broadway_Claude_2026-06-08.xlsx`) is **bundled** in this repo, so you can build
the map with no extra data:

```bash
pip install -r requirements.txt
python make_map.py            # reads the bundled sheet -> writes index.html (the map)
```

Open `index.html` in a browser. It needs only an internet connection (map tiles + the City's coordinate
feed) — **no `.xlsb` and no Chrome required**. The same map is published via GitHub Pages (see Map hosting).

## Refreshing the data

Both data files the refresh reads are **bundled** (snapshots as of this commit):

- `Broadway Plan Tracker.xlsb` — the 68-column ground-truth master (sheet `Data`) the pipeline reads (never
  writes) to know which applications are already tracked.
- `Broadway_Claude_2026-06-08.xlsx` — the working sheet the refresh appends to and the map is built from; new
  date / Council-outcome changes are written into it in place.

So a fresh clone can run the **full refresh** with only the environment set up (below) — **Google Chrome** and
an internet connection. Optionally set `BROADWAY_TRACKER` to point at your own `.xlsb` instead of the bundled one.

---

## Setup (for refreshing)

```bash
python -m venv .venv && . .venv/Scripts/activate      # (Git Bash on Windows; use bin/activate on macOS/Linux)
pip install -r requirements.txt
playwright install chrome                              # real Chrome — Cloudflare-protected booklet downloads
# optional: export BROADWAY_TRACKER="/path/to/your/Broadway Plan Tracker.xlsb"   (else the bundled copy is used)
```

Requirements: **Python 3.11+**, plus (refresh only) **Google Chrome** and an internet connection.

---

## Usage

### 1. Working sheet — already bundled

The working sheet `Broadway_Claude_2026-06-08.xlsx` is included, so **skip this step**. Only if you're starting
a brand-new tracker from your own `.xlsb` do you seed one:

```bash
python refresh_existing.py            # writes a fresh Broadway_Claude_<today>.xlsx from your .xlsb
```

**Never re-run this against an in-use sheet** — it rebuilds from the `.xlsb` and would discard rows added since.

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
bash publish.sh                                       # one step: refresh bundled snapshots + map, then push
```

`publish.sh` re-snapshots the tracker `.xlsb`, regenerates `index.html`, and commits + pushes — so the shared
repo and the live GitHub Pages map are current in one command. (Or do it by hand: `python make_map.py` then
`git add -A && git commit -m "update" && git push`.)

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
| `publish.sh` | one-command: refresh bundled snapshots + map, commit + push to GitHub Pages |
| `broadway_extraction_skill.md` | the extraction spec (field-by-field rules) |
| `CLAUDE.md` | in-depth architecture / conventions doc |
| `*.geojson` | Broadway Plan boundary + city parcels/zoning for the map |

`phase_b.py`, `build_output.py`, `run_phase_b.sh`, `extract_stats.py`, `parse_extracted.py`, `compare*.py` are
an older fully-automated pathway kept for reference; the `run_prep.sh` flow above supersedes it.

## Caveats

- **Cloudflare:** booklet hosts (`rezoning.vancouver.ca`, `council.vancouver.ca`) block plain HTTP; downloads
  use real headful Chrome (`playwright install chrome`). Council PDFs also need a `Referer` header (handled).
- **Extraction is not fully automatic** — a new booklet's stats are read by a person/agent (see step 3).
- **What's committed vs not.** The current tracker `.xlsb`, the working sheet, the coord cache, and the map
  `index.html` are **bundled** (snapshots as of each commit) so a clone works. The heavy caches
  (`booklets_cache/`, `slices/`), all `_BACKUP`/`_BEFORE_` sheet backups, and per-run state are git-ignored.
  Re-publish current snapshots any time with `bash publish.sh`.
- Built and used on Windows with Git Bash; paths and the Chrome channel assume that but aren't Windows-only.
