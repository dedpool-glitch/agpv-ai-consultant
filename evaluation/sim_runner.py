"""Run PV-MAPS (+ SIMPLE) for one farm and one design, without the UI.

Wraps the app's existing, Streamlit-free entry points:
- services.combined_estimate_service.run_combined_estimate  (PV + crop)
- models.pvmaps.matlab_runner.run_pvmaps(include_ground_light=True)  (PV only)

Both modes use the same PV-MAPS build (the vendored crop-archive revision in
models/simple/vendor/pvmaps), so energy from a design and from the reference
solar farm are comparable. The app's solar-only path uses a different build.

Every result is cached in results/sim_cache.jsonl, keyed by a hash of the
exact inputs, so re-running an experiment never repeats a simulation.
"""

import hashlib
import json
import time
from datetime import date

from evaluation.config import CONFIG
from models.pvmaps.input_builder import create_default_pvmaps_input
from models.pvmaps.input_validator import validate_pvmaps_input

MODE_PV_AND_CROP = "pv_and_crop"
MODE_PV_ONLY = "pv_only"
CACHE_VERSION = 1

# Design keys accepted by create_default_pvmaps_input (besides lat / lon).
DESIGN_KEYS = (
    "cell_tech", "module_height", "stc_eff_direct", "stc_eff_diffuse", "tcoeff",
    "array_config", "tilt", "azimuth", "albedo", "pitch", "gs_height", "array_elevation",
)


def build_input(farm, design):
    """PV-MAPS input dict for a farm (lat, lon) and a design (DESIGN_KEYS)."""
    unknown = set(design) - set(DESIGN_KEYS)
    if unknown:
        raise ValueError(f"unknown design keys: {sorted(unknown)}")
    return create_default_pvmaps_input(float(farm["lat"]), float(farm["lon"]), **design)


def cache_key(pvmaps_input, mode, crop, sowing_date):
    """Stable hash of everything that changes a simulation's result."""
    payload = {
        "v": CACHE_VERSION,
        "mode": mode,
        "input": {k: pvmaps_input[k] for k in ("lat", "lon", "module", "array")},
        "crop": crop if mode == MODE_PV_AND_CROP else None,
        "sowing_date": str(sowing_date),
    }
    text = json.dumps(payload, sort_keys=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _cache_path():
    return CONFIG.results_dir / "sim_cache.jsonl"


def _load_cache():
    path = _cache_path()
    if not path.is_file():
        return {}
    entries = {}
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                entry = json.loads(line)
                entries[entry["key"]] = entry
    return entries


def _append_cache(entry):
    path = _cache_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry) + "\n")


def _summarise_pv(pv):
    """Keep what the metrics need; drop the large daily ground-light arrays."""
    return {
        "yearly_yield": pv["yearly_yield"],
        "yield_unit": pv["yield_unit"],
        "monthly_yield": pv.get("monthly_yield"),
        "warnings": pv.get("warnings"),
    }


def _summarise_crop(crop):
    if crop is None:
        return None
    keys = ("crop", "sowing_date", "maturity_date", "mean_grain_yield_t_ha",
            "open_sky_grain_yield_t_ha", "grain_yield_t_ha_by_position")
    return {k: crop.get(k) for k in keys}


def simulate(farm, design, mode=MODE_PV_AND_CROP, use_cache=True):
    """Simulate one design on one farm.

    farm: dict with farm_id, lat, lon, sowing_date (YYYY-MM-DD), crop.
    design: dict of DESIGN_KEYS (unset keys take the PV-MAPS defaults).
    Returns a dict with the input, PV and crop summaries, seconds and cache info.
    Raises ValueError if the design fails the app's own input validation.
    """
    return simulate_input(farm, build_input(farm, design), mode, use_cache)


def simulate_input(farm, pvmaps_input, mode=MODE_PV_AND_CROP, use_cache=True):
    """Simulate an exact PV-MAPS input (e.g. recommend()["pvmaps_input"])."""
    errors = validate_pvmaps_input(pvmaps_input)
    if errors:
        raise ValueError(f"invalid design for {farm.get('farm_id')}: {errors}")

    crop = farm.get("crop") or CONFIG.crop
    sowing = date.fromisoformat(str(farm["sowing_date"]))
    key = cache_key(pvmaps_input, mode, crop, sowing)

    if use_cache:
        cached = _load_cache().get(key)
        if cached is not None:
            return {**cached, "cached": True}

    started = time.perf_counter()
    if mode == MODE_PV_AND_CROP:
        from services.combined_estimate_service import run_combined_estimate
        result = run_combined_estimate(pvmaps_input, crop, sowing)
        pv, crop_result = result["pv"], result["crop"]
    elif mode == MODE_PV_ONLY:
        from models.pvmaps.matlab_runner import run_pvmaps
        from constants import PVMAPS_SCRIPT_PATH
        pv = run_pvmaps(pvmaps_input, PVMAPS_SCRIPT_PATH,
                        include_ground_light=True, light_year=sowing.year)
        crop_result = None
    else:
        raise ValueError(f"unknown mode: {mode}")
    seconds = time.perf_counter() - started

    entry = {
        "key": key,
        "farm_id": farm.get("farm_id"),
        "mode": mode,
        "pvmaps_input": pvmaps_input,
        "pv": _summarise_pv(pv),
        "crop": _summarise_crop(crop_result),
        "seconds": round(seconds, 2),
    }
    if use_cache:
        _append_cache(entry)
    return {**entry, "cached": False}
