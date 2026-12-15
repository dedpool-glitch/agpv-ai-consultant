"""Consultant-style recommender: assess the site, choose searches, then pick
each parameter with a reason and a citation.

Steps
1. Assess (LLM): site summary, deciding constraint, priorities, 3-5 searches,
   missing inputs, assumptions.
2. Retrieve: run the LLM's own searches (plus the default design queries) on
   the app's research library.
3. Recommend (LLM): 8 parameters, each with a reason and citations to numbered
   excerpts [E#] or project rules [R#].
Validation is done by the caller (llm/recommender_api.py), as for current mode.

The LLM call is injectable (`llm_fn(messages) -> str`) for tests and other models.
"""

import json
import re
from pathlib import Path

from llm.consultant_prompts import ASSESS_PROMPT, RECOMMEND_PROMPT

RULES_PATH = Path(__file__).with_name("project_rules.md")
MAX_SEARCHES = 5
EXCERPT_LIMIT = 8
RULE_IDS = tuple(f"R{i}" for i in range(1, 9))


def design_arithmetic(row_width_m, config):
    """Numbers the LLM must respect, computed in code (not left to the LLM)."""
    lines = [
        f"- Row width (module height in PV-MAPS): {row_width_m:g} m.",
        f"- Minimum array_elevation: more than {row_width_m / 2:g} m.",
        f"- Ground coverage ratio = {row_width_m:g} / pitch.",
    ]
    for gcr_value in (0.5, 0.4, 0.33, 0.25, 0.2):
        lines.append(f"  - pitch {row_width_m / gcr_value:.1f} m gives GCR {gcr_value:g}")
    lines.append("- These are reference points, not targets; choose for this site.")
    if config.gcr_cap:
        lines.append(f"- Hard cap: pitch must be at least {row_width_m / config.gcr_cap:.1f} m.")
    return "\n".join(lines)


def row_width_for(panel_model="default values"):
    from services.panel_specs import get_panel_specs
    return float(get_panel_specs(panel_model or "default values")["module_height"])


def project_rules(config=None, row_width_m=None):
    """The rules text with thresholds and design arithmetic filled in."""
    if config is None:
        from evaluation.config import CONFIG as config
    if row_width_m is None:
        row_width_m = row_width_for()
    cap = (f"Never exceed a ground coverage ratio of {config.gcr_cap}."
           if config.gcr_cap else "No hard cap is set.")
    text = RULES_PATH.read_text(encoding="utf-8")
    body = text.split("\n\n", 2)[-1]  # drop the title and the authorship note
    return (body.replace("{crop_threshold}", str(config.crop_threshold))
                .replace("{gcr_warn}", str(config.gcr_warn))
                .replace("{gcr_cap_rule}", cap)
                .replace("{design_arithmetic}", design_arithmetic(row_width_m, config)))


def _parse(reply):
    from llm.json_utils import parse_json_response
    text = re.sub(r"<think>.*?</think>", "", str(reply or ""), flags=re.S)
    parsed = parse_json_response(text)
    return parsed if isinstance(parsed, dict) else None


def _facts(request, state, run_context):
    return {
        "location": {"latitude": request.latitude, "longitude": request.longitude},
        "run_context": run_context,
        "user_profile": request.user_profile,
        "current_pvmaps_state (user-set values are not null)": state,
        "latest_user_message": request.latest_user_message,
    }


def number_excerpts(chunks):
    """[(id, chunk)] with ids E1..En, and the text block shown to the LLM."""
    numbered = [(f"E{i}", c) for i, c in enumerate(chunks[:EXCERPT_LIMIT], 1)]
    lines = []
    for eid, chunk in numbered:
        meta = chunk.get("metadata") or {}
        lines.append(f"[{eid}] {meta.get('title')} (p. {meta.get('page')}): {chunk.get('text')}")
    return numbered, "\n\n".join(lines) or "(no excerpts found)"


def check_citations(citations, excerpt_ids, n_assumptions=0):
    """Sort cited ids per parameter into evidence (E#), rules (R#),
    assumptions (A#, must exist) and invalid (anything else)."""
    excerpt_ids = set(excerpt_ids)
    assumption_ids = {f"A{i}" for i in range(1, n_assumptions + 1)}
    report = {}
    for name, cited in (citations or {}).items():
        cited = [str(c).strip("[] ") for c in (cited or [])]
        report[name] = {
            "evidence": [c for c in cited if c in excerpt_ids],
            "rules": [c for c in cited if c in RULE_IDS],
            "assumptions": [c for c in cited if c in assumption_ids],
            "invalid": [c for c in cited if c not in excerpt_ids | set(RULE_IDS) | assumption_ids],
        }
    return report


REPAIR_PROMPT = (
    "Your configuration failed validation. Fix only what the errors require, keep "
    "everything else, and reply with the complete JSON in the same format as before."
)


def repair(llm_fn, previous_messages, previous_raw, errors):
    """Ask the LLM once to fix a configuration that failed validation."""
    messages = list(previous_messages) + [
        {"role": "assistant", "content": json.dumps(previous_raw)},
        {"role": "user", "content": REPAIR_PROMPT + "\nErrors:\n- " + "\n- ".join(errors)},
    ]
    return _parse(llm_fn(messages))


def consult(request, state, run_context, llm_fn, retrieve_fn, schema_text, rules_text=None):
    """Run assess -> retrieve -> recommend.

    Returns (raw_recommendation, retrieved_chunks, trace).
    """
    from llm.recommendation_context import build_retrieval_queries, merge_retrieved_chunks

    rules_text = rules_text or project_rules()
    facts = json.dumps(_facts(request, state, run_context), indent=2, default=str)

    assessment = _parse(llm_fn([
        {"role": "system", "content": ASSESS_PROMPT},
        {"role": "user", "content": f"Project rules:\n{rules_text}\n\nSite facts:\n{facts}"},
    ])) or {}
    own = [q for q in (assessment.get("search_queries") or []) if isinstance(q, str)][:MAX_SEARCHES]
    queries = own + build_retrieval_queries(run_context)

    results = []
    for query in queries:
        try:
            results.append(retrieve_fn(query))
        except Exception:
            continue
    chunks = merge_retrieved_chunks(results, limit=EXCERPT_LIMIT)
    numbered, excerpt_text = number_excerpts(chunks)

    recommend_messages = [
        {"role": "system", "content": RECOMMEND_PROMPT},
        {"role": "user", "content": (
            f"Project rules:\n{rules_text}\n\n"
            f"Site assessment:\n{json.dumps(assessment, indent=2)}\n\n"
            f"Site facts:\n{facts}\n\n"
            f"Excerpts:\n{excerpt_text}\n\n"
            f"Allowed field schema:\n{schema_text}")},
    ]
    raw = _parse(llm_fn(recommend_messages))
    if raw is None:
        raw = {"_parse_error": "LLM did not return valid JSON."}

    trace = {
        "assessment": assessment,
        "queries": queries,
        "own_queries": own,
        "excerpts": [{"id": eid, "title": (c.get("metadata") or {}).get("title"),
                      "page": (c.get("metadata") or {}).get("page")} for eid, c in numbered],
        "citation_check": check_citations(raw.get("citations"), [eid for eid, _ in numbered],
                                          len(raw.get("assumptions") or [])),
        "excerpt_ids": [eid for eid, _ in numbered],
        "recommend_messages": recommend_messages,
    }
    return raw, chunks, trace
