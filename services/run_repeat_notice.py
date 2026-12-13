"""Tell the user when a new run repeats an earlier one instead of changing it."""


def find_identical_run(earlier_runs, pvmaps_input):
    """Return the 1-based number of the latest earlier run with the same PV input."""
    for number in range(len(earlier_runs), 0, -1):
        if earlier_runs[number - 1].get("input") == pvmaps_input:
            return number
    return None


def repeat_notice(earlier_run, number, crop=None, sowing_date=None):
    """Plain-language note appended to the explanation of a repeated PV setup."""
    previous_crop = earlier_run.get("crop_result") or {}
    sowing = sowing_date.isoformat() if hasattr(sowing_date, "isoformat") else sowing_date
    same_crop = (
        (crop is None and not previous_crop)
        or (crop is not None and previous_crop.get("crop") == crop
            and previous_crop.get("sowing_date") == sowing)
    )
    if same_crop:
        return (
            f" Note: this run uses exactly the same setup as run {number}, so the "
            "results match it. Nothing in the request changed the array. To "
            "compare, name a setting to change, for example azimuth 90 or 180, "
            "tilt, or tracking."
        )
    return (
        f" Note: the PV setup is identical to run {number}, so the solar results "
        "match it. Only the crop settings differ."
    )
