"""Check which model run the turn router asks for, across varied phrasings.

Needs a Purdue GenAI Studio key in the PURDUE_GENAI_KEY environment variable
(or pass --api-key). It calls the real model, so run it from your machine.

    python demos/evaluate_crop_routing.py
    python demos/evaluate_crop_routing.py --repeat 3

Expected analysis values: solar, solar_and_crop, crop_open_sky, crop_unspecified.
Expected turn_type is checked too, so a wrong "general_chat" shows up as a miss.
"""

import argparse
import csv
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from llm.consultation_planner import route_conversation_turn


SITE = {"site_location": "Lafayette, Indiana", "latitude": 40.42, "longitude": -86.89}
PV_CROP_RUN = [
    {"role": "user", "content": "Estimate maize yield under panels, sown May 15, 2024."},
    {"role": "assistant", "content": "PV-MAPS estimates 1040 kWh/m. SIMPLE estimates 9.1 t/ha maize with PV."},
]
PENDING_DATE = {"analysis": "solar_and_crop", "crop": "rice", "sowing_date": None}
PENDING_UNSURE = {"analysis": "crop_unspecified", "crop": "rice", "sowing_date": "2024-05-15"}

# (message, history before it, pending request, expected turn_type, expected analysis)
CASES = [
    ("Estimate the maize and solar yield for my farm, sown May 15, 2024", [], None, "run_pvmaps", "solar_and_crop"),
    ("What would the solar output and the soybean yield be if I plant June 1, 2022?", [], None, "run_pvmaps", "solar_and_crop"),
    ("maize yield and panel output please, sown April 20 2023", [], None, "run_pvmaps", "solar_and_crop"),
    ("Estimate rice yield under panels if I sow on May 15, 2024", [], None, "run_pvmaps", "solar_and_crop"),
    ("How would sorghum do in the shade of the array? Sown May 1, 2023", [], None, "run_pvmaps", "solar_and_crop"),
    ("Try it again with the panels facing east-west", PV_CROP_RUN, None, "run_pvmaps", "solar_and_crop"),
    ("Now try azimuth 90 and give me the maize yield too", PV_CROP_RUN, None, "run_pvmaps", "solar_and_crop"),
    ("What if the rows were further apart? Show me both yields", PV_CROP_RUN, None, "run_pvmaps", "solar_and_crop"),
    ("How would soybean do here with no panels? Sown June 1, 2022", [], None, "run_pvmaps", "crop_open_sky"),
    ("Crop yield for rice in open sky, sowing May 15 2024", [], None, "run_pvmaps", "crop_open_sky"),
    ("What yield would maize get without any shade, sown April 20, 2023?", [], None, "run_pvmaps", "crop_open_sky"),
    ("Estimate the sorghum yield", [], None, "run_pvmaps", "crop_unspecified"),
    ("How much maize would I get?", [], None, "run_pvmaps", "crop_unspecified"),
    ("Can you calculate soybean grain yield for May 15, 2024", [], None, "run_pvmaps", "crop_unspecified"),
    ("Just estimate the solar yield for my site", [], None, "run_pvmaps", "solar"),
    ("Run it again with single-axis tracking", [{"role": "assistant", "content": "PV-MAPS estimates 1040 kWh/m with fixed tilt."}], None, "run_pvmaps", "solar"),
    ("What annual energy would panels produce here?", [], None, "run_pvmaps", "solar"),
    ("May 15 2024", [], PENDING_DATE, "run_pvmaps", "solar_and_crop"),
    ("with panels", [], PENDING_UNSURE, "run_pvmaps", "solar_and_crop"),
    ("no panels", [], PENDING_UNSURE, "run_pvmaps", "crop_open_sky"),
    ("Actually, just give me the solar yield", [], PENDING_DATE, "run_pvmaps", "solar"),
    ("What does the SIMPLE model assume about water stress?", [], None, "general_chat", "solar"),
    ("How does shade usually affect maize yield?", [], None, "general_chat", "solar"),
    ("Why did you use that pitch?", PV_CROP_RUN, None, "general_chat", "solar"),
]


def run_cases(api_key, repeat):
    rows = []
    for index, (message, history, pending, want_turn, want_analysis) in enumerate(CASES, start=1):
        for attempt in range(1, repeat + 1):
            conversation = history + [{"role": "user", "content": message}]
            try:
                plan = route_conversation_turn(
                    api_key, latest_user_message=message, location_context=SITE,
                    conversation_history=conversation, pending_crop_request=pending,
                )
                error = ""
            except Exception as exc:  # network or model failure: record, keep going
                plan, error = {}, f"{type(exc).__name__}: {exc}"
            rows.append({
                "case": index, "attempt": attempt, "message": message,
                "expected_turn": want_turn, "got_turn": plan.get("turn_type", ""),
                "expected_analysis": want_analysis, "got_analysis": plan.get("analysis", ""),
                "wants_solar": plan.get("wants_solar_yield", ""),
                "wants_crop": plan.get("wants_crop_yield", ""),
                "panels": plan.get("panels", ""),
                "correct": (plan.get("turn_type") == want_turn
                            and plan.get("analysis") == want_analysis),
                "error": error,
            })
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--api-key", default=os.environ.get("PURDUE_GENAI_KEY"))
    parser.add_argument("--repeat", type=int, default=1, help="runs per phrasing")
    parser.add_argument("--output", default=str(REPO_ROOT / "demos" / "crop_routing_results.csv"))
    args = parser.parse_args()
    if not args.api_key:
        sys.exit("Set PURDUE_GENAI_KEY or pass --api-key.")

    rows = run_cases(args.api_key, args.repeat)
    with open(args.output, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    correct = sum(1 for row in rows if row["correct"])
    print(f"Routing accuracy: {correct}/{len(rows)} = {correct / len(rows):.1%}")
    for row in rows:
        if not row["correct"]:
            print(f"  MISS case {row['case']}: {row['message']!r}\n"
                  f"       expected {row['expected_turn']}/{row['expected_analysis']}, "
                  f"got {row['got_turn']}/{row['got_analysis']} {row['error']}")
    print(f"Wrote {args.output}")


if __name__ == "__main__":
    main()
