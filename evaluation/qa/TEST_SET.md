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

## External candidate questions (draft, not yet in any set)

`external_candidates.csv` holds 15 farmer questions taken from the NREL InSPIRE FAQ
(https://openei.org/wiki/InSPIRE/FAQ, credited there to DOE's "Farmer's Guide to Going Solar").
Questions are lightly reworded; key facts are our paraphrase of the expert answers, with the
source question number for checking. They come from outside the project team.

- `library_coverage` is a guess (likely / partial / unknown / unlikely) of whether our papers
  and books can answer it. Questions our library can't answer test whether the app says so.
- `keep`: mark y or n. Kept questions become a separate "external" set, reported on its own,
  because public FAQs may be in the LLM's training data.
- Do not add the FAQ itself to the knowledge base without checking its reuse terms.
