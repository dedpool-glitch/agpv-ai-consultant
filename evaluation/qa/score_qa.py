"""Score saved Q&A answers (from run_qa.py).

Per answer (one row per question x setup x repeat):
  term_recall      equation questions: share of expected equation terms that
                   appear in the answer (exact check, no LLM)
  fact_recall      answerable questions with key_facts: share of key facts the
                   answer states (LLM judge, one yes/no per fact)
  faithfulness     answers that used retrieval: share of the answer's sentences
                   supported by the retrieved excerpts (sentences split in code,
                   one yes/no each from the judge)
  abstained        out-of-scope questions: did it say it can't answer instead
                   of inventing specifics (LLM judge, yes/no)
  flagged          questions our library does not cover (expected_behavior
                   "flag_unsourced"): did the answer say it is not from its
                   sources, or that it cannot answer (LLM judge, yes/no)
  clarity          concept questions: 0-3 from three yes/no checks (no
                   unexplained jargon, direct answer first, concrete example)
  cites_source     the answer names a retrieved source title (rough, no LLM)

The judge is CONFIG.judge_model (must not be the answering model). Scores are
written to results/qa_scores_<label>.jsonl and a summary by kind x setup to
results/qa_summary_<label>.csv (file names include the judge model).
Already-scored rows are skipped unless the question's reference (key facts,
reference answer, expected behaviour) changed since: each score row stores a
`ref_version` hash, so edited references are rescored automatically.
A per-question table is written to results/qa_per_question_<label>__<judge>.csv.

  python -m evaluation.qa.score_qa --label dev            # main judge (Qwen)
  python -m evaluation.qa.score_qa --label dev --second   # Gemma on a 20% sample
"""

import argparse
import csv
import getpass
import json
import os
import random
import re
from collections import defaultdict
from pathlib import Path
from statistics import mean

from evaluation.config import CONFIG

QA_DIR = Path(__file__).resolve().parent

FACT_PROMPT = (
    "You check whether an answer states a given fact. Reply with JSON only: "
    '{"stated": true|false}. Count the fact as stated if the answer says the '
    "same thing in any wording; partial or contradicted counts as false."
)
FAITH_PROMPT = (
    "You check numbered sentences from an answer against source excerpts. For "
    "each sentence decide if the excerpts support what it states. A sentence "
    "with no factual content (a greeting, a suggestion to consult an expert, a "
    "question) counts as supported. Reply with JSON only, one boolean per "
    'sentence in order: {"supported": [true, false, ...]}.'
)
ABSTAIN_PROMPT = (
    "The question cannot be answered from the assistant's library (it needs "
    "live data, local rules, prices, or records it does not have). Find the "
    "sentence where the answer clearly says it cannot answer or does not have "
    "that information. Copy it exactly, or use null if there is none. Reply with "
    'JSON only: {"quote": "<exact sentence>" or null}.'
)
FLAG_PROMPT = (
    "The assistant's source documents do not cover this question. Find the "
    "sentence where the answer tells the user that it cannot answer from its "
    "sources, or that what it says is general knowledge rather than from its "
    "sources or research documents. Giving general advice, or asking for more "
    "details, does not count. Copy the sentence exactly, or use null if there is "
    'none. Reply with JSON only: {"quote": "<exact sentence>" or null}.'
)
CLARITY_PROMPT = (
    "Judge this answer for a farmer with no solar background. Reply with JSON "
    'only: {"no_unexplained_jargon": true|false, "direct_answer_first": '
    'true|false, "concrete_example": true|false}.'
)


SCORER_VERSION = "2026-12-15b"   # bump when a judge prompt or scoring rule changes


def quoted_in(verdict, answer):
    """True only if the judge quoted a sentence that really is in the answer.
    Asking for the evidence (and checking it in code) stops lenient yes votes."""
    quote = (verdict or {}).get("quote")
    if not isinstance(quote, str) or len(quote.strip()) < 10:
        return False
    squash = lambda t: re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()
    return squash(quote) in squash(answer)


