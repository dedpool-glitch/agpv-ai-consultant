"""Simulator-driven design search (no LLM, no Streamlit).

Wider row spacing lets more light reach the ground, so the simulated crop
ratio rises with pitch. For each design type (array type, azimuth, tilt) the
search therefore finds the narrowest pitch that meets the crop target by
bracketed root-finding (Brent's method, scipy.optimize.brentq) on

    crop_gap(GCR) = crop_ratio(row width / GCR) - threshold

where GCR = row width / pitch is the ground coverage ratio, the usual PV
layout variable. The bracket runs from the widest spacing considered to the
narrowest pitch allowed. Every candidate is simulated; no formula for how crop
ratio depends on pitch is assumed (the variable only affects how fast the
search converges, not whether it does).

The threshold is an input. With threshold=None the search samples a few
pitches per type and returns the trade-off set (Pareto front: designs where
you cannot get more energy without losing crop ratio).

Fixed by code, not chosen by anyone: albedo (site property), gs_height = 0,
panel model (default).

Elevation (pivot height) is set per design type as the lowest value that keeps
the panel's lowest edge at or above the clearance:

    elevation = clearance + (row width / 2) * sin(tilt)

(pivot at the panel's centre, per the run_singleLocation.mlx diagram). The
clearance is the farmer's equipment height, never below the 2.1 m floor for
cropping under panels (DIN SPEC 91434 Category I; Italian national guidelines,
2022); if the farmer gives none, the Massachusetts SMART minimums are used
(lowest panel point 8 ft = 2.44 m for fixed tilt, 10 ft = 3.05 m for trackers
at the horizontal position). A caller can instead pass a fixed elevation (e.g.
a real site's), in which case types that are too low are skipped.
"""

import math
import time

from scipy.optimize import brentq

DEFAULT_ALBEDO = 0.25
DEFAULT_ROW_WIDTH_M = 4.8          # default PV-MAPS module.height (row width)
DEFAULT_ELEVATION_M = 3.0          # used only where a fixed elevation is still passed in
MIN_CLEARANCE_FLOOR_M = 2.1        # DIN SPEC 91434 Cat. I; Italian guidelines 2022
DEFAULT_CLEARANCE_M = {"fixed": 2.44, "tracking": 3.05}   # Massachusetts SMART: 8 ft / 10 ft
ELEVATION_STEP_M = 0.1             # round elevations up so runs are reusable from the cache
MIN_GCR_PITCH_FACTOR = 1.5         # narrowest pitch allowed = 1.5 x row width (GCR 0.67)
MAX_PITCH_M = 40.0
PITCH_STEP_M = 0.5                 # round pitches so runs are reusable from the cache
TRADEOFF_GCRS = (0.4, 0.3, 0.2)    # sampled per type when there is no threshold
TILT_OFFSETS_DEG = (-20.0, -10.0, 0.0)   # fixed tilts tried at and below the starting tilt
# (steeper than the latitude is left out: longer shadows, rarely better with crops)
MAX_FIXED_TILT_DEG = 60.0
FALLBACK_FIXED_TILT_DEG = 30.0     # only when the latitude is unknown (placeholder)


def lowest_edge_m(array_config, tilt, array_elevation, row_width_m=DEFAULT_ROW_WIDTH_M,
                  tracker_max_angle_deg=None):
    """Height of the panel's lowest edge above ground (m).

    PV-MAPS `elevation` is the height of the pivot at the top of the post
    (run_singleLocation.mlx diagram), so a row of width W tilted by t has its
    lower edge at elevation - (W/2) sin(t). For trackers this depends on the
    largest rotation angle, which we have not confirmed: None if unknown.
    """
    if array_config == "tracking":
        if tracker_max_angle_deg is None:
            return None
        tilt = tracker_max_angle_deg
    return array_elevation - (row_width_m / 2.0) * math.sin(math.radians(tilt))


def clearance_m(array_config, min_clearance_m=None):
    """Clearance for the lowest panel edge (m): the farmer's equipment height,
    never below the 2.1 m floor; Massachusetts SMART minimum if none is given."""
    if min_clearance_m is None:
        return DEFAULT_CLEARANCE_M[array_config]
    return max(MIN_CLEARANCE_FLOOR_M, float(min_clearance_m))


