"""Check that crop ratio rises steadily with pitch (needed for the pitch search).

Runs one design type at several pitches (PV-MAPS + SIMPLE, ~65 s each, cached)
and prints crop ratio and energy per pitch.

  python -m evaluation.pitch_sweep                          # Fargo, fixed south 30 deg
  python -m evaluation.pitch_sweep --config tracking --tilt 0
  python -m evaluation.pitch_sweep --lat 40.47 --lon -86.99 --pitches 8 12 16 20
"""

import argparse
import csv

from evaluation.config import CONFIG
from evaluation.metrics import compute_all
from evaluation.sim_runner import simulate


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--lat", type=float, default=46.9)
    parser.add_argument("--lon", type=float, default=-96.8)
    parser.add_argument("--config", default="fixed", choices=["fixed", "tracking"])
    parser.add_argument("--azimuth", type=float, default=180.0)
    parser.add_argument("--tilt", type=float, default=30.0)
    parser.add_argument("--elevation", type=float, default=3.0)
    parser.add_argument("--albedo", type=float, default=0.25)
    parser.add_argument("--pitches", type=float, nargs="+",
                        default=[8.0, 11.0, 14.5, 18.0, 22.0, 26.0])
    args = parser.parse_args()

    farm = {"farm_id": f"sweep-{args.lat}-{args.lon}", "lat": args.lat, "lon": args.lon,
            "crop": CONFIG.crop, "sowing_date": "2023-05-01"}
    rows = []
    print(f"{args.config}, az {args.azimuth}, tilt {args.tilt}, elev {args.elevation} m, "
          f"albedo {args.albedo} "
          f"at {args.lat}, {args.lon}")
    print(f"{'pitch':>6} {'GCR':>5} {'crop ratio':>10} {'MWh/ha':>7} {'s':>6}")
    for pitch in sorted(args.pitches):
        design = {"array_config": args.config, "azimuth": args.azimuth, "tilt": args.tilt,
                  "pitch": pitch, "array_elevation": args.elevation,
                  "albedo": args.albedo, "gs_height": 0.0}
        run = simulate(farm, design)
        m = compute_all(run["pvmaps_input"], run["pv"], run["crop"])
        rows.append({"pitch": pitch, **m, "seconds": run["seconds"], "cached": run["cached"]})
        print(f"{pitch:6.1f} {m['gcr']:5.2f} {m['crop_ratio']:10.3f} "
              f"{m['energy_mwh_ha']:7.0f} {'cached' if run['cached'] else run['seconds']:>6}")

    crs = [r["crop_ratio"] for r in rows]
    drops = [(rows[i]["pitch"], rows[i + 1]["pitch"]) for i in range(len(crs) - 1)
             if crs[i + 1] < crs[i] - 0.005]
    print("\ncrop ratio rises with pitch: " + ("YES" if not drops else f"NO, drops between {drops}"))

    out = CONFIG.results_dir / f"pitch_sweep_{args.config}_{args.lat}_{args.lon}_alb{args.albedo}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"saved {out}")


if __name__ == "__main__":
    main()
