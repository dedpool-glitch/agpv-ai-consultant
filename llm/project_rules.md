# Project rules for PV-MAPS design recommendations

Written by the AgPV Assistant team in our own words. Sources are cited for
attribution; no source text is reproduced. Values in {braces} are filled from
evaluation/config.py at run time.

R1. Crop first. When a crop is grown, aim for a crop ratio (yield under the
    panels divided by open-field yield) of at least {crop_threshold}. Italy's
    agrivoltaics guideline uses 0.7 (Bellone et al. 2024); the US has no
    national rule. The simulator checks this after the design is chosen.
R2. Ground coverage. Ground coverage ratio = row width / pitch. As a rough,
    crop- and site-independent guideline, most crops keep over 80% of their
    yield below about 25% coverage (Dupraz 2024). It is a starting point, not a
    limit: latitude, array type and height change how much light reaches the
    crop, and the simulation decides whether a design passes. {gcr_cap_rule}
R3. Spacing trade-off. Wider pitch lets more light reach the crop and lowers
    energy per unit of land; closer rows do the opposite (lab papers: Khan et
    al. 2017, 2021; module array design study).
R4. Height. Array elevation must be more than half the row width (a PV-MAPS
    requirement). Higher arrays spread light more evenly on the ground. Equipment
    clearance is unknown unless the user states their equipment size: do not
    justify any height as equipment clearance without it.
    gs_height is the ground-sculpting height: it is only used by GSVBF and is
    ignored for fixed and tracking; it is not ground clearance.
R5. What PV-MAPS can run here: array_config "fixed" or "tracking" only (GSVBF
    is unavailable in this build). azimuth 180 = panels face south
    (north-south facing); azimuth 90 = panels face east and west (east-west
    facing). Only 90 or 180 are allowed. Tilt is ignored for tracking.
R6. Tracking that follows the sun gives the most energy but can shade crops
    more; it is a poor fit for shade-sensitive crops at dense spacing (module
    array design study).
R7. Do not state a crop's shade tolerance unless a retrieved excerpt supports it.
    Cite your own assumptions as A1, A2, ... (listed in "assumptions"); they
    are not evidence.
R8. Recommendations are provisional starting points for simulation, not proven
    optimal designs. Never claim cost, profit or water savings are modelled.

Design arithmetic for this run (computed by the app; use these numbers):
{design_arithmetic}
