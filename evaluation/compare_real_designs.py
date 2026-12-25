"""Compare real agrivoltaic layouts with our recommendations at the same sites.

For each site in evaluation/real_designs.csv:
  1. simulate the real layout (PV-MAPS + SIMPLE, maize, same weather year as
     the rest of the study) -> its crop ratio and energy per ha;
  2. run the design search under the same constraints (row width, height)
     with the real layout's crop ratio as the threshold -> the most energy we
     find without giving up more crop than the real site does;
  3. run the search at the study threshold (CONFIG.crop_threshold).

What the search is given: coordinates, crop, row width and height (equipment
constraints a farmer would state). What it is never given: the real pitch,
array type or azimuth, or any measured yield.

Caveats: real sites also weigh cost, equipment and research goals; the
crops grown there differ (SIMPLE is calibrated for maize only); some inputs
are placeholders (see the csv `confirmed` and `notes` columns).

  python -m evaluation.compare_real_designs
  python -m evaluation.compare_real_designs --sites uiuc_solar_farm_2
"""

import argparse
import csv
from pathlib import Path

from evaluation.config import CONFIG
from evaluation.metrics import compute_all
from evaluation.sim_runner import simulate
from services.design_search import DEFAULT_ALBEDO, search_designs

SITES_CSV = Path(__file__).resolve().parent / "real_designs.csv"
SOWING_DATE = "2023-05-01"


def load_sites(path=SITES_CSV):
    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        for k in ("lat", "lon", "azimuth", "tilt", "pitch_m", "elevation_m", "row_width_m"):
            r[k] = float(r[k])
    return rows


def real_design(site):
    return {"array_config": site["array_config"], "azimuth": site["azimuth"], "tilt": site["tilt"],
            "pitch": site["pitch_m"], "array_elevation": site["elevation_m"],
            "module_height": site["row_width_m"], "albedo": DEFAULT_ALBEDO, "gs_height": 0.0}


def compare_site(site, simulate_fn=simulate, search_fn=search_designs, study_threshold=None):
    study_threshold = CONFIG.crop_threshold if study_threshold is None else study_threshold
    farm = {"farm_id": site["site_id"], "lat": site["lat"], "lon": site["lon"],
            "crop": CONFIG.crop, "sowing_date": SOWING_DATE}

    def evaluate(params):
        run = simulate_fn(farm, params)
        m = compute_all(run["pvmaps_input"], run["pv"], run["crop"])
        return {**m, "cached": run.get("cached", False)}

    real = evaluate(real_design(site))
    constraints = {"array_elevation": site["elevation_m"], "row_width_m": site["row_width_m"],
                   "latitude": site["lat"]}
    match = search_fn(evaluate, threshold=round(real["crop_ratio"] - 0.005, 3), **constraints)
    study = search_fn(evaluate, threshold=study_threshold, **constraints)
    return {"site": site, "real": real, "match_crop": match, "study": study}


def _fmt(design_params):
    p = design_params
    return f"{p['array_config']}, az {p['azimuth']:.0f}, pitch {p['pitch']:.1f} m"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sites", nargs="+")
    args = parser.parse_args()
    sites = [s for s in load_sites() if not args.sites or s["site_id"] in args.sites]
    rows = []
    for site in sites:
        print(f"\n===== {site['name']} (confirmed: {site['confirmed']})", flush=True)
        out = compare_site(site)
        real, match, study = out["real"], out["match_crop"], out["study"]
        print(f"real layout   {site['array_config']}, pitch {site['pitch_m']} m, height "
              f"{site['elevation_m']} m, row {site['row_width_m']} m -> crop ratio "
              f"{real['crop_ratio']:.3f}, {real['energy_mwh_ha']:.0f} MWh/ha")
        row = {"site_id": site["site_id"], "real_crop_ratio": real["crop_ratio"],
               "real_energy_mwh_ha": real["energy_mwh_ha"]}
        for label, res in (("same crop", match), (f"crop >= {CONFIG.crop_threshold}", study)):
            b = res["best"]
            if not b:
                print(f"search ({label}): no design found")
                continue
            gain = 100 * (b["energy_mwh_ha"] / real["energy_mwh_ha"] - 1)
            print(f"search ({label:>12s}) {_fmt(b['params'])} -> crop ratio {b['crop_ratio']:.3f}, "
                  f"{b['energy_mwh_ha']:.0f} MWh/ha ({gain:+.0f}% energy vs real)"
                  f"{'' if res['passed'] else '  [threshold not reached]'}")
            key = "match" if label == "same crop" else "study"
            row.update({f"{key}_design": _fmt(b["params"]), f"{key}_crop_ratio": b["crop_ratio"],
                        f"{key}_energy_mwh_ha": b["energy_mwh_ha"], f"{key}_energy_gain_pct": round(gain, 1)})
        rows.append(row)

    out_path = CONFIG.results_dir / "real_design_comparison.csv"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.exists():   # keep sites from earlier runs; replace re-run sites
        with open(out_path, newline="") as f:
            earlier = [r for r in csv.DictReader(f)
                       if r["site_id"] not in {row["site_id"] for row in rows}]
        rows = earlier + rows
    fields = sorted({k for r in rows for k in r}, key=lambda k: (k != "site_id", k))
    with open(out_path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    print(f"\nsaved {out_path}")


if __name__ == "__main__":
    main()
