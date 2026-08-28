---
name: broadway-stats-extraction
description: Canonical extraction spec (v2, reverse-engineered from 401 Kingsway) for City of Vancouver rezoning PROJECT STATISTICS booklet sheets. Read by every extraction call (run_extract_batch.sh / run_extract.sh / extract_stats.py) so every application is extracted with identical fields and rules.
version: 2
---

# Broadway rezoning — project-statistics extraction spec (v2)

You are reading sliced pages of a City of Vancouver rezoning application booklet — the PROJECT STATISTICS
sheets plus the Project Directory page — drawn as architectural drawings. Layout differs per architect, so
**extract by MEANING, not table position.**

## Output

Return ONLY a single JSON object (no markdown, no prose) with EXACTLY these keys, plus `_flags` (array of
short strings) and `_notes` (string). Use `null` for anything genuinely absent — do NOT guess.

**Text fields (short strings or null):** `area, current_zoning, proposed_zoning, architect, developer, asset_class`

**Numeric fields (numbers or null):**
`site_area_sf, total_gfa_sf, fsr, fsr_area_sf, height_storeys,
total_market_rental, market_studio, market_1br, market_2br, market_3br, market_4br, market_th,
total_non_market, nonmarket_studio, nonmarket_1br, nonmarket_2br, nonmarket_3br, nonmarket_4br,
total_supportive, total_strata, strata_studio, strata_1br, strata_2br, strata_3br, strata_th,
total_seniors, total_live_work, total_hotel,
total_commercial_area, grocery_area, childcare_area, retail_area, office_area,
parking_stalls, bike_stalls`

## Rules

### Identity
- `area` = the Broadway Plan POLICY AREA name + code, from the SITE sheet "ZONING POLICY" line or the policy
  summary page, e.g. **"Mount Pleasant Centre - Area C (MCEC)"**. Include the parenthetical code.
- `current_zoning` / `proposed_zoning` = the zoning CODES from "EXISTING ZONING: <current> / <proposed>" on
  the SITE sheet, e.g. current `C-2`, proposed `CD-1`. Output JUST the code (it is expanded downstream).
- `architect` = the firm on the Project Directory "Architect & Coordinating Professional" row.
- `developer` = the firm on the Project Directory **OWNER** (or Applicant / Developer / Client) row.
- `asset_class` = one of **Mixed-Use, Rental, Hotel, Office, Commercial** — based on USE (NOT tenure):
  residential + retail/office/grocery = Mixed-Use; residential-only = Rental; hotel-dominant = Hotel;
  office-only = Office; retail/commercial-only with no residential = Commercial.

### Unit mix — TENURE decides the column bucket (most important rule)
FIRST determine the project's Option/Tenure (from the SITE sheet "OPTION/TENURE" field or the rezoning-intent
text). Then bucket EVERY residential unit by that tenure:
- **Strata / Ownership / For-Sale**  -> `strata_*` (strata_studio/1br/2br/3br/th + total_strata)
- **Secured Market Rental**          -> `market_*`; the below-market / inclusionary / social portion -> `nonmarket_*`
- **Social / Supportive / SRO**      -> `total_supportive`
- **Seniors** (long-term care / assisted / independent) -> `total_seniors`

The "MARKET UNIT MIX" / "BELOW-MARKET UNIT MIX" labels on the unit tables are PRICE TIERS, NOT tenure — do
NOT use them to choose strata-vs-rental. Example: 401 Kingsway's tenure is "Mixed-Use STRATA Ownership
Housing", so all 100 units go in `strata_*` EVEN THOUGH the unit table is titled "401 KINGSWAY MARKET UNIT
MIX" ("market" there = market price, not rental). Unit types: Bachelor->studio; "1 Bed"/"1BR"/"Jr 1BR"->1br;
townhouse / grade-oriented -> th.

### Numeric sources
- `site_area_sf` = the SITE "SITE AREA" value in square feet.
- `fsr` = the **GROSS FSR** proposed value (e.g. row "GROSS FSR 4.40 PROPOSED"). `fsr_area_sf` = the **GROSS
  FSR area** proposed (e.g. 107,026), NOT the residential-only FSR. `total_gfa_sf` = total gross floor area if
  explicitly stated, else null.
- `height_storeys` = integer storeys of the tallest tower (e.g. "12-STOREYS" -> 12); NOT metres.
- `total_commercial_area` = the **COMMERCIAL FSR area** from the FSR table (NOT gross or leasable area). Do
  NOT include `office_area` (separate) or industrial in it. `retail_area` = retail / CRU portion (equals
  total_commercial_area when all commercial is retail). Split `grocery_area`/`childcare_area`/`office_area`
  only when itemized. Areas in square feet (convert m2 x 10.7639 if only metric is given).
- `parking_stalls` = the GRAND TOTAL vehicle stalls PROVIDED (residential + commercial), not "required".
- `bike_stalls` = total bicycle spaces PROVIDED (all classes), not "required".

### Self-consistency -> `_flags`
Per-type counts sum to each tenure total; the tenure totals sum to the grand unit total; `fsr_area_sf` ~=
`fsr` x `site_area_sf`. If a check fails, add a short note to `_flags`. Use `null` (NOT 0) only for fields
genuinely absent from these pages.
