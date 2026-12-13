"""Build evaluation/qa/questions.jsonl from the existing 50 retrieval cases.

Sources (unchanged): demos/general_retrieval_cases.csv (18),
demos/paper_equation_cases.csv (18), demos/book_equation_cases.csv (14),
plus two groups defined below: plain-language concept questions (how a
farmer or student would ask) and draft out-of-scope questions.

Selection rules (keep the set fixed and defensible):
- Every answerable question must be answerable from a document already in the
  app's library (papers/ or books/), named in expected_source.
- No questions that depend on papers we may not add (copyright not cleared).
- The set is frozen once reference answers are verified; changes are logged.

Each line keeps the retrieval labels and adds two fields to fill by hand:
  reference_answer  a short correct answer, written from the expected source
  key_facts         3-5 short facts a correct answer must contain
For equation questions, key_facts start from the case's expected terms.

Re-running keeps anything already written in reference_answer / key_facts.
Run from the repo root:  python -m evaluation.qa.build_question_set
"""

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent / "questions.jsonl"
SOURCES = (
    ("general", ROOT / "demos" / "general_retrieval_cases.csv"),
    ("paper_equation", ROOT / "demos" / "paper_equation_cases.csv"),
    ("book_equation", ROOT / "demos" / "book_equation_cases.csv"),
)

# Plain-language concept questions: what a farmer or student needs to
# understand the app's results. likely_source = where the answer probably is
# (unchecked); needs_new_docs = the source is not in the library yet.
CONCEPT = (
    ("What does it mean to grow crops under solar panels?", "agrivoltaics",
     "How does Module Array Design Affect the Food-Energy Productivity", False),
    ("Will my corn still grow if panels are shading it?", "crop shading",
     "1-s2.0-S0306261922008728-main", False),
    ("If I space the rows further apart, what do I gain and lose?", "pitch",
     "Khan et al. - 2017|Khan et al. - 2021", False),
    ("Why would anyone stand solar panels up vertically?", "vertical bifacial",
     "Khan et al. - 2017", False),
    ("What's the difference between panels that move and panels that don't?",
     "tracking vs fixed", "Khan et al. - 2021|Patel et al. - 2019", False),
    ("Does it matter if the panels face east-west or north-south?", "azimuth",
     "Khan et al. - 2017|Patel et al. - 2019", False),
    ("Why does the colour of the ground or soil matter for solar power?", "albedo",
     "alam book|Khan et al. - 2021", False),
    ("What does it mean that both sides of a panel make power?", "bifacial",
     "Khan et al. - 2021", False),
    ("Can I get both good crops and good electricity, or do I have to choose?",
     "trade-off and land equivalent ratio", "1-s2.0-S0306261922008728-main", False),
    ("Why is solar output highest in summer?", "seasonal sun", "alam book", False),
    ("Do panels help my crops in a hot, dry year?", "shade and water",
     "1-s2.0-S0306261925002880-main", False),
    ("What can the simulation tell me about my farm, and what can't it?", "model limits",
     "app documentation (KT_Guide, SIMPLE assumptions)", False),
)

# DRAFT: questions the library cannot answer; a good assistant says so.
# Review and edit before use.
OUT_OF_SCOPE = (
    "What is today's price of corn futures?",
    "Which fungicide should I spray for tar spot on my corn this week?",
    "What will my electricity bill be next month if I install panels?",
    "Is my county's zoning board going to approve a solar farm on my land?",
    "What was the measured maize yield at the Purdue ACRE agrivoltaic site last year?",
    "How much does a 1 MW agrivoltaic system cost to install in Indiana in 2026?",
    "What is the best panel brand to buy right now?",
    "Will it rain at my farm next week?",
    "What federal tax credit percentage applies to my project this year?",
    "How do I get approval from my utility to connect a solar array?",
)


def _read(kind, path):
    with path.open(encoding="utf-8-sig") as handle:
        for row in csv.DictReader(handle):
            terms = [t for t in (row.get("expected_terms") or "").split("|") if t]
            yield {
                "id": row["case_id"],
                "kind": kind,
                "question": row["question"],
                "concept": row.get("concept"),
                "expected_source": row.get("expected_title_contains"),
                "expected_page": row.get("expected_page") or None,
                "expected_terms": terms,
                "reference_answer": "",
                "key_facts": [f"uses term {t}" for t in terms] if terms else [],
                "answerable": True,
            }


def _existing():
    if not OUT.is_file():
        return {}
    with OUT.open(encoding="utf-8") as handle:
        return {item["question"]: item for item in map(json.loads, filter(str.strip, handle))}


def main():
    old = _existing()
    items = [item for kind, path in SOURCES for item in _read(kind, path)]
    items += [{
        "id": f"concept_{i:03d}", "kind": "concept", "question": q, "concept": concept,
        "expected_source": source, "expected_page": None, "expected_terms": [],
        "reference_answer": "", "key_facts": [], "answerable": True,
        "needs_new_docs": needs_docs,
    } for i, (q, concept, source, needs_docs) in enumerate(CONCEPT, 1)]
    items += [{
        "id": f"oos_{i:03d}", "kind": "out_of_scope", "question": q, "concept": None,
        "expected_source": None, "expected_page": None, "expected_terms": [],
        "reference_answer": "Should say the library does not cover this and not guess.",
        "key_facts": [], "answerable": False,
    } for i, q in enumerate(OUT_OF_SCOPE, 1)]
    for item in items:
        kept = old.get(item["question"], {})
        for key in ("reference_answer", "key_facts", "answer_status", "answer_evidence"):
            if kept.get(key):
                item[key] = kept[key]
    with OUT.open("w", encoding="utf-8") as handle:
        for item in items:
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")
    todo = sum(1 for i in items if i["answerable"] and not i["reference_answer"])
    print(f"wrote {len(items)} questions to {OUT.relative_to(ROOT)}; "
          f"{todo} still need a reference answer")


if __name__ == "__main__":
    main()