def required_elevation_m(array_config, tilt, clearance, row_width_m=DEFAULT_ROW_WIDTH_M,
                         tracker_max_angle_deg=None):
    """Lowest pivot height (m) keeping the lowest panel edge at the clearance,
    rounded up to ELEVATION_STEP_M and above half the row width (PV-MAPS).

    Fixed: clearance + (W/2) sin(tilt). Trackers: measured at the horizontal
    position (as in the Massachusetts rule) unless the maximum rotation angle is
    known, then at that angle (as in the Italian guidelines).
    """
    angle = tilt if array_config == "fixed" else (tracker_max_angle_deg or 0.0)
    elev = clearance + (row_width_m / 2.0) * math.sin(math.radians(angle))
    elev = math.ceil(elev / ELEVATION_STEP_M - 1e-9) * ELEVATION_STEP_M
    floor = math.floor((row_width_m / 2.0) / ELEVATION_STEP_M + 1e-9) * ELEVATION_STEP_M + ELEVATION_STEP_M
    return round(max(elev, floor), 2)


def start_tilt_deg(latitude_deg):
    """Starting tilt (degrees) for fixed, equator-facing panels: the site latitude.

    Basis: the optimal tilt of an isolated module rises with latitude
    (Sun, Khan, Deline & Alam, Applied Energy 2018, using the Luque and Hegedus
    handbook relation for monofacial modules); the latitude is the usual first
    approximation. It is not a farm optimum: row-to-row shading and crop light
    change it, so the search tries several tilts around this value.
    """
    return abs(float(latitude_deg))


def tilt_candidates(latitude_deg, offsets=TILT_OFFSETS_DEG, max_tilt=MAX_FIXED_TILT_DEG):
    """Fixed tilts to search: the starting tilt plus offsets, kept within
    [0, max_tilt] and rounded to whole degrees."""
    start = start_tilt_deg(latitude_deg)
    return tuple(float(t) for t in sorted({round(min(max(start + o, 0.0), max_tilt))
                                           for o in offsets}))


def design_types(fixed_tilts=None, include_tracking=True, extra_orientations=False,
                 latitude=None):
    """Design types to search.

    Fixed tilts: `fixed_tilts` if given, else tilt_candidates(latitude), else
    the 30 degree placeholder (latitude unknown).

    Default follows the standard orientation rules (northern hemisphere):
    fixed panels face south (azimuth 180, measured from north as in PV-MAPS);
    single-axis trackers use azimuth 90 (the usual north-south axis, panels
    sweeping east to west; to confirm what azimuth means for tracking in PV-MAPS).
    extra_orientations=True adds fixed east-west (90) and tracking 180, e.g. to
    test whether spreading shade across the field helps the crop.
    """
    if fixed_tilts is None:
        fixed_tilts = (tilt_candidates(latitude) if latitude is not None
                       else (FALLBACK_FIXED_TILT_DEG,))
    types = [{"array_config": "fixed", "azimuth": 180.0, "tilt": t} for t in fixed_tilts]
    if include_tracking:
        types.append({"array_config": "tracking", "azimuth": 90.0, "tilt": 0.0})
    if extra_orientations:
        types += [{"array_config": "fixed", "azimuth": 90.0, "tilt": t} for t in fixed_tilts]
        if include_tracking:
            types.append({"array_config": "tracking", "azimuth": 180.0, "tilt": 0.0})
    return types


def _round_up(pitch):
    return math.ceil(pitch / PITCH_STEP_M - 1e-9) * PITCH_STEP_M


class _Stop(Exception):
    """Ends the pitch search early (target met within tolerance, or run budget used)."""


def _pareto(runs):
    """Runs not beaten on both crop ratio and energy by another run."""
    front = []
    for r in runs:
        dominated = any(o is not r
                        and o["crop_ratio"] >= r["crop_ratio"]
                        and o["energy_mwh_ha"] >= r["energy_mwh_ha"]
                        and (o["crop_ratio"] > r["crop_ratio"]
                             or o["energy_mwh_ha"] > r["energy_mwh_ha"])
                        for o in runs)
        if not dominated:
            front.append(r)
    return sorted(front, key=lambda r: r["crop_ratio"])