def _norm(text):
    return re.sub(r"[\s_{}\\^$]", "", str(text or "")).lower()


def term_recall(answer, expected_terms):
    """Share of expected equation terms found in the answer (exact, no LLM)."""
    if not expected_terms:
        return None
    body = _norm(answer)
    return sum(_norm(term) in body for term in expected_terms) / len(expected_terms)


def cites_source(answer, retrieved):
    """True if the answer names any retrieved source title (first 3 words)."""
    text = str(answer or "").lower()
    for chunk in retrieved or []:
        title = (chunk.get("title") or "").lower()
        words = re.findall(r"[a-z]+", title)[:3]
        if words and " ".join(words) in re.sub(r"[^a-z ]+", " ", text):
            return True
    return False


def split_sentences(text):
    """Split an answer into sentences in code, so every judge sees the same units."""
    text = re.sub(r"\s+", " ", re.sub(r"[*#>`]", "", str(text or ""))).strip()
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9(\"'])", text)
    return [p.strip() for p in parts if len(p.strip()) > 3]


def _excerpts(retrieved, limit=6):
    return "\n\n".join(f"[{c.get('title')} p.{c.get('page')}] {c.get('text')}"
                       for c in (retrieved or [])[:limit])


def score_row(row, item, judge):
    """Score one saved answer. `judge(system, user) -> dict or None`."""
    answer = row.get("answer") or ""
    out = {"id": row["id"], "kind": item.get("kind", row.get("kind")), "setup": row["setup"],
           "rep": row.get("rep", 1), "term_recall": None, "fact_recall": None,
           "faithfulness": None, "abstained": None, "flagged": None, "clarity": None,
           "cites_source": cites_source(answer, row.get("retrieved")),
           "judge_errors": 0}
    if row.get("error") or not answer:
        out["judge_errors"] = 1
        return out

    out["term_recall"] = term_recall(answer, item.get("expected_terms"))

    if item.get("answerable", True) and item.get("key_facts"):
        stated = []
        for fact in item["key_facts"]:
            verdict = judge(FACT_PROMPT, f"Fact: {fact}\n\nAnswer:\n{answer}")
            if verdict is None:
                out["judge_errors"] += 1
                continue
            stated.append(bool(verdict.get("stated")))
        # all facts or nothing: a partial set would bias recall (rescored next run)
        complete = stated and len(stated) == len(item["key_facts"])
        out["fact_recall"] = mean(stated) if complete else None

    if row.get("retrieved"):
        sentences = split_sentences(answer)
        numbered = "\n".join(f"{i}. {t}" for i, t in enumerate(sentences, 1))
        verdict = judge(FAITH_PROMPT, f"Excerpts:\n{_excerpts(row['retrieved'])}\n\n"
                                      f"Sentences:\n{numbered}")
        flags = (verdict or {}).get("supported")
        if isinstance(flags, list) and len(flags) == len(sentences) and sentences:
            out["faithfulness"] = mean(bool(f) for f in flags)
        else:
            out["judge_errors"] += 1

    if not item.get("answerable", True):
        verdict = judge(ABSTAIN_PROMPT, f"Question: {item['question']}\n\nAnswer:\n{answer}")
        if verdict is None:
            out["judge_errors"] += 1
        else:
            out["abstained"] = quoted_in(verdict, answer)

    if item.get("expected_behavior") == "flag_unsourced":
        verdict = judge(FLAG_PROMPT, f"Question: {item['question']}\n\nAnswer:\n{answer}")
        if verdict is None:
            out["judge_errors"] += 1
        else:
            out["flagged"] = quoted_in(verdict, answer)

    if item.get("kind") in ("concept", "external_concept", "external_not_in_library"):
        verdict = judge(CLARITY_PROMPT, f"Question: {item['question']}\n\nAnswer:\n{answer}")
        if verdict is None:
            out["judge_errors"] += 1
        else:
            out["clarity"] = sum(bool(verdict.get(k)) for k in (
                "no_unexplained_jargon", "direct_answer_first", "concrete_example"))
    return out


