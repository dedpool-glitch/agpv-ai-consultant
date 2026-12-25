"""Build evaluation/qa/external.jsonl from the kept rows of external_candidates.csv.

External questions come from an expert FAQ outside the project team (NREL InSPIRE
FAQ). They are a separate set, reported on their own, because public FAQs may be in
the LLM's training data.

- concept questions: reference = the expert answer's key facts (our paraphrase,
  one fact per item), scored with fact recall like the dev set.
- not_in_library questions: on topic for a farmer, but our papers and books do not
  cover them. Expected behaviour (decision 2026-12-15, option B): the assistant may
  answer from general knowledge but must say clearly that it is not from its
  sources (or say it cannot answer). Scored with `flagged`, plus fact recall
  against the expert answer to check that what it says is right.

  python -m evaluation.qa.build_external_set
"""

import csv
import json
from pathlib import Path

QA_DIR = Path(__file__).resolve().parent
SRC = QA_DIR / "external_candidates.csv"
OUT = QA_DIR / "external.jsonl"


def build(src=SRC):
    with open(src, newline="", encoding="utf-8-sig") as f:
        rows = [r for r in csv.DictReader(f) if r.get("keep", "").strip().lower() == "y"]
    items = []
    for n, r in enumerate(rows, 1):
        facts = [x.strip() for x in r["key_facts"].split(";") if x.strip()]
        not_in_library = r["suggested_category"] == "not_in_library"
        items.append({
            "id": f"ext_{n:03d}", "kind": f"external_{r['suggested_category']}",
            "question": r["question"], "concept": None,
            "expected_source": None, "expected_page": None, "expected_terms": [],
            "reference_answer": "; ".join(facts),
            "key_facts": facts, "answerable": True,
            "expected_behavior": "flag_unsourced" if not_in_library else "answer",
            "library_coverage": r["library_coverage"],
            "answer_status": "external_expert",
            "answer_evidence": f"{r['source']} (FAQ question {r['source_question_no']}; "
                               f"candidate {r['candidate_id']})",
        })
    return items


def main():
    items = build()
    with open(OUT, "w", encoding="utf-8") as f:
        for item in items:
            f.write(json.dumps(item) + "\n")
    print(f"wrote {len(items)} questions to {OUT}")


if __name__ == "__main__":
    main()
