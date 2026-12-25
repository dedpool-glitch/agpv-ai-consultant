"""Check the farm coordinates in farms_draft.csv against a geocoder.

The coordinates are town centres typed from memory (about 0.05 deg); NASA POWER
weather is on a 0.5 deg grid, so small differences do not matter. This script
flags any farm whose coordinates are more than 0.2 deg from the geocoded town.

    python -m evaluation.check_farm_coords
"""

import csv
import time
from pathlib import Path

from services.location_geocoder import geocode_location

FARMS = Path(__file__).resolve().parent / "farms_draft.csv"
TOLERANCE_DEG = 0.2


def main():
    with open(FARMS, newline="") as f:
        farms = list(csv.DictReader(f))
    bad = 0
    for farm in farms:
        query = f"{farm['place']}, {farm['state']}, USA"
        try:
            loc = geocode_location(query)
        except (RuntimeError, ValueError) as error:   # service down or town not found: report, keep going
            print(f"{farm['farm_id']:28s} lookup failed: {error}")
            continue
        time.sleep(1.1)                     # Nominatim allows about one request per second
        lat, lon = loc["latitude"], loc["longitude"]
        dlat, dlon = float(farm["lat"]) - lat, float(farm["lon"]) - lon
        flag = "CHECK" if max(abs(dlat), abs(dlon)) > TOLERANCE_DEG else "ok"
        bad += flag == "CHECK"
        print(f"{farm['farm_id']:28s} file {farm['lat']:>6}, {farm['lon']:>8}  "
              f"geocoder {lat:7.2f}, {lon:8.2f}  {flag}")
    print(f"\n{bad} farm(s) to check")


if __name__ == "__main__":
    main()
