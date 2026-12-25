"""Run the simulator-driven design search at one site and print the result.

  python -m evaluation.try_search                         # Fargo, threshold from CONFIG
  python -m evaluation.try_search --lat 40.47 --lon -86.99
  python -m evaluation.try_search --threshold none        # trade-off set instead
  python -m evaluation.try_search --elevation 3.5 --tilts 20 30
  python -m evaluation.try_search --all-orientations      # also fixed east-west, tracking 180
"""

import argparse

from evaluation.config import CONFIG
from evaluation.metrics import compute_all
from evaluation.sim_runner import simulate
from services.design_search import design_types, search_designs


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--lat", type=float, default=46.9)
    parser.add_argument("--lon", type=float, default=-96.8)
    parser.add_argument("--threshold", default=str(CONFIG.crop_threshold))
    parser.add_argument("--elevation", type=float, default=None,
                        help="fixed elevation for all types (default: set per type from clearance)")
    parser.add_argument("--clearance", type=float, default=None,
                        help="farmer's equipment height in m (default: Massachusetts SMART minimums)")
    parser.add_argument("--tilts", type=float, nargs="+", default=None,
                        help="fixed tilts to try (default: around the latitude)")
    parser.add_argument("--no-tracking", action="store_true")
    parser.add_argument("--all-orientations", action="store_true",
                        help="also fixed east-west (90) and tracking 180")
    args = parser.parse_args()
    threshold = None if args.threshold.lower() == "none" else float(args.threshold)

    farm = {"farm_id": f"search-{args.lat}-{args.lon}", "lat": args.lat, "lon": args.lon,
            "crop": CONFIG.crop, "sowing_date": "2023-05-01"}

    def evaluate(params):
        run = simulate(farm, params)
        m = compute_all(run["pvmaps_input"], run["pv"], run["crop"])
        print(f"   sim {params['array_config']:8s} az {params['azimuth']:5.0f} "
              f"tilt {params['tilt']:4.0f} pitch {params['pitch']:5.1f} m -> crop ratio "
              f"{m['crop_ratio']:.3f}, {m['energy_mwh_ha']:.0f} MWh/ha "
              f"{'(cached)' if run['cached'] else str(run['seconds']) + ' s'}",
              flush=True)
        return {**m, "cached": run["cached"]}

    types = design_types(fixed_tilts=tuple(args.tilts) if args.tilts else None,
                         include_tracking=not args.no_tracking,
                         extra_orientations=args.all_orientations, latitude=args.lat)
    out = search_designs(evaluate, threshold=threshold, types=types,
                         array_elevation=args.elevation, min_clearance_m=args.clearance)

    print(f"\n===== design search at {args.lat}, {args.lon}, threshold {threshold}, "
          f"elevation {args.elevation or 'from clearance'} ({out['new_sims']} new sims, "
          f"{out['seconds']} s)")
    if threshold is not None:
        for t in out["per_type"]:
            dt, b = t["type"], t["best"]
            label = f"{dt['array_config']}, az {dt['azimuth']:.0f}, tilt {dt['tilt']:.0f}"
            if b:
                print(f"{label:28s} elev {b['params']['array_elevation']:4.2f} m  "
                      f"edge {b['lowest_edge_m'] if b['lowest_edge_m'] is not None else '?'} m  "
                      f"pitch {b['params']['pitch']:5.1f} m  crop ratio "
                      f"{b['crop_ratio']:.3f}  {b['energy_mwh_ha']:.0f} MWh/ha  ({len(t['runs'])} runs)")
            else:
                print(f"{label:28s} no passing pitch found ({len(t['runs'])} runs)")
        b = out["best"]
        print(f"BEST ({'passes' if out['passed'] else 'FAILS'}): {b['params']['array_config']}, "
              f"az {b['params']['azimuth']:.0f}, tilt {b['params']['tilt']:.0f}, "
              f"elev {b['params']['array_elevation']} m, pitch {b['params']['pitch']} m -> crop ratio "
              f"{b['crop_ratio']:.3f}, {b['energy_mwh_ha']:.0f} MWh/ha")
    print("\ntrade-off set (more crop <-> more energy):")
    for r in out["pareto"]:
        p = r["params"]
        print(f"  crop ratio {r['crop_ratio']:.3f}  {r['energy_mwh_ha']:6.0f} MWh/ha  "
              f"{p['array_config']}, az {p['azimuth']:.0f}, pitch {p['pitch']} m")


if __name__ == "__main__":
    main()
