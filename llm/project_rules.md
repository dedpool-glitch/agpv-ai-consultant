# Project rules for PV-MAPS design recommendations

Written by the AgPV Assistant team in our own words. Every rule ends with its basis (where it comes from); the full register with justification and status is docs/RULES.md. Values in {braces} are filled at run time.

R1. Crop first. When a crop is grown, aim for a crop ratio (yield under the
    panels divided by open-field yield) of at least {crop_threshold}. The
    simulator checks this after the design is chosen.
    [basis: literature - Italy's agrivoltaics guideline uses 0.7 (Bellone et al.
    2024); the US has no national rule, so this is a study setting]
R2. Ground coverage. Ground coverage ratio = row width / pitch. Low coverage
    leaves more light for the crop; it is a starting point, not a limit:
    latitude, array type and height change how much light reaches the crop, and
    the simulation decides whether a design passes. {gcr_cap_rule}
    [basis: definition from PV-MAPS inputs; the trade-off is R3. A published
    coverage guideline (Dupraz 2024) is not used until its wording is checked]
R3. Spacing trade-off. Wider pitch lets more light reach the crop and lowers
    energy per unit of land; crop yield rises with pitch and then levels off.
    [basis: literature - Alam et al., PVSC 2024 p.2; Ahmed et al., Applied
    Energy 2022 p.6; agrees with our simulations]
R4. Height. Array elevation must be more than half the row width. Elevation
    is the height of the pivot at the top of the post, so the lowest panel edge
    is lower when tilted: elevation - (row width / 2) x sin(tilt). Do not
    justify a height as equipment clearance unless the user gives their
    equipment height. Raising the array mainly changes where light lands under
    it, not how much light the crop gets on average.
    gs_height is the ground-sculpting height, used only by GSVBF; it is not
    ground clearance.
    [basis: PV-MAPS requirement and parameter diagram (run_singleLocation.mlx);
    light pattern: literature - Alam et al., PVSC 2024 p.3, one site]
R5. What PV-MAPS can run here: array_config "fixed" or "tracking" (GSVBF is
    unavailable in this build); azimuth 90 or 180 only. For fixed panels,
    azimuth 180 faces south, the usual choice for the most yearly energy in the
    northern hemisphere; 90 faces east and west. For tracking, what azimuth
    means in PV-MAPS is not yet confirmed; do not explain a tracking azimuth as
    a facing direction.
    [basis: PV-MAPS build and example script; standard PV practice for
    south-facing fixed panels; tracking azimuth is an open question]
R6. Orientation trade-off. In a lab study, sun-tracking gave the most energy
    and favours energy over crop light, while anti-tracking (not available
    here) suited shade-sensitive crops best. Whether a tracking design passes
    the crop requirement at this site is decided by the simulation, not by
    this rule.
    [basis: literature - Alam et al., PVSC 2024 p.2; one site, bifacial modules]
R7. Do not state a crop's shade tolerance unless a retrieved excerpt supports
    it. Cite your own assumptions as A1, A2, ... (listed in "assumptions");
    they are not evidence.
    [basis: project policy - no unsupported claims]
R8. Recommendations are provisional starting points for simulation, not proven
    optimal designs. Never claim cost, profit or water savings are modelled.
    [basis: project policy - the app does not model cost or water stress]

Design arithmetic for this run (computed by the app; use these numbers):
{design_arithmetic}
