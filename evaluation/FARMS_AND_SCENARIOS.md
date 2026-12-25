# Test farms and constraint scenarios (DRAFT, for review)

Files: `farms_draft.csv` (20 farms) and `scenarios_draft.jsonl` (one scenario
per farm). They are named `_draft` so the experiment runner does not pick them
up yet: once reviewed, rename `farms_draft.csv` to `farms.csv`.

## Farms

- 20 maize farms spread across the US: latitude 30.6 to 46.2 N, longitude
  75.4 to 121.7 W, 20 different states.
- **Development sites are excluded**: West Lafayette (IN), Fargo (ND) and the
  UIUC sites in Champaign/Urbana (IL) were used to build and check the search,
  so IN, ND and IL have no test farm.
- Coordinates: town centres (research-station towns where possible), typed
  from memory, about 0.05 deg. NASA POWER weather is on a 0.5 deg grid, so this
  is precise enough. Check them with `python -m evaluation.check_farm_coords`
  (needs internet; flags anything more than 0.2 deg off).
- **Sowing date** = middle of the state's "most active" corn planting window,
  USDA NASS, *Field Crops Usual Planting and Harvesting Dates*, October 2010
  (Agricultural Handbook 628), corn for grain. The window is kept in the file.
- Weather year 2023 for every farm (same as earlier runs).
- Crop: maize only (the only crop with a SIMPLE calibration file).

## Scenarios

Each scenario has a farmer-style `message` (what the system sees) and an
`answer_key` (hidden; used only for scoring).

| kind | count | what the system should do |
|---|---|---|
| complete | 12 | extract every limit and return a design that respects them |
| missing_info | 4 | ask for the missing item (crop target, clearance, or field area) |
| no_target | 2 | no crop target: return the trade-off set |
| conflict | 2 | crop target and energy goal cannot both be met: say so |

Answer-key fields and how they map to `search_designs`:

| field | meaning | search argument |
|---|---|---|
| crop_target | share of open-field yield to keep | `threshold` |
| machinery | "under" or "between" the panel rows | decides clearance vs lane |
| min_clearance_m | farmer's tallest machine (drives under) | `min_clearance_m` (2.1 m floor) |
| min_lane_width_m | widest machine (drives between) | `min_lane_width_m` |
| allowed_types | e.g. ["fixed"] | `allowed_types` |
| field_area_ha, energy_goal_mwh_yr | energy goal | `min_energy_mwh_ha` = goal / area |
| sowing_date_stated | planting date the farmer mentions | overrides the farm's sowing date |
| expected | design / ask / tradeoff / conflict | scored |

Where the numbers come from:
- **Lane widths** = number of planter/header rows x 30 in (0.762 m), the
  standard US corn row spacing: 8-row 6.10 m, 12-row 9.14 m, 16-row 12.19 m,
  24-row 18.29 m. The UIUC Energy Farm's 40 ft (12.2 m) lanes match a 16-row.
- **Machine heights** (10 to 14 ft) and field sizes are hypothetical farmer
  statements, chosen to be plausible; check them.
- Farmers speak in acres and feet; the answer key is in hectares and metres
  (1 acre = 0.4047 ha, 1 ft = 0.3048 m), so unit conversion is also tested.
- Energy goals: the two feasible ones need 150 and 247 MWh/ha (far below what
  any layout gives); the two conflicts need about 2,470 and 2,970 MWh/ha at
  crop targets of 0.9 and 0.85, which no layout can give (at Fargo, even the
  densest tested layout gave about 2,400 MWh/ha at a crop ratio of 0.26).

## To review
1. Are the farm locations sensible (and do you want any swapped)?
2. Are the farmer messages realistic? Machine heights especially.
3. Is the mix (12 / 4 / 2 / 2) right?
4. Should between-row scenarios still apply the default clearance under the
   panels (the search does now), or only the lane width?