def search_designs(evaluate_fn, threshold=0.7, types=None,
                   array_elevation=None, row_width_m=DEFAULT_ROW_WIDTH_M,
                   albedo=DEFAULT_ALBEDO, max_sims_per_type=8, tolerance=0.02,
                   min_clearance_m=None, tracker_max_angle_deg=None, latitude=None):
    """Search design types, fixed tilt and pitch with the simulator.

    evaluate_fn(params) -> dict with at least crop_ratio and energy_mwh_ha
        (and optionally "cached": True when no new simulation was needed).
    threshold: minimum crop ratio, or None for the trade-off set.
    types: design types to search; default design_types(latitude=latitude),
        i.e. several fixed tilts around the latitude plus tracking.
    tolerance: stop refining a type once a simulated pitch gives a crop ratio
        between threshold and threshold + tolerance.
    max_sims_per_type: cap on simulations per design type (including the two
        bracket ends).
    array_elevation: None (default) sets the elevation per design type from
        the clearance (see module docstring). A number fixes it for every type
        (e.g. a real site); then types whose lowest edge is below
        min_clearance_m are skipped before any simulation (listed in `skipped`),
        and trackers with an unknown max angle are kept.
    min_clearance_m: farmer's equipment height (m), or None.
    """
    if array_elevation is not None and array_elevation <= row_width_m / 2:
        raise ValueError(f"array_elevation {array_elevation} m must exceed half the "
                         f"row width ({row_width_m / 2} m)")
    types = types or design_types(latitude=latitude)

    def elevation_for(dt):
        if array_elevation is not None:
            return array_elevation
        return required_elevation_m(dt["array_config"], dt["tilt"],
                                    clearance_m(dt["array_config"], min_clearance_m),
                                    row_width_m, tracker_max_angle_deg)

    skipped = []
    if array_elevation is not None and min_clearance_m is not None:
        kept = []
        for dt in types:
            edge = lowest_edge_m(dt["array_config"], dt["tilt"], array_elevation, row_width_m,
                                 tracker_max_angle_deg)
            if edge is not None and edge < min_clearance_m:
                skipped.append({"type": dt, "lowest_edge_m": round(edge, 2),
                                "reason": f"lowest edge {edge:.2f} m < clearance {min_clearance_m} m"})
            else:
                kept.append(dt)
        types = kept
    p_min = _round_up(MIN_GCR_PITCH_FACTOR * row_width_m)
    started = time.perf_counter()
    runs, new_sims = [], 0

    def run(design_type, pitch):
        nonlocal new_sims
        elev = elevation_for(design_type)
        params = {**design_type, "pitch": float(pitch), "array_elevation": elev,
                  "albedo": albedo, "gs_height": 0.0, "module_height": row_width_m}
        m = evaluate_fn(params)
        new_sims += 0 if m.get("cached") else 1
        edge = lowest_edge_m(params["array_config"], params["tilt"], elev,
                             row_width_m, tracker_max_angle_deg)
        record = {"params": params, "crop_ratio": m["crop_ratio"],
                  "lowest_edge_m": None if edge is None else round(edge, 2),
                  "energy_mwh_ha": m["energy_mwh_ha"], "gcr": m.get("gcr"),
                  "metrics": m}
        runs.append(record)
        return record

    per_type = []
    for dt in types:
        if threshold is None:
            tried = [run(dt, min(max(_round_up(row_width_m / g), p_min), MAX_PITCH_M))
                     for g in TRADEOFF_GCRS]
            per_type.append({"type": dt, "runs": tried, "best": None})
            continue
        tried, by_pitch = [], {}

        def crop_gap(gcr, dt=dt, tried=tried, by_pitch=by_pitch):
            """Simulated crop ratio minus the target, at pitch = row width / GCR
            rounded up to the pitch step."""
            p = min(max(_round_up(row_width_m / gcr), p_min), MAX_PITCH_M)
            if p not in by_pitch:
                if len(tried) >= max_sims_per_type:
                    raise _Stop()
                by_pitch[p] = run(dt, p)
                tried.append(by_pitch[p])
            cr = by_pitch[p]["crop_ratio"]
            if threshold <= cr <= threshold + tolerance:
                raise _Stop()
            return cr - threshold

        gcr_lo, gcr_hi = row_width_m / MAX_PITCH_M, row_width_m / p_min
        try:
            # Bracket: rows as close as allowed (fails) and the widest spacing (passes).
            if crop_gap(gcr_hi) < 0 and crop_gap(gcr_lo) > 0:
                brentq(crop_gap, gcr_lo, gcr_hi, xtol=1e-4, maxiter=200)
        except _Stop:
            pass
        passing = [r for r in tried if r["crop_ratio"] >= threshold]
        best = max(passing, key=lambda r: r["energy_mwh_ha"]) if passing else None
        per_type.append({"type": dt, "runs": tried, "best": best})

    result = {"threshold": threshold, "per_type": per_type, "runs": runs, "skipped": skipped,
              "pareto": _pareto(runs), "new_sims": new_sims,
              "seconds": round(time.perf_counter() - started, 1)}
    if not runs:
        result.update(best=None, passed=False)
    elif threshold is None:
        result.update(best=None, passed=None)
    else:
        candidates = [t["best"] for t in per_type if t["best"]]
        if candidates:
            result.update(best=max(candidates, key=lambda r: r["energy_mwh_ha"]), passed=True)
        else:
            result.update(best=max(runs, key=lambda r: r["crop_ratio"]), passed=False)
    return result
