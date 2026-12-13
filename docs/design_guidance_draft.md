# Design Guidance: DRAFT v2 for Expert Review

Purpose: knowledge the PV-configuration recommender currently lacks. Extracted from the papers
in `papers/`. **Not yet verified by the lab, and not used by the app.**

How this draft is organized, and why: the papers' *trends* follow from geometry and physics and
are likely to hold broadly (Tier 1). Their *numbers* come from specific sites, crops, and
economic assumptions and may not transfer (Tier 2). The recommender should treat the two
differently. Each item gives its source, the conditions it was found under, and a review box.

Page numbers are PDF page numbers (page 1 = first page of the file). Status key: `[ ]` not
reviewed, `[x]` verified, `[-]` wrong or rejected. Reviewers (Jabir / Prof. Alam): please tick,
correct, or strike each item and answer the questions in section 5.

## 1. Tier 1: General trends (likely to hold across sites)

**G1. Wider pitch sends more light to the crop and less to the panels.** Crop yield increases
with pitch-to-module-height ratio (p/h) and then levels off; PV energy per unit module area
decreases with p/h. At small pitch, crop yield is lowest because of shadow coverage. `[ ]`
Sources: Alam et al., "How does Module Array Design Affect the Food-Energy Productivity of
Agrivoltaic Systems?" (IEEE PVSC 2024), p.2. Ahmed et al., "Agrivoltaics analysis in a
techno-economic framework" (Applied Energy 323, 2022), p.6.
Shown at: Lahore (PVSC); Dhaka, Haryana, Jiangsu, Rio Grande do Sul, paddy rice (Ahmed).

**G2. Orientation trade-off.** Standard tracking favors energy; anti-tracking favors the crop.
For shade-susceptible crops, anti-tracking is best, then vertical E/W, then N/S fixed tilt. For
energy the order is standard tracking, then N/S fixed tilt, then vertical E/W, then anti-tracking.
`[ ]`
Source: Alam et al. 2024, p.2. The ordering was shown for Lahore; likely general but not
confirmed elsewhere.

**G3. Crop shade sensitivity decides how dense the array can be.** Shade-benefiting crops
tolerate dense arrays; shade-sensitive crops need sparser arrays or anti-tracking, and
anti-tracking does not meet energy requirements. The thresholds are in S1. `[ ]`
Source: Alam et al. 2024, p.3 (Conclusions).

**G4. Elevation mainly changes where light lands, not how much.** Spatially averaged direct light
is similar across elevations; raising the modules mostly changes the spatial pattern of light on
the ground, most strongly from 0 to 1 m. Diffuse light is slightly higher at 0 m. `[ ]`
Source: Alam et al. 2024, p.3. Shown for Lahore at p/h = 2 and 0, 1, 2 m.

**G5. Pitch scales with module height.** The optimum pitch is proportional to module height, so
p/h is the transferable design parameter (for vertical bifacial farms, from a global study). `[ ]`
Source: Khan et al., "Vertical bifacial solar farms" (Applied Energy 2017), p.6.

**G6. With a profit goal, a minimum crop requirement fixes the pitch.** Except for vertical E/W,
profit rises as pitch decreases, so a crop-ratio floor (for example 90% or 80%) sets the optimum
pitch, typically the smallest pitch that meets the floor. `[ ]`
Source: Ahmed et al. 2022, p.7. Economic assumptions are specific to that study.

**G7. Do not optimize on land equivalent ratio (LER) alone.** LER-based optimization can select
configurations that hurt both crop and energy performance. `[ ]`
Source: Zainali et al., "Modelling, simulation, and optimisation of agrivoltaic systems"
(Applied Energy 386, 2025), p.22.

**G8. Solar-only cost-optimal designs are dense and should not be copied to farmland.** Where
land is much more expensive than modules, the optimal tilted design is flat with end-to-end
packing (p = h), and the optimum pitch increases with the module-to-land cost ratio. `[ ]`
Sources: Patel et al. 2019 (Applied Energy 247), p.6; Patel et al. 2021 (Applied Energy 290), p.6.

## 2. Tier 2: Site-specific numbers (use as examples, not rules)

Any use of these in the recommender should carry the condition ("from a study at X") and must not
be turned into an "optimal" claim. The better source for these numbers is your own simulator at
the user's site (section 4).

**S1. Density thresholds.** Full density is p/h = 2. Standard tracking is not recommended for
shade-susceptible crops at p/h <= 4. Shade-sensitive crops need p/h > 4 or anti-tracking;
shade-benefiting crops work with standard tracking at p/h = 2 and at reduced density. `[ ]`
Source: Alam et al. 2024, p.2 (Fig. 3 caption) and p.3.
Conditions: Lahore (31.5 N); crop shade classes S, T, B from a meta-analysis not in `papers/`.

