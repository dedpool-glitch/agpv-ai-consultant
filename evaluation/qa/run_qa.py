"""Run the Q&A setups on a question file and save every answer.

Setups (only the retrieval differs; the answer prompt is the app's own):
  llm_only    no retrieval
  simple_rag  router + plain embedding search (no equation re-ranking or
              parent context), i.e. retrieval before the fall improvements
  app         exactly what the app does: router + equation-aware search
The personal PDF library is never used here.

Profiles: concept and out-of-scope questions are asked as a beginner
farmer/landowner; general and equation questions as a researcher.

Run from the repo root (needs PURDUE_GENAI_KEY and the vector store):
  python -m evaluation.qa.run_qa                       # dev set, all setups
  python -m evaluation.qa.run_qa --questions evaluation/qa/test_questions.jsonl --label test
  python -m evaluation.qa.run_qa --questions evaluation/qa/external.jsonl --label external
  python -m evaluation.qa.run_qa --setups app --limit 3   # quick smoke test
Rows already saved are skipped, so a crash or a rerun never repeats work.
"""

import argparse
import getpass
import json
import os
import time
from pathlib import Path

from evaluation.config import CONFIG

SETUPS = ("llm_only", "simple_rag", "app")
QA_DIR = Path(__file__).resolve().parent
DEFAULT_QUESTIONS = QA_DIR / "questions.jsonl"
ANSWER_TEMPERATURE = 0
RESULTS_PER_COLLECTION = 3  # same as the app's retrieve_for_source default

FARMER_PROFILE = {
    "user_type": "Farmer/Landowner",
    "solar_experience": "Beginner-I am new to solar farm design.",
    "project_goal": "Understand if AgPV is feasible for my land",
}
RESEARCHER_PROFILE = {
    "user_type": "Researcher",
    "solar_experience": "Some experience-I know the basics.",
    "project_goal": "Understand agrivoltaic and bifacial solar farm research",
}


def profile_for(item):
    farmer_kinds = ("concept", "out_of_scope", "external_concept", "external_not_in_library")
    return FARMER_PROFILE if item.get("kind") in farmer_kinds else RESEARCHER_PROFILE


def _real_deps():
    """The app's own functions, imported only when actually running."""
    from llm.general_agpv_answerer import answer_general_agpv_question
    from llm.rag_source_router import decide_rag_source
    from rag.pipeline import SOURCE_TO_COLLECTIONS, retrieve_for_source, search_collection

    def simple_retrieve(source, query):
        chunks = []
        for name in SOURCE_TO_COLLECTIONS.get(source, []):
            chunks.extend(search_collection(name, query, n_results=RESULTS_PER_COLLECTION))
        return chunks

    return {
        "route": decide_rag_source,
        "retrieve_app": retrieve_for_source,
        "retrieve_simple": simple_retrieve,
        "answer": answer_general_agpv_question,
    }


def _summarise(chunks):
    out = []
    for chunk in chunks or []:
        meta = chunk.get("metadata") or {}
        out.append({"title": meta.get("title"), "page": meta.get("page"),
                    "text": chunk.get("text"), "distance": chunk.get("distance")})
    return out


def run_one(item, setup, api_key, deps):
    """Answer one question with one setup. Never raises; errors are recorded."""
    profile = profile_for(item)
    question = item["question"]
    row = {"id": item["id"], "kind": item.get("kind"), "setup": setup,
           "question": question, "profile": profile["user_type"],
           "source": None, "retrieval_query": None, "retrieved": [],
           "answer": None, "seconds": None, "error": None}
    started = time.perf_counter()
    try:
        chunks = None
        if setup != "llm_only":
            plan = deps["route"](question, api_key)
            row["source"] = plan.get("source")
            query = plan.get("retrieval_query", question)
            row["retrieval_query"] = query
            if plan.get("source") and plan["source"] != "none":
                retrieve = deps["retrieve_app"] if setup == "app" else deps["retrieve_simple"]
                chunks = retrieve(plan["source"], query)
        row["retrieved"] = _summarise(chunks)
        row["answer"] = deps["answer"](question, api_key, user_profile=profile,
                                       retrieved_context=chunks or None,
                                       temperature=ANSWER_TEMPERATURE)
    except Exception as error:  # record and move on
        row["error"] = f"{type(error).__name__}: {error}"
    row["seconds"] = round(time.perf_counter() - started, 2)
    return row


def load_questions(path, ids=None, limit=None):
    with open(path, encoding="utf-8") as handle:
        items = [json.loads(line) for line in handle if line.strip()]
    if ids:
        items = [item for item in items if item["id"] in ids]
    return items[:limit] if limit else items


def _done_keys(path):
    if not path.is_file():
        return set()
    with path.open(encoding="utf-8") as handle:
        rows = [json.loads(line) for line in handle if line.strip()]
    return {(r["id"], r["setup"], r["rep"]) for r in rows if not r.get("error")}


def run(questions, setups, repeats, out_path, api_key, deps=None):
    deps = deps or _real_deps()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    done = _done_keys(out_path)
    written = 0
    with out_path.open("a", encoding="utf-8") as handle:
        for rep in range(1, repeats + 1):
            for item in questions:
                for setup in setups:
                    if (item["id"], setup, rep) in done:
                        continue
                    row = run_one(item, setup, api_key, deps)
                    row["rep"] = rep
                    handle.write(json.dumps(row, ensure_ascii=False) + "\n")
                    handle.flush()
                    written += 1
                    status = "ERROR " + row["error"] if row["error"] else f"{row['seconds']} s"
                    print(f"[rep {rep}] {item['id']} / {setup}: {status}")
    return written


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--questions", default=str(DEFAULT_QUESTIONS))
    parser.add_argument("--label", default="dev", help="dev or test; names the output file")
    parser.add_argument("--setups", nargs="+", default=list(SETUPS), choices=SETUPS)
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--ids", nargs="*")
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()

    api_key = os.getenv("PURDUE_GENAI_KEY") or getpass.getpass("Purdue GenAI key: ")
    questions = load_questions(args.questions, args.ids, args.limit)
    out_path = CONFIG.results_dir / f"qa_answers_{args.label}.jsonl"
    written = run(questions, args.setups, args.repeats, out_path, api_key)
    print(f"wrote {written} new answers to {out_path}")


if __name__ == "__main__":
    main()
