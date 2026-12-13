"""
Structured context for the PV configuration recommender.

Two small, pure helpers:

- build_run_context: the plain facts about what is about to be simulated
  (analysis type, crop, sowing date, project goal), passed to the recommender
  explicitly instead of leaving it to infer them from chat text.
- build_retrieval_queries / merge_retrieved_chunks: design-oriented research
  lookups (spacing and clearance, array configuration, albedo) instead of
  searching the raw chat message alone.
"""

RECOMMENDATION_CONTEXT_LIMIT = 6


def build_run_context(crop=None, sowing_date=None, user_profile=None):
    context = {"analysis": "solar_and_crop" if crop else "solar"}
    if crop:
        context["crop"] = crop
        if sowing_date is not None:
            context["sowing_date"] = (
                sowing_date.isoformat()
                if hasattr(sowing_date, "isoformat")
                else str(sowing_date)
            )
    goal = (user_profile or {}).get("project_goal")
    if goal:
        context["project_goal"] = goal
    return context


def build_retrieval_queries(run_context, latest_user_message=None):
    crop = (run_context or {}).get("crop")
    subject = f"{crop} agrivoltaic" if crop else "agrivoltaic"
    queries = [
        f"{subject} row spacing pitch and panel elevation for crop shading "
        "and farm machinery clearance",
        f"{subject} array configuration vertical east-west bifacial versus "
        "tracking versus fixed tilt energy yield",
        "bifacial module ground albedo effect on rear-side gain",
    ]
    if latest_user_message:
        queries.append(latest_user_message)
    return queries


def _chunk_key(chunk):
    if chunk.get("id") is not None:
        return chunk["id"]
    metadata = chunk.get("metadata") or {}
    return (
        metadata.get("title"),
        metadata.get("page"),
        (chunk.get("text") or "")[:120],
    )


def merge_retrieved_chunks(results_per_query, limit=RECOMMENDATION_CONTEXT_LIMIT):
    """
    Interleave the results of several queries so each query contributes,
    dropping duplicate chunks, and stop at `limit` chunks.
    """
    merged = []
    seen = set()
    depth = max((len(results) for results in results_per_query), default=0)
    for position in range(depth):
        for results in results_per_query:
            if position >= len(results):
                continue
            chunk = results[position]
            key = _chunk_key(chunk)
            if key in seen:
                continue
            seen.add(key)
            merged.append(chunk)
            if len(merged) >= limit:
                return merged
    return merged
