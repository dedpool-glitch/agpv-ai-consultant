"""Resolve crop simulation inputs from a Guided conversation."""

from datetime import date, datetime
import re

from models.simple.crops import CROP_FILES


_DATE_PATTERNS = (
    (r"\b\d{4}-\d{1,2}-\d{1,2}\b", "%Y-%m-%d"),
    (r"\b\d{4}/\d{1,2}/\d{1,2}\b", "%Y/%m/%d"),
    (r"\b\d{1,2}/\d{1,2}/\d{4}\b", "%m/%d/%Y"),
    (r"\b(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},?\s+\d{4}\b", None),
    (r"\b\d{1,2}\s+(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{4}\b", None),
)


CROP_ANALYSES = ("crop_open_sky", "solar_and_crop")
PANEL_VALUES = ("with", "without", "unspecified")


def planner_flag(value):
    """Read a boolean the planner returned, tolerating "true"/"false" strings."""
    if isinstance(value, bool):
        return value
    return str(value).strip().casefold() == "true"


def planner_panels(value):
    value = str(value or "").strip().casefold()
    return value if value in PANEL_VALUES else "unspecified"


def derive_analysis(wants_solar, wants_crop, panels, pending_analysis=None, continuing=False):
    """Choose the run type from what the user wants, not from their wording.

    The planner reports what was asked for; this one fixed rule decides which
    models that requires. A solar number alongside a crop number only makes
    sense with panels over the crop, so that is PV + crop.
    """
    if not (wants_crop or continuing):
        return "solar"
    if panels == "without":
        return "crop_open_sky"
    if wants_solar or panels == "with":
        return "solar_and_crop"
    if pending_analysis in CROP_ANALYSES:
        return pending_analysis
    return "crop_unspecified"


def parse_sowing_date(value):
    if isinstance(value, date):
        return value
    text = str(value or "").strip()
    for pattern, fmt in _DATE_PATTERNS:
        match = re.search(pattern, text, re.IGNORECASE)
        if not match:
            continue
        candidate = match.group().replace(",", "")
        formats = (fmt,) if fmt else ("%B %d %Y", "%d %B %Y")
        for date_format in formats:
            try:
                return datetime.strptime(candidate, date_format).date()
            except ValueError:
                pass
    return None


def resolve_crop_inputs(message, plan, pending=None):
    pending = pending or {}
    text = str(message or "")
    crop_names = "|".join(re.escape(name) for name in CROP_FILES)
    crop_match = re.search(rf"\b(?:{crop_names})\b", text, re.IGNORECASE)
    crop = (crop_match.group().lower() if crop_match else None)
    if crop is None:
        candidate = str(plan.get("crop") or "").lower()
        crop = pending.get("crop") or (candidate if candidate in CROP_FILES else None)
    sowing_date = (parse_sowing_date(text) or parse_sowing_date(pending.get("sowing_date"))
                   or parse_sowing_date(plan.get("sowing_date")))
    return {"crop": crop, "sowing_date": sowing_date.isoformat() if sowing_date else None}


def is_crop_continuation(plan, pending, message_inputs):
    """True when a pending crop request is still being answered, not dropped.

    The planner is asked to keep wants_crop_yield true while a crop request is
    pending; this also accepts replies that simply supply the missing crop,
    date, location, or panel context. It is false when the user switched to a
    solar-only request.
    """
    if not pending:
        return False
    if plan.get("turn_type") == "general_chat":
        # A question (for example about the crop model) must be answered, not
        # mistaken for an answer to the pending crop request.
        return False
    wants_solar = planner_flag(plan.get("wants_solar_yield"))
    wants_crop = planner_flag(plan.get("wants_crop_yield"))
    if wants_crop:
        return True
    if wants_solar:
        return False
    return bool(
        message_inputs.get("crop") or message_inputs.get("sowing_date")
        or plan.get("mentioned_location") or planner_panels(plan.get("panels")) != "unspecified"
    )


def resolve_crop_analysis(plan, pending=None, continuing=False):
    """Run type for this turn, derived from what the planner says was asked."""
    pending = pending or {}
    return derive_analysis(
        planner_flag(plan.get("wants_solar_yield")),
        planner_flag(plan.get("wants_crop_yield")),
        planner_panels(plan.get("panels")),
        pending.get("analysis"),
        continuing,
    )
