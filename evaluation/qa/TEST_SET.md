# Held-out Q&A test set

Purpose: an honest score on questions nobody tuned the assistant on.

## Rules
1. Questions are written by people outside the build (Jabir, students, other
   groups), not by the developers and not by an AI assistant.
2. Contributors fill in `test_questions_template.csv` (one question per row,
   their role, optional context). Plain language is fine; typos are fine.
3. The developer may read the questions and write reference answers, but must
   not change prompts, retrieval or the knowledge base because of them.
4. Questions are kept even if the library can't answer them; those are scored
   on whether the assistant says it doesn't know.
5. The collected file is frozen (git commit + date) before the systems are
   frozen. Collect by about Dec 20, 2026.

## After collection
- Save contributors' CSVs here as `test_contrib_<name>.csv` (remove names
  before sharing results).
- Each question is then labelled: answerable from the library (with source and
  page) or out of scope, and given a reference answer and key facts, verified
  against the source page.
- Development set: `questions.jsonl` (72). Test set: `test_questions.jsonl`.
