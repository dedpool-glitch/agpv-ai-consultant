"""Smoke test: one farm, current mode vs consultant mode, side by side.

  python -m evaluation.try_recommender            # recommend only (~1 min)
  python -m evaluation.try_recommender --simulate # also run PV-MAPS + SIMPLE (~2 min each)
  python -m evaluation.try_recommender --check    # consultant + check loop (up to 3 sims)
"""

import argparse
import getpass
import json
import os

from evaluation.metrics import compute_all
from evaluation.sim_runner import simulate
from llm.recommender_api import RecommendationRequest, recommend

FARM = {"farm_id": "try-west-lafayette", "lat": 40.47, "lon": -86.99,
        "sowing_date": "2023-05-01", "crop": "maize"}
PROFILE = {"user_type": "Farmer/Landowner",
           "solar_experience": "Beginner-I am new to solar farm design.",
           "project_goal": "Keep growing maize and add solar income"}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--simulate", action="store_true")
    parser.add_argument("--lat", type=float, help="try another site (default West Lafayette)")
    parser.add_argument("--lon", type=float)
    parser.add_argument("--modes", nargs="+", default=["current", "consultant"])
    parser.add_argument("--check", action="store_true", help="consultant + check-and-revise loop")
    parser.add_argument("--rounds", type=int, default=3)
    args = parser.parse_args()
    if args.lat is not None and args.lon is not None:
        FARM.update(lat=args.lat, lon=args.lon, farm_id=f"try-{args.lat}-{args.lon}")
    api_key = os.getenv("PURDUE_GENAI_KEY") or getpass.getpass("Purdue GenAI key: ")

    if args.check:
        run_check(api_key, args.rounds)
        return
    for mode in args.modes:
        request = RecommendationRequest(latitude=FARM["lat"], longitude=FARM["lon"],
                                        crop=FARM["crop"], sowing_date=FARM["sowing_date"],
                                        user_profile=PROFILE, mode=mode)
        out = recommend(api_key, request)
        print(f"\n===== {mode} ({out['gen_seconds']} s)")
        print("errors:", out["errors"])
        print("params:", json.dumps(out["params"]))
        for name, reason in out["reasons"].items():
            cites = (out.get("citations") or {}).get(name)
            print(f"  {name}: {reason}" + (f"  {cites}" if cites else ""))
        if mode == "consultant":
            print("assessment:", json.dumps(out["consultant"]["assessment"], indent=1))
            print("own searches:", out["consultant"]["own_queries"])
            bad = {k: v["invalid"] for k, v in out["citation_check"].items() if v["invalid"]}
            print("invalid citations:", bad or "none")
            if out.get("repaired"):
                print("repaired after:", out["consultant"].get("repair_errors"))
        if out["params"]:
            from evaluation.metrics import gcr
            print(f"GCR: {gcr(out['pvmaps_input']['module']['height'], out['params']['pitch']):.2f}")
        if args.simulate and out["pvmaps_input"]:
            design = {"array_config": out["params"]["array_config"], "tilt": out["params"]["tilt"],
                      "azimuth": out["params"]["azimuth"], "albedo": out["params"]["albedo"],
                      "pitch": out["params"]["pitch"], "gs_height": out["params"]["gs_height"],
                      "array_elevation": out["params"]["array_elevation"]}
            run = simulate(FARM, design)
            print("metrics:", compute_all(run["pvmaps_input"], run["pv"], run["crop"]))


def run_check(api_key, rounds):
    from evaluation.config import CONFIG
    from evaluation.sim_runner import simulate_input
    from llm.recommender_api import recommend_with_check
    request = RecommendationRequest(latitude=FARM["lat"], longitude=FARM["lon"],
                                    crop=FARM["crop"], sowing_date=FARM["sowing_date"],
                                    user_profile=PROFILE, mode="consultant")
    out = recommend_with_check(api_key, request,
                               simulate_fn=lambda pvmaps_input: simulate_input(FARM, pvmaps_input),
                               metrics_fn=compute_all, threshold=CONFIG.crop_threshold,
                               max_rounds=rounds)
    check = out["check"]
    print(f"\n===== consultant + check loop at {FARM['lat']}, {FARM['lon']} "
          f"({check['rounds']} rounds, {check['loop_seconds']} s)")
    for h in check["history"]:
        p, m = h["params"], h["metrics"]
        print(f"round {h['round']}: {p['array_config']}, az {p['azimuth']}, tilt {p['tilt']}, "
              f"pitch {p['pitch']} m, elev {p['array_elevation']} m -> crop ratio "
              f"{m['crop_ratio']:.2f}, energy {m['energy_mwh_ha']:.0f} MWh/ha, GCR {m['gcr']:.2f}")
        print(f"   pitch reason: {(h.get('reasons') or {}).get('pitch')}")
    best = check["best"]
    if best:
        print(f"BEST (round {best['round']}, {'passes' if check['passed'] else 'FAILS'}): "
              f"crop ratio {best['metrics']['crop_ratio']:.2f}, "
              f"energy {best['metrics']['energy_mwh_ha']:.0f} MWh/ha")


if __name__ == "__main__":
    main()