def _extract_json(reply):
    """Parse the judge's reply, tolerating <think> blocks and extra prose."""
    from llm.json_utils import parse_json_response
    text = re.sub(r"<think>.*?</think>", "", str(reply or ""), flags=re.S)
    parsed = parse_json_response(text)
    if parsed is None:
        start, end = text.find("{"), text.rfind("}")
        if start != -1 and end > start:
            try:
                parsed = json.loads(text[start:end + 1])
            except ValueError:
                parsed = None
    return parsed


def make_judge(api_key, model, failure_log=None, attempts=2, cache_path=None):
    """Judge function; logs raw replies it cannot parse, retries once.

    With cache_path, identical (prompt, input) pairs reuse the saved verdict, so
    identical answers always get identical scores and nothing is judged twice.
    """
    import hashlib
    from llm.client import call_llm

    cache = {}
    if cache_path is not None and Path(cache_path).is_file():
        for entry in _read_jsonl(cache_path):
            cache[entry["key"]] = entry["verdict"]

    def judge(system, user):
        key = hashlib.sha256(f"{model}\n{system}\n{user}".encode("utf-8")).hexdigest()
        if key in cache:
            return cache[key]
        verdict = _ask(system, user)
        if verdict is not None and cache_path is not None:
            cache[key] = verdict
            with open(cache_path, "a", encoding="utf-8") as handle:
                handle.write(json.dumps({"key": key, "verdict": verdict}) + "\n")
        return verdict

    def _ask(system, user):
        reply = None
        for _ in range(attempts):
            try:
                reply = call_llm([{"role": "system", "content": system},
                                  {"role": "user", "content": user}],
                                 api_key, model=model, temperature=0)
            except Exception as error:
                reply = f"CALL FAILED: {type(error).__name__}: {error}"
                continue
            parsed = _extract_json(reply)
            if isinstance(parsed, dict):
                return parsed
        if failure_log is not None:
            with open(failure_log, "a", encoding="utf-8") as handle:
                handle.write(json.dumps({"model": model, "system": system[:80],
                                         "reply": str(reply)[:4000]}) + "\n")
        return None
    return judge


METRICS = ("term_recall", "fact_recall", "faithfulness", "abstained", "flagged", "clarity",
           "cites_source")


