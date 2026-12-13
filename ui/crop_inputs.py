"""Show exactly what went into a SIMPLE crop estimate, for every run type."""

from datetime import date


NASA_WEATHER = "NASA POWER daily weather (mean and maximum temperature, solar radiation)"
PV_LIGHT = (
    "PV-MAPS modeled ground light under the array (one representative day per "
    "month, repeated across that month)"
)
OPEN_SKY_LIGHT = "NASA POWER daily surface solar radiation, no PV shade"


def _site(run):
    location = run.get("location_context") or {}
    address = location.get("confirmed_address") or location.get("site_location")
    if address:
        return address
    inputs = run.get("input") or {}
    if inputs.get("lat") is not None and inputs.get("lon") is not None:
        return f"Latitude {inputs['lat']:.2f}, longitude {inputs['lon']:.2f}"
    return "Not recorded"


def crop_input_rows(run):
    """Rows describing the crop model's inputs; values come from the saved run."""
    crop = run.get("crop_result") or {}
    if not crop:
        return []
    with_pv = run.get("analysis") != "crop_open_sky"
    sowing = crop.get("sowing_date")
    weather_year = date.fromisoformat(sowing).year if sowing else None
    rows = [
        {"Input": "Run type",
         "Value": "Crop yield with PV shade" if with_pv else "Crop yield without PV (open sky)"},
        {"Input": "Site", "Value": _site(run)},
        {"Input": "Crop", "Value": str(crop.get("crop", "Not recorded")).title()},
        {"Input": "Sowing date", "Value": sowing or "Not recorded"},
        {"Input": "Weather", "Value": NASA_WEATHER + (f", {weather_year}" if weather_year else "")},
        {"Input": "Sunlight reaching the crop", "Value": PV_LIGHT if with_pv else OPEN_SKY_LIGHT},
    ]
    if with_pv:
        rows.append({"Input": "Panel setup",
                     "Value": "See the PV configuration table in this result"})
    return rows


def render_crop_inputs(run):
    import streamlit as st

    rows = crop_input_rows(run)
    if not rows:
        return
    with st.expander("Crop inputs", expanded=False):
        st.dataframe(rows, hide_index=True, use_container_width=True)
        st.caption("These are the inputs submitted to the SIMPLE crop model for this run.")
