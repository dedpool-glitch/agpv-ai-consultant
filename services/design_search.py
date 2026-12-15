"""Simulator-driven design search (no LLM, no Streamlit).

Idea (checked with a pitch sweep at Fargo, 2026-12-15): each panel row takes
away a roughly fixed amount of crop light, so

    crop_ratio ~= 1 - k / pitch          (k = "shade per row", in metres)
    energy/ha  ~= e / pitch

For each design type (array type, azimuth, tilt), one simulation gives k,
the rule gives the narrowest pitch that meets the crop threshold, and a second
simulation checks it. If the rule misses, the next guess stays inside the
known fail/pass bracket (bisection fallback), so the search still works if the
curve bends.

The threshold is an input. With threshold=None the search samples a few
pitches per type and returns the trade-off set (Pareto front: designs where
you cannot get more energy without losing crop ratio).

Fixed by code, not chosen by anyone: albedo (site property), gs_height = 0,
panel model (default). Array elevation comes from the caller (the farmer's
equipment height; placeholder default until the lab confirms one).
"""

import math
import time

DEFAULT_ALBEDO = 0.25
DEFAULT_ROW_WIDTH_M = 4.8          # default PV-MAPS module.height (row width)
DEFAULT_ELEVATION_M = 3.0          # placeholder until Jabir confirms equipment height
START_GCR = 0.33                   # first pitch tried for each type
MIN_GCR_PITCH_FACTOR = 1.5         # narrowest pitch allowed = 1.5 x row width (GCR 0.67)
MAX_PITCH_M = 40.0
PITCH_STEP_M = 0.5                 # round pitches so runs are reusable from the cache
TRADEOFF_GCRS = (0.4, 0.3, 0.2)    # sampled per type when there is no threshold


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


def design_types(fixed_tilts=(30.0,), include_tracking=True, extra_orientations=False):
    """Design types to search.

    Default follows the standard orientation rules (northern hemisphere):
    fixed panels face south (azimuth 180, measured from north as in PV-MAPS);
    single-axis trackers use azimuth 90 (the usual north-south axis, panels
    sweeping east to west; to confirm what azimuth means for tracking in PV-MAPS).
    extra_orientations=True adds fixed east-west (90) and tracking 180, e.g. to
    test whether spreading shade across the field helps the crop.
    """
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


def _rule_pitch(points, threshold):
    """Pitch where 1 - k/pitch = threshold, with k from the run closest to it."""
    p, cr = min(points, key=lambda pc: abs(pc[1] - threshold))
    k = (1.0 - cr) * p
    return k / (1.0 - threshold) if k > 0 else None


def _next_pitch(points, threshold, p_min, p_max):
    """Rule estimate, kept strictly inside the fail/pass bracket when there is one."""
    fails = [p for p, cr in points if cr < threshold]
    passes = [p for p, cr in points if cr >= threshold]
    lo = max(fails) if fails else p_min
    hi = min(passes) if passes else p_max
    guess = _rule_pitch(points, threshold)
    if guess is None or not (lo < guess < hi):
        guess = (lo + hi) / 2.0
    return min(max(_round_up(guess), p_min), p_max)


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
                   array_elevation=DEFAULT_ELEVATION_M, row_width_m=DEFAULT_ROW_WIDTH_M,
                   albedo=DEFAULT_ALBEDO, max_sims_per_type=3, tolerance=0.02,
                   min_clearance_m=None, tracker_max_angle_deg=None):
    """Search design types and pitch with the simulator.

    evaluate_fn(params) -> dict with at least crop_ratio and energy_mwh_ha
        (and optionally "cached": True when no new simulation was needed).
    threshold: minimum crop ratio, or None for the trade-off set.
    tolerance: stop refining a type once a passing pitch is within this of
        the threshold.
    min_clearance_m: farmer's equipment height. Types whose lowest panel edge
        is below it are skipped before any simulation (listed in `skipped`).
        Trackers with an unknown max angle are kept but flagged.
    """
    if array_elevation <= row_width_m / 2:
        raise ValueError(f"array_elevation {array_elevation} m must exceed half the "
                         f"row width ({row_width_m / 2} m)")
    types = types or design_types()
    skipped = []
    if min_clearance_m is not None:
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
        params = {**design_type, "pitch": float(pitch), "array_elevation": array_elevation,
                  "albedo": albedo, "gs_height": 0.0}
        m = evaluate_fn(params)
        new_sims += 0 if m.get("cached") else 1
        edge = lowest_edge_m(params["array_config"], params["tilt"], array_elevation,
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
        tried = [run(dt, min(max(_round_up(row_width_m / START_GCR), p_min), MAX_PITCH_M))]
        while len(tried) < max_sims_per_type:
            passing = [r for r in tried if r["crop_ratio"] >= threshold]
            if passing and min(r["crop_ratio"] for r in passing) - threshold <= tolerance:
                break
            points = [(r["params"]["pitch"], r["crop_ratio"]) for r in tried]
            nxt = _next_pitch(points, threshold, p_min, MAX_PITCH_M)
            if nxt in {p for p, _ in points}:
                break                       # bracket closed at the pitch step
            tried.append(run(dt, nxt))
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
