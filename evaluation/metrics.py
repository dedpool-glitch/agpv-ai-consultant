"""Design metrics for the PVSC 55 evaluation.

Pure functions: no simulator, no LLM, no files. They turn outputs the app
already produces (PV-MAPS + SIMPLE) into the metrics used in the paper.

Units, as checked in models/pvmaps/pvmaps.json:
- PV-MAPS `yearly_yield` is kWh/m: energy per metre of panel row. PV-MAPS
  models a cross-section of the rows, and one row repeats every `pitch` metres.
- `module.height` (m) is the width of each panel row.
- `module.stc_eff.direct` is a percentage (e.g. 21.8), not a fraction.
- SIMPLE yields are in the units core_simple.m reports; ratios cancel them.

Metric choices follow Bellone et al. 2024 (crop ratio, energy ratio, specific
yield, energy per hectare) and Dupraz 2024 (ground coverage ratio), adapted to
PV-MAPS's per-metre output.
"""

from statistics import mean

from evaluation.config import CONFIG

M2_PER_HA = 10_000
EXPECTED_YIELD_UNIT = "kWh/m"


def _positive(name, value):
    if value is None or value <= 0:
        raise ValueError(f"{name} must be positive, got {value!r}")


def energy_per_ha_mwh(yearly_yield_kwh_per_m, pitch_m):
    """Yearly energy per hectare of land, MWh/ha/yr.

    One hectare holds 10,000 / pitch metres of row, so
    kWh/m x (10,000 / pitch) m/ha = kWh/ha, and / 1,000 gives MWh/ha.
    """
    _positive("pitch_m", pitch_m)
    return yearly_yield_kwh_per_m * (M2_PER_HA / pitch_m) / 1_000


def gcr(module_height_m, pitch_m):
    """Ground coverage ratio: share of land covered by panels (0-1)."""
    _positive("module_height_m", module_height_m)
    _positive("pitch_m", pitch_m)
    return module_height_m / pitch_m


def installed_kwp_per_m(module_height_m, stc_eff_percent):
    """Rated power per metre of row, kWp/m (front side, 1 kW/m2 at STC)."""
    _positive("module_height_m", module_height_m)
    _positive("stc_eff_percent", stc_eff_percent)
    return module_height_m * (stc_eff_percent / 100) * 1.0


def specific_yield_kwh_per_kwp(yearly_yield_kwh_per_m, module_height_m, stc_eff_percent):
    """Yearly energy per kWp installed, kWh/kWp. Independent of land use."""
    return yearly_yield_kwh_per_m / installed_kwp_per_m(module_height_m, stc_eff_percent)


def land_ha_per_mwp(module_height_m, stc_eff_percent, pitch_m):
    """Land needed per MWp installed, ha/MWp (a land-use proxy, no costs)."""
    _positive("pitch_m", pitch_m)
    kwp_per_ha = installed_kwp_per_m(module_height_m, stc_eff_percent) * M2_PER_HA / pitch_m
    return 1_000 / kwp_per_ha


def crop_ratio(yield_under_panels, yield_open_field):
    """Yield under panels / open-field yield, same site and season."""
    _positive("yield_open_field", yield_open_field)
    return yield_under_panels / yield_open_field


def crop_ratio_excluding_margins(yields_by_position, yield_open_field, pitch_m,
                                 margin_m, support_positions_m=None):
    """Crop ratio leaving out strips beside the supports (Bellone's margins).

    `yields_by_position` are SIMPLE's yields at evenly spaced points across one
    pitch, first point at 0 m and last at `pitch_m`. Points within `margin_m` of
    a support are dropped before averaging (a point exactly margin_m away is
    kept, so margin_m = 0 keeps every point).

    ASSUMPTION (confirm with Jabir): supports sit at 0 m and `pitch_m`, the two
    ends of the position list. Pass `support_positions_m` if they sit elsewhere.
    """
    _positive("pitch_m", pitch_m)
    if margin_m < 0:
        raise ValueError(f"margin_m must be >= 0, got {margin_m!r}")
    count = len(yields_by_position)
    if count < 2:
        raise ValueError("need at least two positions across the pitch")
    supports = support_positions_m if support_positions_m is not None else (0.0, pitch_m)
    step = pitch_m / (count - 1)
    kept = [
        value for index, value in enumerate(yields_by_position)
        if all(abs(index * step - support) >= margin_m for support in supports)
    ]
    if not kept:
        raise ValueError("margin removes every position")
    return crop_ratio(mean(kept), yield_open_field)


def energy_ratio(energy_per_ha_design, energy_per_ha_reference):
    """Design energy per ha / a standard solar farm's energy per ha, same site."""
    _positive("energy_per_ha_reference", energy_per_ha_reference)
    return energy_per_ha_design / energy_per_ha_reference


def passes_crop_threshold(cr, threshold=None):
    """True when the crop ratio meets the threshold (default: CONFIG)."""
    limit = CONFIG.crop_threshold if threshold is None else threshold
    return cr >= limit


def compute_all(pvmaps_input, pv_output, crop_result=None,
                reference_energy_mwh_ha=None, threshold=None):
    """All design metrics for one simulated run, as a flat dict.

    pvmaps_input: the PV-MAPS input dict (module + array blocks).
    pv_output: PV-MAPS output with `yearly_yield` and `yield_unit`.
    crop_result: SIMPLE output with `mean_grain_yield_t_ha` and
        `open_sky_grain_yield_t_ha` (from a combined run), or None.
    reference_energy_mwh_ha: energy per ha of the reference solar farm at the
        same site, or None if not yet available.
    """
    unit = pv_output.get("yield_unit")
    # PV-MAPS reports the unit as 'kwh/m'; compare case-insensitively.
    if str(unit).strip().lower() != EXPECTED_YIELD_UNIT.lower():
        raise ValueError(f"expected PV-MAPS yield in {EXPECTED_YIELD_UNIT}, got {unit!r}")

    module = pvmaps_input["module"]
    array = pvmaps_input["array"]
    height = module["height"]
    eff = module["stc_eff"]["direct"]
    pitch = array["pitch"]
    yearly = pv_output["yearly_yield"]

    energy_ha = energy_per_ha_mwh(yearly, pitch)
    metrics = {
        "energy_mwh_ha": energy_ha,
        "specific_yield_kwh_kwp": specific_yield_kwh_per_kwp(yearly, height, eff),
        "gcr": gcr(height, pitch),
        "land_ha_per_mwp": land_ha_per_mwp(height, eff, pitch),
        "energy_ratio": (energy_ratio(energy_ha, reference_energy_mwh_ha)
                         if reference_energy_mwh_ha else None),
        "crop_ratio": None,
        "passes_crop": None,
    }
    if crop_result and crop_result.get("open_sky_grain_yield_t_ha"):
        cr = crop_ratio(crop_result["mean_grain_yield_t_ha"],
                        crop_result["open_sky_grain_yield_t_ha"])
        metrics["crop_ratio"] = cr
        metrics["passes_crop"] = passes_crop_threshold(cr, threshold)
    return metrics
