# AgPV Assistant: rules register

Every rule the recommender, the design search or the evaluation relies on, with **why it exists, what backs it, what enforces it, and its status**. Nothing goes into code or prompts without a row here.

**Basis levels** (strongest first):
- **PV-MAPS**: a fact from the simulator's code, schema (`pvmaps.json`) or example script (`run_singleLocation.mlx`).
- **Literature**: a published source, with page. Items marked G#/S# are in `docs/design_guidance_draft.md` (awaiting lab review).
- **Sim: N sites**: a pattern seen in our own simulations, with how many sites. One site is a hypothesis, not a rule.
- **Study design**: a choice we made so the comparison is fair or simple. Defensible, not a fact.
- **Assumption / placeholder**: needed to run; must be replaced or confirmed.

Open questions (Q#) are in the project tracker (`pvsc-metrics-tracker.md`).

## C. Hard constraints

| ID | Rule | Why | Basis | Enforced by | Status |
|---|---|---|---|---|---|
| C1 | Elevation must be more than half the row width | Otherwise the panel edge would hit the ground when it tilts | PV-MAPS requirement (input validator) | PV-MAPS input validator; design search refuses lower values | Confirmed |
| C2 | Array type is fixed or tracking only | GSVBF fails in this build | PV-MAPS build: GSVBF ground-irradiance routine fails to initialise I_gnd_x (constants.py) | App constants; design search types | Confirmed; fix planned? (Q14) |
| C3 | Azimuth is 90 or 180 only | App restriction | App constant; note PV-MAPS schema itself accepts 0 to 360 | App validator | Open: why limited (Q14) |
| C4 | Search pitch between 1.5 x row width and 40 m | Keeps the search in a sensible range; at narrow pitch rows shade each other | Assumption; at Fargo, energy per row dropped at 8 m (Sim: 1 site) | design_search.py | Assumption; revisit with grid |
| C5 | Lowest panel edge at or above the clearance: the farmer's equipment height, never below 2.1 m; Massachusetts SMART minimums (2.44 m fixed, 3.05 m tracking at horizontal) if none is given. The search sets elevation per type = clearance + (row width / 2) x sin(tilt) | Machinery must pass under the panels; steep tilts pay for taller posts instead of being dropped | Geometry from the PV-MAPS diagram (elevation = pivot height at the panel centre); 2.1 m floor: DIN SPEC 91434 Category I and Italian national agrivoltaic guidelines (2022); defaults: Massachusetts SMART ASTGU guideline (8 ft fixed, 10 ft tracking) | design_search.py: clearance_m, required_elevation_m; skips types only when a fixed elevation is passed in | Changed 2026-12-24; tracker max angle (Q19) open: trackers measured at horizontal until known |

## F. Fixed inputs (set by code, not chosen by the LLM or the search)

| ID | Rule | Why | Basis | Enforced by | Status |
|---|---|---|---|---|---|
| F1 | Albedo 0.25 for every setup | Ground reflectance is a site property, not a design choice | Assumption (typical value); the app's 0.3 was copied from the PV-MAPS demo | design_search.py; run_recommender_exp.py | Open (Q18); NASA POWER surface albedo is an option |
| F2 | Ground sculpting height 0 | Only used by GSVBF, which is unavailable | PV-MAPS docs and example script | design_search.py; run_recommender_exp.py | Confirmed |
| F3 | Same panel and row for every setup (4.8 m row, 21.8%, AL_BSF) | Differences between setups then come from layout only | Study design (as Bellone et al. 2024) | run_recommender_exp.py | Row width meaning to confirm (Q15); real Midwest sites use about 2 m rows |
| F4 | Elevation 3 m when the user gives none | Needed to simulate | Placeholder (PV-MAPS demo value) | design_search.py default | Open (Q6) |
| F5 | Maize, sown 1 May, 2023 weather | SIMPLE is calibrated for maize only | SIMPLE crop specs; date and year are study choices | sim_runner.py; experiment scripts | Assumption; water stress is off (limitation) |
| F6 | Fixed panels: search tilts at the latitude and 10° and 20° below it (30° only if the latitude is unknown) | Tilt changes both energy and crop shade, so it is searched, not fixed | Starting value: optimal tilt of an isolated module rises with latitude (Sun, Khan, Deline & Alam, Applied Energy 2018, using the Luque and Hegedus relation); farm shading and crop light change the optimum, hence the search. Steeper than the latitude left out (longer shadows) | design_search.py: start_tilt_deg, tilt_candidates | Changed 2026-12-24 (was a fixed 30° placeholder) |

## S. Objective and selection

| ID | Rule | Why | Basis | Enforced by | Status |
|---|---|---|---|---|---|
| S1 | A design passes if crop ratio is at least 0.7 | Crop comes first on farmland | Literature: Italian guideline UNI/PdR 148:2023, via Bellone et al. 2024; sensitivity at 0.66 (Germany, DIN SPEC 91434) and 0.8 (Japan) | evaluation/config.py; search and metrics take it as an input | Open (Q1); US has no national rule |
| S2 | Among passing designs, pick the highest energy | Simple, transparent selection | Study design; consistent with Ahmed et al. 2022 p.7 (a crop floor sets the optimum at the smallest pitch that meets it; G6) | design_search.py; check loop | Agreed for PVSC; multi-criteria methods parked |
| S3 | With no threshold, return the trade-off set (designs not beaten on both crop and energy) | Lets the farmer choose the balance | Standard multi-objective practice (Pareto front) | design_search.py | Implemented |
| S4 | Default design types: fixed facing south (180) and tracking at 90 | Standard orientations; extra types cost extra runs | Standard PV practice: south-facing fixed panels give the most yearly energy in the northern hemisphere; tracking at 90 assumed to be the usual north-south axis | design_search.py; east-west fixed is optional | Tracking meaning open (Q14) |

## H. Search heuristics (internal; affect speed, not answers)

| ID | Rule | Why | Basis | Enforced by | Status |
|---|---|---|---|---|---|
| H1 | Crop ratio rises steadily as pitch widens | The search relies on it to find the narrowest passing pitch | Sim: 4 sites (Fargo, 4.8 m rows; Champaign, Urbana, West Lafayette, 2 m rows assumed; heights 1.5 to 6 m); consistent with literature G1 (crop yield rises with pitch over height, then levels off) | design_search.py: correctness depends on it | Needs more sites: development sweeps, then the grid |
| H2 | (Removed) Guess the next pitch from crop ratio = 1 - k / pitch | Was used to save simulations | Sim: 4 sites only, so hard to justify | Nothing: design_search.py now finds the pitch with Brent's method (bracketed root-finding on GCR), which relies only on H1 | Removed 2026-12-24 |
| H3 | Start at GCR 0.33; at most 3 runs per type; stop within 0.02 of the threshold; pitch step 0.5 m | Balance between runs and precision | Engineering choice | design_search.py | Tunable |

## R. Prompt rules (seen by the LLM; full text with basis tags in llm/project_rules.md)

| ID | Rule | Why | Basis | Enforced by | Status |
|---|---|---|---|---|---|
| R1 | Aim for crop ratio at least the threshold; the simulator checks it | Same as S1 | Literature: Bellone et al. 2024 (Italian guideline) | Prompt; simulator | Open (Q1) |
| R2 | GCR = row width / pitch; a starting point, not a limit | Correct arithmetic without anchoring the LLM on one number | PV-MAPS input definitions | Prompt plus code-computed design arithmetic | Dupraz coverage guideline removed until its wording is checked against the paper |
| R3 | Wider pitch gives more crop light and less energy per unit land; crop yield levels off | The core trade-off | Literature: Alam et al., PVSC 2024 p.2 (G1); Ahmed et al., Applied Energy 2022 p.6; agrees with Fargo simulations | Prompt | Lab to tick G1 |
| R4 | Elevation above half the row width; lowest-edge formula; no clearance claims without equipment height; height mainly moves light rather than changing its average | Stops invented clearance claims | PV-MAPS requirement and diagram; Alam et al. 2024 p.3 (G4, one site) | Prompt; validator | Changed: unsourced claim removed (see log) |
| R5 | Fixed or tracking; azimuth 90 or 180; 180 faces south for fixed panels; tracking azimuth not explained as a facing direction | An earlier run called azimuth 90 south-facing | PV-MAPS build and example script; standard PV practice | Prompt; validator | Open (Q14) |
| R6 | Tracking gives the most energy and favours energy over crop light; the simulation decides | Right expectation without a false rule | Literature: Alam et al. 2024 p.2 (G2; one site, bifacial modules) | Prompt | Changed: earlier text overstated it (see log) |
| R7 | No crop shade-tolerance claims without a retrieved excerpt; own assumptions cited as A# | Keeps reasons traceable | Project policy | Prompt; citation check in code | Confirmed |
| R8 | Recommendations are provisional; never claim cost, profit or water savings are modelled | The app models none of these | Project policy; SIMPLE water stress is off | Prompt | Confirmed |

## M. Metric definitions

| ID | Rule | Why | Basis | Enforced by | Status |
|---|---|---|---|---|---|
| M1 | Energy per ha (MWh) = yearly yield (kWh per m of row) x 10 / pitch | PV-MAPS reports energy per metre of row | PV-MAPS output units (pvmaps.json) | evaluation/metrics.py (tested) | Unit meaning to confirm (Q9) |
| M2 | Crop ratio = yield under panels / open-field yield | Standard agrivoltaics crop metric | Bellone et al. 2024; Ahmed et al. 2022 (crop and energy ratios) | evaluation/metrics.py (tested) | Confirmed |
| M3 | GCR = row width / pitch | Standard definition | PV-MAPS inputs | evaluation/metrics.py (tested) | Confirmed |

## Change log

- 2026-12-14: removed "pitch must be at least 19.2 m" (a fixed GCR 0.25 minimum). It anchored the LLM on one number and has no US basis.
- 2026-12-15: R4, removed "higher arrays spread light more evenly" (no source); replaced with what Alam et al. 2024 p.3 reports.
- 2026-12-15: R6, reworded. Alam et al. 2024 says sun-tracking gives the most energy and favours energy; it does not directly say tracking shades more than fixed.
- 2026-12-15: R2, removed the Dupraz figure from the prompt until its wording is checked against the paper.
- 2026-12-15: R5, "90 = east-west facing" now applies to fixed panels only; tracking azimuth is unconfirmed.
- 2026-12-15: register created; prompt rules now carry basis tags.
- 2026-12-16: added F6 (fixed 30° tilt in the search, a placeholder to be replaced by a tilt search).
- 2026-12-24: removed H2. The pitch search now uses Brent's method (scipy.optimize.brentq) on GCR between the narrowest allowed pitch and 40 m; every candidate is simulated, and correctness rests only on H1 (crop ratio rises with pitch).
- 2026-12-24: F6 changed from a fixed 30° tilt to a tilt search at the latitude, 10° below and 20° below (start value cited to Sun et al. 2018).
- 2026-12-24: C5 changed: elevation is now set per design type from the clearance (2.1 m floor; Massachusetts SMART defaults) instead of a fixed 3 m with too-low types skipped.
- 2026-12-15: H1, H2 now based on 4 sites (real-design comparison at Champaign, Urbana, West Lafayette).

## How to add or change a rule

1. Give it a basis from the list above (for literature, the paper and page; for our simulations, the number of sites).
2. Add a row here and a change-log line.
3. For a prompt rule, end it with `[basis: ...]` in `llm/project_rules.md`. `tests/test_rules_register.py` fails if a prompt rule has no basis or no row here.
4. A pattern from one site stays a hypothesis (H rows) until checked at more sites.
