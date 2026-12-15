"""Check-and-revise loop: simulate the recommended design, show the LLM the
results, let it revise, and keep the best design that protects the crop.

Each round:
  1. simulate the current design (PV-MAPS + SIMPLE)
  2. compute crop ratio, energy per ha, GCR, specific yield
  3. if rounds remain, send the results back with a short instruction:
     - failed the crop threshold -> change something that lets in more light
     - passed with a large margin -> try something that adds energy
     - passed narrowly -> stop
The loop also stops if a revision repeats a design already simulated.
Selection: among designs that pass, the highest energy per ha; if none pass,
the highest crop ratio (reported as failing).

Everything that needs the simulator or the LLM is injected, so this module has
no dependency on MATLAB, Streamlit or GenAI Studio.
"""

import json

FEEDBACK_PROMPT = """Simulation results for your last design:
{results}

The crop threshold is a crop ratio of at least {threshold}.
{instruction}
Change only what this needs; you may change array_config, azimuth, tilt, pitch
or array_elevation. Keep values the user set. Reply with the complete JSON in the
same format as before, with updated justifications and citations."""

STOP_MARGIN = 0.05  # passing by less than this counts as "narrow": stop


def instruction_for(crop_ratio, threshold, rounds_left):
    if crop_ratio is None:
        return None
    if crop_ratio < threshold:
        return ("The design FAILED the crop threshold. Revise it so more light "
                "reaches the crop (for example wider pitch, a higher array, or a "
                "different array type or azimuth).")
    if crop_ratio - threshold >= STOP_MARGIN and rounds_left > 0:
        return ("The design passed with margin. Try a revision that produces more "
                "energy while still passing (for example a narrower pitch or tracking).")
    return None  # narrow pass: good enough, stop


def best_design(history, threshold):
    passing = [h for h in history if h["metrics"].get("crop_ratio") is not None
               and h["metrics"]["crop_ratio"] >= threshold]
    if passing:
        return max(passing, key=lambda h: h["metrics"]["energy_mwh_ha"]), True
    scored = [h for h in history if h["metrics"].get("crop_ratio") is not None]
    if not scored:
        return None, False
    return max(scored, key=lambda h: h["metrics"]["crop_ratio"]), False


def check_and_revise(first, simulate_fn, metrics_fn, revise_fn, threshold, max_rounds=3):
    """Run the loop.

    first:        recommend() result for the initial design (needs params, pvmaps_input, raw)
    simulate_fn:  params -> run dict with pvmaps_input, pv, crop (sim_runner.simulate shape)
    metrics_fn:   (pvmaps_input, pv, crop) -> metrics dict (evaluation.metrics.compute_all)
    revise_fn:    (raw_json, feedback_text) -> new recommend()-like result, or None
    Returns {"best", "passed", "history", "rounds"}.
    """
    history = []
    seen = set()
    current = first
    for round_no in range(1, max_rounds + 1):
        if not current or not current.get("params"):
            break
        signature = json.dumps(current["params"], sort_keys=True)
        if signature in seen:  # the LLM proposed a design it already tried: stop
            break
        seen.add(signature)
        run = simulate_fn(current["params"])
        metrics = metrics_fn(run["pvmaps_input"], run["pv"], run["crop"])
        history.append({"round": round_no, "params": current["params"],
                        "reasons": current.get("reasons"), "metrics": metrics,
                        "sim_seconds": run.get("seconds"), "cached": run.get("cached")})
        instruction = instruction_for(metrics.get("crop_ratio"), threshold,
                                      rounds_left=max_rounds - round_no)
        if instruction is None or round_no == max_rounds:
            break
        shown = {k: (round(v, 3) if isinstance(v, float) else v) for k, v in metrics.items()
                 if k in ("crop_ratio", "energy_mwh_ha", "gcr", "specific_yield_kwh_kwp")}
        feedback = FEEDBACK_PROMPT.format(results=json.dumps(shown, indent=1),
                                          threshold=threshold, instruction=instruction)
        current = revise_fn(current.get("raw"), feedback)
    best, passed = best_design(history, threshold)
    return {"best": best, "passed": passed, "history": history, "rounds": len(history)}