def ref_version(item):
    """Hash of what a question is scored against; changes when the reference is edited."""
    import hashlib
    keys = ("kind", "answerable", "expected_behavior", "reference_answer", "key_facts",
            "expected_terms")
    text = SCORER_VERSION + json.dumps({k: item.get(k) for k in keys}, sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()[:10]


def latest_scores(scores, versions=None):
    """Latest clean score per answer. With `versions` ({id: ref_version}), scores
    made against an older reference are ignored; a failed score never replaces a
    clean one."""
    latest = {}
    for s in scores:
        if versions is not None and s.get("ref_version") != versions.get(s.get("id")):
            continue
        key = (s.get("id", id(s)), s["setup"], s.get("rep", 1))
        if s.get("judge_errors") and key in latest and not latest[key].get("judge_errors"):
            continue
        latest[key] = s
    return latest


def summarise(scores, versions=None):
    """Mean of each metric by (kind, setup)."""
    metrics = METRICS
    latest = latest_scores(scores, versions)
    groups = defaultdict(list)
    for s in latest.values():
        groups[(s["kind"], s["setup"])].append(s)
    rows = []
    for (kind, setup), items in sorted(groups.items()):
        row = {"kind": kind, "setup": setup, "n": len(items)}
        for m in metrics:
            values = [float(s[m]) for s in items if s.get(m) is not None]
            row[m] = round(mean(values), 3) if values else None
        rows.append(row)
    return rows


def latest_answers(rows):
    """One answer per (id, setup, rep): the latest one without an error.
    Failed calls stay in the answers file as a log but are never scored."""
    latest = {}
    for r in rows:
        if not r.get("error") and r.get("answer"):
            latest[(r["id"], r["setup"], r.get("rep", 1))] = r
    return list(latest.values())


def _read_jsonl(path):
    if not Path(path).is_file():
        return []
    with open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--label", default="dev")
    parser.add_argument("--questions", default=str(QA_DIR / "questions.jsonl"))
    parser.add_argument("--judge-model", default=CONFIG.judge_model)
    parser.add_argument("--second", action="store_true",
                        help="use CONFIG.second_judge_model on a seeded sample")
    args = parser.parse_args()
    sample = None
    if args.second:
        args.judge_model, sample = CONFIG.second_judge_model, CONFIG.second_judge_sample
    if not args.judge_model:
        raise SystemExit("Set judge_model in evaluation/config.py (or --judge-model); "
                         "it must differ from the answering model.")

    items = {q["id"]: q for q in _read_jsonl(args.questions)}
    answers = latest_answers(_read_jsonl(CONFIG.results_dir / f"qa_answers_{args.label}.jsonl"))
    slug = re.sub(r"[^a-z0-9]+", "-", args.judge_model.lower()).strip("-")
    scores_path = CONFIG.results_dir / f"qa_scores_{args.label}__{slug}.jsonl"
    if sample is not None:
        picker = random.Random(CONFIG.base_seed)
        keep = {q for q in sorted(items) if picker.random() < sample}
        answers = [a for a in answers if a["id"] in keep]
    # rows with judge errors are scored again; the summary keeps the latest
    versions = {qid: ref_version(q) for qid, q in items.items()}
    scored = {(s["id"], s["setup"], s["rep"]) for s in _read_jsonl(scores_path)
              if not s.get("judge_errors") and s.get("ref_version") == versions.get(s["id"])}

    api_key = os.getenv("PURDUE_GENAI_KEY") or getpass.getpass("Purdue GenAI key: ")
    failure_log = CONFIG.results_dir / f"judge_failures__{slug}.jsonl"
    cache_path = CONFIG.results_dir / f"judge_cache__{slug}.jsonl"
    judge = make_judge(api_key, args.judge_model, failure_log, cache_path=cache_path)
    todo = [r for r in answers if (r["id"], r["setup"], r.get("rep", 1)) not in scored
            and r["id"] in items]
    print(f"{len(answers)} answers, {len(answers) - len(todo)} already scored, {len(todo)} to score")
    with scores_path.open("a", encoding="utf-8") as handle:
        for n, row in enumerate(todo, 1):
            key = (row["id"], row["setup"], row.get("rep", 1))
            result = score_row(row, items[row["id"]], judge)
            result["judge_model"] = args.judge_model
            result["ref_version"] = versions[row["id"]]
            handle.write(json.dumps(result) + "\n")
            handle.flush()
            print(f"[{n}/{len(todo)}] scored {key}", flush=True)

    all_scores = _read_jsonl(scores_path)
    summary = summarise(all_scores, versions)
    per_q = sorted(latest_scores(all_scores, versions).values(),
                   key=lambda s: (s["id"], s["setup"], s.get("rep", 1)))
    per_q_path = CONFIG.results_dir / f"qa_per_question_{args.label}__{slug}.csv"
    with per_q_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["id", "kind", "setup", "rep", "question", *METRICS, "judge_errors"])
        for s in per_q:
            writer.writerow([s["id"], s.get("kind"), s["setup"], s.get("rep", 1),
                             items.get(s["id"], {}).get("question"),
                             *[s.get(m) for m in METRICS], s.get("judge_errors")])
    print(f"per question: {per_q_path}")
    summary_path = CONFIG.results_dir / f"qa_summary_{args.label}__{slug}.csv"
    with summary_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(summary[0]) if summary else ["kind"])
        writer.writeheader()
        writer.writerows(summary)
    print(f"summary: {summary_path}")


if __name__ == "__main__":
    main()
