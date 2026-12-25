"""Leakage guard: production code (what the recommender and Q&A see) must not
read evaluation data, test answers or real-site designs."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRODUCTION = ["llm", "rag", "services", "ui", "questionnaire"]
PRODUCTION_FILES = ["app.py", "constants.py"]
FORBIDDEN = [
    "from evaluation", "import evaluation",          # no eval code or data in the app
    "real_designs", "questions.jsonl", "reference_answer", "key_facts",
    "recommender_runs", "farms.csv", "test_questions", "sim_cache",
    "external.jsonl", "external_candidates",
    "Energy Farm", "Solar Farm 2", "ACRE",            # real comparison sites
]


# Allowed: the consultant reads the shared crop threshold and GCR settings
# (numbers set by the study design, not data or answers). Cleaner later: move
# these settings out of evaluation/ into a neutral settings module.
ALLOWED_LINES = {"from evaluation.config import CONFIG as config"}


def _files():
    for d in PRODUCTION:
        yield from (p for p in (ROOT / d).rglob("*") if p.suffix in (".py", ".md", ".json", ".txt")
                    and "__pycache__" not in p.parts)
    yield from (ROOT / f for f in PRODUCTION_FILES)


def test_production_code_does_not_touch_eval_data():
    hits = []
    for path in _files():
        text = path.read_text(encoding="utf-8", errors="ignore")
        text = "\n".join(line for line in text.splitlines() if line.strip() not in ALLOWED_LINES)
        hits += [f"{path.relative_to(ROOT)}: {term}" for term in FORBIDDEN if term in text]
    assert not hits, "possible leakage:\n" + "\n".join(hits)
