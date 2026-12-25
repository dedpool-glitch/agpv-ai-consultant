"""Recommender experiment: every setup on every farm, results to JSONL.

Setups (CONFIG.setups):
  random            one random valid design (seeded)
  llm_only          today's recommender, no retrieval
  llm_rag           today's recommender with retrieval (the app today)
  consultant        consultant reasoning, one shot
  consultant_check  consultant + simulate-and-revise loop (max 3 rounds)
  search_only       simulator-driven design search, no LLM

Every final design is simulated (PV-MAPS + SIMPLE, cached) and scored with
evaluation.metrics. Site parameters are fixed for every setup (albedo, no
ground sculpting) so differences come from layout only; the LLM's own values
are kept in the row for reference.

Farms come from CONFIG.farms_csv (farm_id, lat, lon, sowing_date) once the
list is agreed; until then a few PLACEHOLDER farms are used.

  python -m evaluation.run_recommender_exp --setups random search_only     # no LLM
  python -m evaluation.run_recommender_exp --farms fargo --repeats 1
  python -m evaluation.run_recommender_exp                                 # everything

Finished (farm, setup, repeat) rows are skipped, so the run can be resumed.
"""

import argparse
import csv
import getpass
import json
import os
import random
import time
import traceback
import zlib
import hashlib
from pathlib import Path

from evaluation.config import CONFIG
from evaluation.metrics import compute_all
from evaluation.sim_runner import simulate, simulate_input
from services.design_search import (DEFAULT_ALBEDO, DEFAULT_ELEVATION_M, DEFAULT_ROW_WIDTH_M,
                                    search_designs)

PLACEHOLDER_FARMS = [   # until the farm list is agreed with Jabir
    {"farm_id": "west_lafayette", "lat": 40.47, "lon": -86.99, "sowing_date": "2023-05-01"},
    {"farm_id": "fargo", "lat": 46.9, "lon": -96.8, "sowing_date": "2023-05-01"},
    {"farm_id": "columbia_mo", "lat": 38.95, "lon": -92.33, "sowing_date": "2023-05-01"},
]
PROFILE = {"user_type": "Farmer/Landowner",
           "solar_experience": "Beginner-I am new to solar farm design.",
           "project_goal": "Keep growing maize and add solar income"}
SITE_FIXED = {"albedo": DEFAULT_ALBEDO, "gs_height": 0.0}
DESIGN_FIELDS = ("array_config", "tilt", "azimuth", "albedo", "pitch", "gs_height", "array_elevation")
LLM_SETUPS = {"llm_only", "llm_rag", "consultant", "consultant_check"}
DETERMINISTIC = {"search_only"}
RULES_FILE = Path(__file__).resolve().parents[1] / "llm" / "project_rules.md"


def rules_version():
    """Short hash of the prompt rules, stored with every row (rules change over time)."""
    return hashlib.sha256(RULES_FILE.read_bytes()).hexdigest()[:10]   # one run is enough; repeats would be identical


def load_farms():
    if CONFIG.farms_csv.exists():
        with open(CONFIG.farms_csv, newline="") as f:
            rows = list(csv.DictReader(f))
        return [{**r, "lat": float(r["lat"]), "lon": float(r["lon"])} for r in rows]
    return list(PLACEHOLDER_FARMS)


def random_design(seed, row_width_m=DEFAULT_ROW_WIDTH_M):
    """A random valid design (validator rules: elevation > W/2, GCR <= 0.67)."""
    rng = random.Random(seed)
    config = rng.choice(["fixed", "tracking"])
    return {"array_config": config,
            "azimuth": rng.choice([90.0, 180.0]),
            "tilt": round(rng.uniform(10, 45), 1) if config == "fixed" else 0.0,
            "pitch": round(rng.uniform(1.5 * row_width_m, 30.0), 1),
            "array_elevation": round(rng.uniform(row_width_m / 2 + 0.2, 5.0), 1),
            **SITE_FIXED}


def as_design(params):
    """LLM questionnaire params -> design dict, with site parameters fixed."""
    design = {k: params[k] for k in DESIGN_FIELDS if k in params}
    for k in ("tilt", "azimuth", "albedo", "pitch", "gs_height", "array_elevation"):
        design[k] = float(design[k])
    return {**design, **SITE_FIXED}


def _farm_for_sim(farm):
    return {**farm, "crop": CONFIG.crop}


def evaluate_design(farm, design, simulate_fn=simulate):
    run = simulate_fn(_farm_for_sim(farm), design)
    m = compute_all(run["pvmaps_input"], run["pv"], run["crop"], threshold=CONFIG.crop_threshold)
    return m, run


def _request(farm, mode, use_rag):
    from llm.recommender_api import RecommendationRequest
    return RecommendationRequest(latitude=farm["lat"], longitude=farm["lon"], crop=CONFIG.crop,
                                 sowing_date=farm["sowing_date"], user_profile=PROFILE,
                                 mode=mode, use_rag=use_rag)


