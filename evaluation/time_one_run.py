"""Time one PV + crop simulation and one PV-only simulation.

Run from the repo root on the machine with MATLAB:
    python -m evaluation.time_one_run

The timings decide how large the design grid and the experiment can be.
Caching is off here so the real cost is measured.
"""

from evaluation.metrics import compute_all
from evaluation.sim_runner import MODE_PV_AND_CROP, MODE_PV_ONLY, simulate

# West Lafayette, IN (near Purdue ACRE), maize sown May 1.
FARM = {"farm_id": "timing-test", "lat": 40.47, "lon": -86.99,
        "sowing_date": "2023-05-01", "crop": "maize"}
DESIGN = {"array_config": "tracking", "azimuth": 90, "pitch": 11.0,
          "array_elevation": 3.0}  # everything else = PV-MAPS defaults


def main():
    for mode in (MODE_PV_ONLY, MODE_PV_AND_CROP):
        run = simulate(FARM, DESIGN, mode=mode, use_cache=False)
        print(f"{mode}: {run['seconds']:.1f} s")
        print("  metrics:", compute_all(run["pvmaps_input"], run["pv"], run["crop"]))
    print("Paste both lines back into the chat.")


if __name__ == "__main__":
    main()
