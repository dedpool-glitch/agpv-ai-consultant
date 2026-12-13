# Codebase Walkthrough: Three Journeys Through the Live Code

This traces three concrete scenarios through the code that actually runs today. For the
architecture and reference material, read `docs/KT_Guide.md` first. This file is the
"follow one request all the way down" companion.

Read it once, then cover the right-hand column and try to recall each step by function
name. Wherever you blank is your real reading list, not the whole repo.

The old version of this file described an earlier design (a field-by-field questionnaire
loop, an unwired RAG pipeline, no crop model). Those pieces are gone or have been
replaced; do not look for `plan_next_consultation_step` or `start_consultation`.

## Journey A: "Estimate the maize and solar yield for my farm, sown May 15, 2024"

The user is in Guided mode, has filled the profile form, and has a confirmed site.

| Step | Where | What happens |
|---|---|---|
| 1 | `app.py` chat input | The message is appended to `chat_messages` and saved as `pending_chat_question`, then the page reruns. |
| 2 | `llm/consultation_planner.py` `route_conversation_turn` | One LLM call returns `turn_type=run_pvmaps`, `wants_solar_yield=true`, `wants_crop_yield=true`, `panels=with`, `crop=maize`, `sowing_date=2024-05-15`. |
| 3 | `services/guided_crop_request.py` `derive_analysis` | The fixed rule turns that into `solar_and_crop` (PV + crop). No keyword matching is involved. |
| 4 | `app.py` crop branch | `resolve_crop_inputs` confirms crop and date. It checks that a location exists and that the sowing year is a completed year. If something is missing it asks one question and stores `pending_crop_request`. |
| 5 | `services/pvmaps_estimate_service.py` `run_recommended_pvmaps_estimate` | Orchestrates the rest (steps 6 to 12). |
| 6 | `retrieve_recommendation_context` | Retrieves 2 excerpts per research collection to ground the recommender. Failure is non-fatal. |
| 7 | `llm/recommended_pvmaps_config.py` | One LLM call proposes eight PV parameters, justifications, and where each value came from. |
| 8 | `llm/candidate_config_validator.py` | Required fields and coercion through `questionnaire/parser.py`. A failure ends the turn with a message. |
| 9 | `questionnaire/to_pvmaps.py`, `models/pvmaps/input_validator.py` | Build the nested PV-MAPS input (panel specs from `data/panel_specs.json`) and apply the physical safety gate. |
| 10 | `services/run_repeat_notice.py` | Checks whether this PV input is identical to an earlier run so the user is told if nothing changed. |
| 11 | `services/combined_estimate_service.py` `run_combined_estimate` | Fetches NASA POWER weather, then `run_pvmaps(include_ground_light=True)` runs `models/simple/pv_batch.py` in a separate `matlab -batch` process, `models/simple/light.py` expands monthly light to daily rows, and `models/simple/matlab_runner.py` `run_simple` runs SIMPLE twice (PV light and open-sky baseline). |
| 12 | Same service | The run record (`analysis`, `input`, `output`, `crop_result`, provenance, assumptions) is appended to `pvmaps_runs`, a result-card marker is added to the chat, and `services/simulation_log.py` writes a log row. The summary sentence is templated. |
| 13 | `ui/simulation_result.py`, `ui/crop_visualization.py`, `ui/crop_inputs.py` | Render the card from the saved run data: setup line, solar yield, monthly chart, configuration table, crop inputs, crop yield versus ground light. |

Two safety properties to notice: the LLM never touches the simulator input directly (steps
8 and 9 sit between), and the displayed facts come from the saved run, not from LLM text.

## Journey B: "Why did you use that pitch?" after a run exists

| Step | Where | What happens |
|---|---|---|
| 1 | `route_conversation_turn` | Classified `general_chat`, with both `wants_*` fields false. |
| 2 | `app.py` final branch | `decide_rag_source` (`llm/rag_source_router.py`) decides whether retrieval is needed. A question fully answered by the recorded run needs none. |
| 3 | `rag/pipeline.py` `retrieve_for_source` | If research is needed, searches both collections independently and, for math-like questions, reranks with an equation bonus and attaches parent text (`rag/vector_db.py`). `retrieve_personal_context` adds personal-library excerpts. |
| 4 | `llm/general_agpv_answerer.py` | Answers with the profile, location, latest run (compacted by `services/run_context.py`), conversation, and retrieved excerpts. |
| 5 | `ui/personal_library.py` `render_retrieved_sources` | Shows which sources were used. |

A general question that arrives while a crop request is pending is answered normally. The
pending request is kept, so the user can still supply the missing detail afterward.

## Journey C: Expert mode, "Solar + crop yield"

| Step | Where | What happens |
|---|---|---|
| 1 | `app.py` Expert section | The user confirms a site (`geocode_location`), picks a crop and sowing date, and edits PV inputs. Fields are generated from `models/pvmaps/pvmaps.json` via `models/pvmaps/descriptor.py`. |
| 2 | `models/pvmaps/input_validator.py` and the descriptor constraints | Validate before anything runs. |
| 3 | `services/combined_estimate_service.py` `run_combined_estimate` | Same PV + crop pipeline as Journey A, step 11. There is no recommender and no turn router in this mode. |
| 4 | `app.py`, `ui/simulation_result.py`, `ui/crop_visualization.py` | Result card, comparison with earlier runs (`ui/crop_comparison.py`, `ui/simulation_comparison.py`), and exports. |
| 5 | `llm/expert_followup_answerer.py`, `plan_expert_retrieval` | The "Ask about this result" chat answers follow-ups using the run and research excerpts. |

## Where each decision is made

| Decision | Made by |
|---|---|
| Question, intake, or run request? | The turn router (LLM) |
| PV only, PV + crop, or crop only? | `derive_analysis` (Python rule) from the router's fields |
| Are these PV parameters acceptable? | `candidate_config_validator` and `input_validator` (Python) |
| What are the yields? | MATLAB (PV-MAPS and SIMPLE) |
| Should research be retrieved? | The RAG source router (LLM), with a retrieval fallback |
| What does the result card say? | Saved run data (Python), not the LLM |

## Self-check

Narrate Journey A out loud from memory using only function names. Then pick the step you
got fuzzy on and reread only that file. That is a better use of an hour than reading every
file in `services/` alphabetically.