**S2. Elevation values tested.** 0, 1, and 2 m at p/h = 2 (Alam et al.); 3 m with a 1 m wide
panel (Ahmed et al.). `[ ]`
Sources: Alam et al. 2024, p.3; Ahmed et al. 2022, p.5.

**S3. Optimal pitch by configuration and location.** The optimum depends on the configuration
and the location. The numeric values are in a figure I did not extract. `[ ]`
Source: Ahmed et al. 2022, p.7. Conditions: paddy rice, local electricity prices.

**S4. Shading losses reported for wheat.** 19% yield reduction at full density and 8% at half
density versus open field. `[ ]`
Source: Zainali et al. 2025, p.19, describing Dupraz et al. Conditions not stated in the excerpt
I read; check the original.

**S5. Tracking bifacial arrays.** Up to 45% more energy than fixed-tilt bifacial near the
equator; about 10% over tracking monofacial at albedo 0.5; a cost-minimizing worldwide optimum
pitch of 2 to 3 m. `[ ]`
Source: Patel et al. 2021, p.1. Conditions: utility-scale, cost-optimal, not crop-aware. The
module height behind "2 to 3 m" should be checked.

**S6. Vertical bifacial versus tilted at low latitude.** A vertical bifacial farm designed for
maximum output per land area yields 10% to 40% less than an optimal monofacial farm near the
equator (quoted from an earlier study). In a two-month autumn experiment at albedo 0.5, an
optimal tilted bifacial array gave 21.3% more than optimal monofacial and 73.3% more than optimal
vertical bifacial. `[ ]`
Source: Jahangir et al., "A Critical Analysis of Bifacial Solar Farm Configurations" (IEEE
Access 2022), p.1 and p.2.

**S7. Optimum p/h depends on clearness and latitude.** For vertical bifacial farms, low
clearness (diffuse-dominated) pushes the optimum toward the diffuse optimum; higher clearness
lowers it toward the direct optimum. Numbers are in figures not extracted. `[ ]`
Source: Khan et al. 2017, p.7.

## 3. Mapping to the AgPV Assistant's parameters (my reading, **unverified**)

- `array_config`: the app offers `fixed` and `tracking` (GSVBF is blocked). The papers compare
  N/S fixed tilt, vertical E/W, standard tracking, and anti-tracking. The app has no
  anti-tracking option.
- `azimuth`: 90 (east-west facing) or 180 (north-south facing), matching the papers' E/W and N/S.
- `pitch`: the app default is 11 m with a default module height of 4.8 m, which is p/h of about
  2.3. By S1, p/h = 2 would be 9.6 m and p/h > 4 more than 19.2 m. This assumes the papers' `h`
  equals the app's module height, which is unconfirmed.
- `array_elevation`: default 3 m; the rule is elevation greater than half the module height
  (2.4 m at default).
- `tilt`: ignored when tracking.

## 4. How this should reach the recommender (proposal)

1. **Tier 1 items, once verified,** go into the recommender's prompt as general design advice
   with citations.
2. **Tier 2 items** are either shown with their conditions, or, better, replaced by results from
   your own simulator. Proposed sweep: run PV + crop over a grid of p/h (for example 2 to 8),
   elevation, `fixed` versus `tracking`, azimuth 90 versus 180, for several crops and at least
   Indiana plus two contrasting sites. Summarize how PV and crop yield change at each site. This
   needs MATLAB on your machine; the runtime per case is unknown.
3. **Evaluate** the recommender with and without the guidance on a scenario set with expert-chosen
   configurations.

## 5. Open questions and gaps

1. **Module height.** Is the papers' `h` the same quantity as the app's `module.height`
   (default 4.8 m)? If not, the p/h conversions in section 3 are wrong.
2. **What does `tracking` mean in PV-MAPS?** Which axis, and is backtracking or anti-tracking
   available? Does azimuth 90 with tracking mean an E/W tracking axis?
3. **Albedo.** I found no usable guidance on ground albedo for cropland or soil. The papers use
   0.5 for white-ground experiments; the app default is 0.3.
4. **Machinery clearance.** The sources give no tractor or implement widths and heights. What
   pitch and elevation does the lab consider workable?
5. **Crop shade classes.** The S / T / B classes come from a meta-analysis (Laub et al. 2022) not
   in `papers/`. Which class is each crop in `models/simple/crop_specs`?
6. **Preferred design families.** Which two or three configurations would the lab recommend for
   energy-first, crop-first, and balanced goals?
7. **Generalization.** Which Tier 2 results are safe to carry to Indiana-type sites, and which
   need a local simulation first?

## 6. Not yet covered

`books/alam_book.pdf` was only skimmed. Chapter 14 on farm design (PDF pp. 288 to 298) looks
relevant and has not been mined. The 2020 and 2023 papers (temperature, tandem cells) and the
LCOE paper were judged not relevant to parameter guidance.