def run_setup(setup, farm, repeat, api_key=None, simulate_fn=simulate, recommend_fn=None,
              check_fn=None, search_fn=search_designs):
    """One (farm, setup, repeat). Returns the row to store (never raises)."""
    started = time.perf_counter()
    row = {"farm_id": farm["farm_id"], "setup": setup, "repeat": repeat,
           "threshold": CONFIG.crop_threshold, "rules_version": rules_version(), "design": None, "llm_params": None,
           "metrics": None, "passes": False, "errors": [], "reasons": None,
           "citations": None, "n_rounds": None, "gen_seconds": None}
    try:
        if setup == "random":
            design = random_design(CONFIG.base_seed + 1000 * repeat + zlib.crc32(farm["farm_id"].encode()) % 997)
        elif setup in ("llm_only", "llm_rag", "consultant"):
            from llm.recommender_api import MODE_CONSULTANT, MODE_CURRENT, recommend
            recommend_fn = recommend_fn or recommend
            mode = MODE_CONSULTANT if setup == "consultant" else MODE_CURRENT
            out = recommend_fn(api_key, _request(farm, mode, use_rag=(setup != "llm_only")))
            row.update(llm_params=out.get("params"), reasons=out.get("reasons"),
                       citations=out.get("citations"), gen_seconds=out.get("gen_seconds"),
                       errors=list(out.get("errors") or []))
            if not out.get("params"):
                return {**row, "seconds": round(time.perf_counter() - started, 1)}
            design = as_design(out["params"])
        elif setup == "consultant_check":
            from llm.recommender_api import MODE_CONSULTANT, recommend_with_check
            check_fn = check_fn or recommend_with_check
            sim_farm = _farm_for_sim(farm)
            out = check_fn(api_key, _request(farm, MODE_CONSULTANT, use_rag=True),
                           simulate_fn=lambda inp: simulate_input(sim_farm, inp),
                           metrics_fn=compute_all, threshold=CONFIG.crop_threshold)
            best = (out.get("check") or {}).get("best")
            row.update(llm_params=best and best["params"], reasons=best and best.get("reasons"),
                       citations=out.get("citations"), gen_seconds=out.get("gen_seconds"),
                       n_rounds=(out.get("check") or {}).get("rounds"),
                       errors=list(out.get("errors") or []))
            if not best:
                return {**row, "seconds": round(time.perf_counter() - started, 1)}
            design = as_design(best["params"])
        elif setup == "search_only":
            def evaluate(params):
                m, run = evaluate_design(farm, params, simulate_fn)
                return {**m, "cached": run.get("cached", False)}
            out = search_fn(evaluate, threshold=CONFIG.crop_threshold,
                            latitude=farm["lat"])
            row["n_rounds"] = len(out["runs"])
            if not out.get("best"):
                return {**row, "seconds": round(time.perf_counter() - started, 1)}
            design = dict(out["best"]["params"])
        else:
            raise ValueError(f"unknown setup {setup!r}")

        metrics, _ = evaluate_design(farm, design, simulate_fn)
        row.update(design=design, metrics=metrics, passes=bool(metrics.get("passes_crop")))
    except Exception as exc:   # keep going; the error is in the row
        row["errors"].append(f"{type(exc).__name__}: {exc}")
        row["traceback"] = traceback.format_exc(limit=3)
    row["seconds"] = round(time.perf_counter() - started, 1)
    return row


def _done(path):
    if not path.exists():
        return set()
    with open(path) as f:
        return {(r["farm_id"], r["setup"], r["repeat"]) for r in map(json.loads, f) if r}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--setups", nargs="+", default=list(CONFIG.setups))
    parser.add_argument("--farms", nargs="+", help="farm ids (default: all)")
    parser.add_argument("--repeats", type=int, default=CONFIG.repeats)
    parser.add_argument("--out", default=str(CONFIG.results_dir / "recommender_runs.jsonl"))
    args = parser.parse_args()

    farms = [f for f in load_farms() if not args.farms or f["farm_id"] in args.farms]
    if not CONFIG.farms_csv.exists():
        print(f"NOTE: {CONFIG.farms_csv.name} not found, using {len(farms)} placeholder farms")
    api_key = None
    if LLM_SETUPS & set(args.setups):
        api_key = os.environ.get("PURDUE_GENAI_KEY") or getpass.getpass("Purdue GenAI key: ")

    out_path = __import__("pathlib").Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    done = _done(out_path)
    for farm in farms:
        for setup in args.setups:
            for repeat in range(1 if setup in DETERMINISTIC else args.repeats):
                if (farm["farm_id"], setup, repeat) in done:
                    continue
                row = run_setup(setup, farm, repeat, api_key=api_key)
                with open(out_path, "a") as f:
                    f.write(json.dumps(row) + "\n")
                m = row["metrics"] or {}
                cr = f"{m['crop_ratio']:.3f}" if m.get("crop_ratio") is not None else "  -  "
                en = f"{m['energy_mwh_ha']:.0f}" if m.get("energy_mwh_ha") is not None else "-"
                print(f"{farm['farm_id']:16s} {setup:17s} r{repeat}  crop ratio {cr}  "
                      f"{en:>5} MWh/ha  {'PASS' if row['passes'] else 'fail'}  "
                      f"{row['seconds']} s{'  ERR ' + row['errors'][0][:80] if row['errors'] else ''}",
                      flush=True)
    print(f"results: {out_path}")


if __name__ == "__main__":
    main()
