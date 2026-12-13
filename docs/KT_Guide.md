# AgPV Assistant: Knowledge Transfer Guide

Audience: anyone who inherits this codebase. Read sections 1 to 4 first (about 15
minutes). Use the rest as reference. Everything here was checked against the code
at the time of writing; where something could not be verified it says so.

Contents

1. What this is
2. The architecture in one page
3. Setup and running
4. Repository map
5. Guided mode: how one chat turn is processed
6. The three run types and their pipelines
7. Expert mode
8. Research retrieval (RAG)
9. The LLM layer
10. State, data, and logging
11. Testing and evaluation
12. Packaging and deployment
13. Conventions
14. Known issues and gotchas
15. How to extend it
16. Open work
17. Glossary and contacts

---

## 1. What this is

AgPV Assistant is a Streamlit application from the CEED group at Purdue (Prof.
Muhammad Ashraful Alam). It helps people explore agrivoltaics (solar panels and crops
on the same land) by combining:

- **A conversational assistant** (Guided mode) that interprets what the user wants,
  proposes a simulator setup, and explains results in plain language.
- **Physics-based simulation:** PV-MAPS (MATLAB) for solar energy yield and the SIMPLE
  crop model (MATLAB) for grain yield, using NASA POWER weather data.
- **Research retrieval:** answers grounded in the lab's papers and two textbooks,
  stored in a local vector database, plus an optional per-user PDF library.
- **An Expert mode** with a direct input form, for people who know the parameters
  they want.

It is a research prototype. It has been used in a classroom demo through a temporary
ngrok link. It is not yet deployed permanently (see section 12).

## 2. The architecture in one page

The central design rule, stated in `docs/project_goals.md` and enforced in code:

> The LLM decides what the user needs. Python decides what is safe to run. MATLAB
> computes the numbers. The LLM never invents simulation inputs or outputs.

```text
                     Streamlit UI (app.py, ui/)
                               |
            +------------------+-------------------+
            |                                      |
      Guided mode (chat)                    Expert mode (form)
            |                                      |
   llm/consultation_planner  (turn router)         |
     general_chat | gather_info | run_pvmaps       |
        |              |            |              |
   RAG answer      one question   crop path or     |
 (rag/, llm/)                     PV path          |
                                      |            |
                    llm/recommended_pvmaps_config  |
                    (LLM proposes 8 PV parameters) |
                                      |            |
              validation: llm/candidate_config_validator
                          models/pvmaps/input_validator  <-- the safety gate
                                      |            |
                                      +-----+------+
                                            |
          PV only            PV + crop                  crop only
     models/pvmaps/      models/simple/pv_batch   models/simple/matlab_runner
     matlab_runner       -> light.py -> SIMPLE     (NASA weather, no panels)
            |                    |                         |
            +----------+---------+-------------------------+
                       |
        saved run record (st.session_state) + logs + exports
                       |
              explanation (LLM) + result cards (ui/)
```

Three layers matter most for understanding the code:

1. **Control logic** (routing, validation, provenance) lives in `llm/`, `services/`,
   `questionnaire/`, and `models/pvmaps/input_validator.py`. This is where behavior is
   decided and where most bugs and improvements happen.
2. **Tools** are the simulators and retrieval: `models/`, `rag/`.
3. **Presentation** is `app.py` and `ui/`. `app.py` is long and mixes layout with
   orchestration, so changes there need care (see section 14).

## 3. Setup and running

### Prerequisites

- **Licensed MATLAB R2026a** and the matching **MATLAB Engine for Python**
  (`matlabengine==26.1.12` in `requirements.txt`). Each `matlabengine` release supports
  exactly one MATLAB release, so a different MATLAB version needs a different pinned
  package.
- **MATLAB is required just to start the app**, not only to run simulations.
  `models/pvmaps/matlab_runner.py` runs `import matlab.engine` at import time, and
  `app.py` imports it eagerly.
- Python with the pinned requirements (Streamlit 1.58.0, chromadb 1.5.9, docling
  2.113.0, and others). A full install is slow (tens of minutes was reported on a student
  machine) because of docling, transformers, and their dependencies.
- A **Purdue GenAI Studio API key**. Users can paste it into the app on first launch.

### First run

```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

Open `http://localhost:8501`.

### Environment variables

| Variable | Purpose | Default behavior |
|---|---|---|
| `PURDUE_GENAI_KEY` | API key for GenAI Studio. If set, the app never asks users for a key. | Unset: each user is asked for their own key for that browser session. |
| `AGPV_ACCESS_PASSCODE` | Adds a passcode screen before anything else. Meant for shared tunnel links. | Unset: no passcode screen. |
| `AGPV_CONTEXTUAL_RAG` | Set to `0`, `false`, or `off` to disable contextual query rewriting. | On. |
| `AGPV_PERSONAL_LIBRARY_ROOT` | Folder for the personal PDF library and its local log. | `%LOCALAPPDATA%\AgPV-Assistant\personal_library` on Windows. |

`.env` is loaded with `python-dotenv` and is gitignored. **Do not leave a real key in
`.env` on a machine that serves other users**, because the environment variable is
process-wide and silently replaces the per-user key prompt.

### Tests

```powershell
pytest
```

`pytest.ini` excludes tests marked `integration` (those call the real GenAI API). See
section 11.

## 4. Repository map

| Path | What it holds |
|---|---|
| `app.py` | Streamlit entry point: passcode and API-key gates, mode selector, Guided chat, Expert form, result rendering, dialogs. About 1,260 lines with CRLF line endings. |
| `constants.py` | Labels, UI text, defaults, validation limits and messages, field schema, collection names, session keys, env var names, paths. |
| `llm/` | LLM client, all prompts (`prompts.py`), the turn router, the PV config recommender, answerers, RAG source router, retrieval-query rewriting, explanation generator, JSON parsing. |
| `services/` | Orchestration and plumbing: run services, geocoding, NASA lookup, panel specs, provenance, logging, exports, personal library. |
| `models/pvmaps/` | PV-MAPS integration: input descriptor (`pvmaps.json`), builder, validator, MATLAB runner, mock runner, bundled MATLAB code under `bin/PV-MAPS-main`. |
| `models/simple/` | SIMPLE crop model integration: runner, weather, light conversion, crop specs, crop-with-PV batch runner, vendored MATLAB code. |
| `questionnaire/` | State dict for PV inputs, parsing and coercion per field, conversion to the nested PV-MAPS input. |
| `rag/` | PDF parsing and chunking, equation handling, Chroma helpers, retrieval and answering. |
| `ui/` | Result cards, plots, comparison views, export buttons, personal library panel. |
| `tests/` | 36 test files, mostly offline. |
| `demos/` | Evaluation and demo scripts (retrieval, equations, RAGAS, routing, MATLAB pipelines). |
| `data/` | `panel_specs.json` (stored panel models) and `chroma_db/` (the shared vector index). |
| `papers/`, `books/` | Source PDFs for the two research collections. |
| `model_desc/` | Descriptor documentation (`model_desc/model_descriptor.md`) and a descriptor copy. The descriptor the app actually loads is `models/pvmaps/pvmaps.json`. |
| `packaging/` | Separate Windows packaging (PyInstaller, optional PyArmor). Has its own README. |
| `docs/` | Design notes, guides, evaluations. This file lives here. |
| `outputs/` | Generated logs and evaluation results. Gitignored. |

Directories to ignore: `.venv/`, `__pycache__/`, `tmp_mlx_media/`, and the repo-root
`chroma_db/` (gitignored, a leftover; the live index is `data/chroma_db/`).

### Key modules by role

**LLM layer (`llm/`)**

| File | Role |
|---|---|
| `client.py` | `call_llm(messages, api_key, model, temperature)`: one function that talks to GenAI Studio. Default model `llama4:latest`. |
| `prompts.py` | Every system prompt: turn router, PV config recommender, RAG source router, answerers, explainer. |
| `consultation_planner.py` | `route_conversation_turn`: classifies each turn and reports what the user wants computed. |
| `recommended_pvmaps_config.py` | Asks the LLM for a full PV setup (8 parameters plus justifications and provenance). |
| `candidate_config_validator.py` | First validation of the LLM's proposal (required fields, parsing, GSVBF rule). |
| `general_agpv_answerer.py` | Answers general and follow-up questions in Guided mode. |
| `expert_followup_answerer.py` | Answers follow-ups about an Expert run. |
| `output_generator.py` | `explain_output`: turns run output into a plain-language explanation. |
| `rag_source_router.py` | Decides whether to retrieve, and builds the retrieval query. |
| `retrieval_query.py` | Bounds conversation context and validates query rewrites. |
| `rag_formatting.py` | Formats retrieved chunks for prompts. |
| `rag_pair_evaluator.py` | Helper for the paired RAG evaluation. |
| `json_utils.py` | `parse_json_response`: tolerant parsing of model JSON. |

**Services (`services/`)**

| File | Role |
|---|---|
| `pvmaps_estimate_service.py` | `run_recommended_pvmaps_estimate`: the Guided run orchestrator (recommend, validate, build, run, explain, save). |
| `expert_estimate_service.py` | `run_expert_pvmaps_estimate`: PV-only run for Expert mode. |
| `combined_estimate_service.py` | `run_combined_estimate` (PV + crop) and `run_open_sky_crop_estimate` (crop only). |
| `guided_simple_estimate_service.py` | Saves a crop-only Guided run. |
| `guided_crop_request.py` | Crop inputs, the run-type derivation rule, pending-request handling. |
| `run_repeat_notice.py` | Detects and explains a run that repeats an earlier setup. |
| `parameter_provenance.py` | Tracks where each parameter value came from (user, LLM, default, panel specs). |
| `run_context.py` | `compact_run`: shrinks saved runs before putting them in prompts. |
| `explainer_context.py` | Context for explanations and Expert logging. |
| `location_geocoder.py` | Text location to coordinates (geopy, Nominatim). City-level accuracy. |
| `nasa_power_lookup.py` | Nearest-point climate summary from the CSV bundled with PV-MAPS. No caller was found in the live app, so treat it as legacy. (Crop weather comes from `models/simple/weather.py`, which calls the NASA POWER API.) |
| `panel_specs.py` | Loads `data/panel_specs.json`. |
| `llm_trace.py` | `add_llm_trace`: the debug trace shown in the trace dialog. |
| `conversation_log.py` | Conversation telemetry (local JSONL plus optional remote sink). |
| `simulation_log.py` | Compact JSONL log of completed runs. |
| `simulation_workbook.py`, `simulation_csv.py`, `conversation_export.py` | Excel, CSV, and transcript exports. |
| `personal_library.py`, `personal_pdf_docling_worker.py` | Per-account PDF library and its isolated parsing worker. |
| `candidate_report.py` | Appends a candidate configuration to a CSV. Used only by older demo flows; no caller in the live app. |

**UI (`ui/`)**

| File | Role |
|---|---|
| `simulation_result.py` | The result card: setup line, metrics, monthly chart, configuration table. |
| `crop_visualization.py` | PV + crop section: ground light vs yield plot, array layout. |
| `crop_inputs.py` | The "Crop inputs" expander. |
| `crop_comparison.py`, `simulation_comparison.py` | Compare saved runs. |
| `array_visualization.py` | Conceptual array drawings from the submitted inputs. |
| `simulation_export.py`, `conversation_export.py`, `personal_library.py` | Download buttons and the library panel. |

---

## 5. Guided mode: how one chat turn is processed

### Before the chat starts (`app.py`, top to bottom)

1. **Passcode gate.** Only if `AGPV_ACCESS_PASSCODE` is set.
2. **API key gate.** Uses `PURDUE_GENAI_KEY` if set, otherwise asks the user and keeps the
   key in `st.session_state` for that browser session only.
3. **Mode selector.** Guided or Expert, stored in `st.session_state["app_mode"]`.
4. **Profile form (Guided only).** Site location, role, solar experience, goal, optional
   details and datasheet. The site is geocoded to coordinates. The result is saved as
   `location_context` and `user_profile`. The datasheet upload is stored but panel specs
   currently come from `data/panel_specs.json` (the extraction feature is not working).

### One turn

Streamlit reruns the script on every interaction, so a turn is split in two: the chat
input stores the message under `pending_chat_question` and reruns, then the next run
processes it.

```text
user message
  -> route_conversation_turn            (llm/consultation_planner.py, 1 LLM call)
  -> geocode a newly mentioned location (clears the saved questionnaire state)
  -> one of four branches
```

**The router's output** (see `LLM_SYSTEM_TURN_ROUTER_PROMPT` in `llm/prompts.py`):

| Field | Meaning |
|---|---|
| `turn_type` | `general_chat`, `gather_info`, or `run_pvmaps` |
| `question` | Next question, only for `gather_info` |
| `known_facts` | Cumulative facts learned about the project |
| `mentioned_location` | Location text in the latest message, if any |
| `wants_solar_yield` | The user wants a solar energy number from a new run |
| `wants_crop_yield` | The user wants a crop yield from a new run |
| `panels` | `with`, `without`, or `unspecified` |
| `crop`, `sowing_date` | Extracted only if the user stated them |

The planner reports what was asked for. It does not choose models. One fixed Python rule
(`derive_analysis` in `services/guided_crop_request.py`) maps the fields to a run type:

| wants solar | wants crop | panels | Run type (`analysis`) |
|---|---|---|---|
| any | no | any | `solar` (PV only) |
| yes | yes | any except `without` | `solar_and_crop` |
| no | yes | `with` | `solar_and_crop` |
| any | yes | `without` | `crop_open_sky` (crop only) |
| no | yes | `unspecified` | inherits a pending request's choice, otherwise `crop_unspecified` (ask the user) |

A solar number requested together with a crop implies panels over the crop, so that is
always PV + crop. Keyword lists are deliberately not used for this decision.

**The four branches** (`app.py`, after the router call):

1. **`gather_info`** with a question, no pending crop request, and no crop wanted: show the
   question. Use sparingly; the router prompt discourages it.
2. **Crop path** (planner chose a crop run type on a non-`general_chat` turn, or the user is
   answering a pending crop request): resolve crop, sowing date, and run type, then ask
   for whatever is missing, in this order: site location, panels or no panels, crop, sowing
   date (must be a completed past year). When everything is known it runs
   `run_guided_open_sky_estimate` (crop only) or `run_recommended_pvmaps_estimate` with
   `crop` and `sowing_date` (PV + crop). A pending request is kept in
   `pending_crop_request` until the run completes. Answering with "just the solar yield"
   drops it. A general question while a request is pending is answered normally and does
   not disturb it (`is_crop_continuation` returns false for `general_chat`).
3. **`run_pvmaps` without a crop:** `run_recommended_pvmaps_estimate` (PV only).
4. **Everything else (`general_chat`):** research retrieval and an answer.
   `decide_rag_source` chooses whether to retrieve, `retrieve_for_source` searches the
   shared collections (and `retrieve_personal_context` adds personal-library excerpts),
   and `answer_general_agpv_question` writes the answer using the profile, location,
   latest run, conversation, and retrieved context. Sources appear in a "Retrieved sources"
   expander.

Every branch writes a trace entry (`add_llm_trace`) and a conversation-log row.

## 6. The three run types and their pipelines

All run records end up in `st.session_state["pvmaps_runs"]` with the same shape, so the
UI, comparisons, exports, and follow-up chat treat them uniformly:

```text
{analysis, label, location_context, input, output, crop_result, explanation,
 overrides, input_provenance, assumptions, user_request, duplicate_of_run}
```

### 6.1 PV only (`solar`)

`run_recommended_pvmaps_estimate` in `services/pvmaps_estimate_service.py`:

1. Require coordinates. Copy the session's saved questionnaire state (the baseline).
2. **Retrieve context** (`retrieve_for_source`, both collections, 2 chunks each) to
   ground the recommender. Failures are non-fatal.
3. **Recommend** (`llm/recommended_pvmaps_config.py`): one LLM call returns eight
   parameters (`panel_model`, `array_config`, `tilt`, `azimuth`, `albedo`, `pitch`,
   `gs_height`, `array_elevation`), a justification for each, and where each value came
   from. The prompt tells the model to keep already-set fields unless the user explicitly
   asks for a change.
4. **Validate, stage 1** (`llm/candidate_config_validator.py`): required fields, parsing
   and coercion through `questionnaire/parser.py`, and the GSVBF rules. Failure ends the
   turn with a "did not pass validation" message. Nothing is retried.
5. **Merge.** Fields that were unset are filled and become part of the baseline. A value
   the user explicitly changed is a one-off variant for this run only.
6. **Build** the nested PV-MAPS input (`questionnaire/to_pvmaps.py`), including panel
   specs from `data/panel_specs.json` (the `"default values"` entry is the default).
7. **Validate, stage 2** (`models/pvmaps/input_validator.py`): physical and numeric bounds,
   for example azimuth must be 90 or 180, albedo within 0 to 1, and array elevation above
   half the module height. This is the safety gate before MATLAB.
8. **Repeat check** (`services/run_repeat_notice.py`): if the PV input is identical to an
   earlier run, the explanation says so instead of silently showing the same result.
9. **Run** `run_pvmaps` (`models/pvmaps/matlab_runner.py`): starts a MATLAB engine, sets
   the `input` struct, calls the bundled `simulate`, collects yearly, monthly, and daily
   yield, and always quits the engine in a `finally` block.
10. **Explain** (`llm/output_generator.py`, one LLM call using the exact inputs, outputs, and
    provenance). Save the run, append a result card to the chat, and write the run log.

### 6.2 PV + crop (`solar_and_crop`)

`run_combined_estimate` in `services/combined_estimate_service.py`:

1. Fetch a full year of daily NASA POWER weather for the site and the sowing year
   (`models/simple/weather.py`).
2. `run_pvmaps(..., include_ground_light=True, light_year=year)` routes to
   `models/simple/pv_batch.py`. It starts a separate `matlab -batch` process (MATLAB must
   be on `PATH`, 600 s timeout) running the vendored PV-MAPS revision in
   `models/simple/vendor/`. That returns monthly ground light at 101 ground positions
   plus open-sky radiation.
3. `models/simple/light.py` expands the 12 monthly profiles to one row per calendar day.
   PV-MAPS simulates one representative day per month, so daily cloud variation inside a
   month is not reconstructed.
4. `run_simple` (`models/simple/matlab_runner.py`) validates that weather and light align,
   starts a MATLAB engine, runs `core_simple.m` with the PV light and again with open-sky
   light as a baseline, and returns mean grain yield, yield by ground position, maturity
   date, and the difference from open sky.

SIMPLE assumptions, recorded on every result: no water stress, fixed soil parameters, and
the sowing-year weather and light repeat if maturity crosses December.

### 6.3 Crop only (`crop_open_sky`)

`run_open_sky_crop_estimate`: same weather fetch, but sunlight is NASA's surface radiation
copied across the 101 positions, with no PV-MAPS run. The result cannot respond to any
panel setting, which is why the app takes care to ask whether panels are present. The
result card says "Crop-only run: no PV panels are modeled".

## 7. Expert mode

A single page (`app.py`, from `if ... == APP_MODE_EXPERT`):

- Radio: **Solar yield** or **Solar + crop yield**.
- Site location with an explicit geocode-and-confirm step.
- For crop runs: crop (from `CROP_FILES`) and sowing date.
- Input fields are generated from `models/pvmaps/pvmaps.json` through
  `models/pvmaps/descriptor.py`, rendered in a grid, and validated with
  `validate_pvmaps_input` plus the descriptor's own constraints.
- PV only goes through `run_expert_pvmaps_estimate`. PV + crop calls `run_combined_estimate`
  directly. There is no recommender in this mode.
- Results use the same cards (`render_simulation_result`, `render_crop_with_pv`), saved-run
  comparison, and exports as Guided mode.
- A follow-up chat ("Ask about this result") uses `answer_expert_followup_question` with a
  retrieval plan from `plan_expert_retrieval`.

## 8. Research retrieval (RAG)

**What is indexed.** Two collections in a persistent Chroma database at
`data/chroma_db/` (names in `constants.py`: `PAPERS_COLLECTION_NAME`,
`BOOKS_COLLECTION_NAME`, currently the `..._equations_v1` versions). Source PDFs are in
`papers/` and `books/`.

**Ingestion** (`rag/`):

```powershell
python -m rag.ingest papers <collection_name> --equation-aware
python -m rag.ingest books  <collection_name> --equation-aware
```

Use the collection names from `constants.py` so the app finds them. The docstring examples
in `rag/ingest.py` show older names. Equation-aware ingestion is resumable in page batches
(default 25 pages) and skips already-indexed pages. Stop ingestion before packaging.

- `docling` parses PDFs, and its `HybridChunker` chunks them using the
  `all-MiniLM-L6-v2` tokenizer.
- In equation-aware mode, each detected formula becomes its own record (LaTeX plus
  surrounding explanation) linked to a same-page parent chunk by term overlap.
- Embeddings use Chroma's default embedding function (MiniLM through ONNX, which may
  download on first use).

**Answering** (per general-chat turn):

1. `decide_rag_source` (LLM): retrieve or not. If research is needed it always searches
   both collections. Bad JSON falls back to retrieval.
2. Contextual query rewriting (`llm/retrieval_query.py`): turns a follow-up into a
   standalone query using at most 6 recent messages, with strict validation and a fallback
   to the original question. Disable with `AGPV_CONTEXTUAL_RAG=0`.
3. `retrieve_for_source`: each collection is queried independently (3 results each by
   default). For questions that look like they want math, 20 candidates are reranked with
   an equation bonus plus term overlap, and each equation hit gets its parent text
   attached.
4. The answerer sees the retrieved excerpts and must use only them for research claims.

**Personal library** (`services/personal_library.py`, `ui/personal_library.py`): users
add PDFs (max 20 MB and 100 pages), parsed in an isolated process and stored in a separate
local Chroma collection under the library root. It belongs to the Windows account running
the app, not to a browser visitor, so it is not safe for a shared multi-user deployment
without login and per-user storage paths. While personal PDFs exist, conversation logs stay
local.

Evaluation notes for retrieval are in `docs/rag_ab_evaluation.md`,
`docs/EQUATION_RAG_EVALUATION.md`, `docs/contextual_rag_demo_check.md`, and
`docs/equation_benchmark_demo_summary.md`.

## 9. The LLM layer

- **One client:** `llm/client.py` posts to the Purdue GenAI Studio chat-completions
  endpoint (OpenAI-style) with the user's bearer key, no streaming, and a 120 s timeout.
  The default model is `llama4:latest`. Swapping models means changing `DEFAULT_MODEL` or
  the `model` argument.
- **All prompts are in `llm/prompts.py`.** Several tell the model "do not call tools;
  return raw JSON". That wording exists because the model once returned tool calls
  instead of the requested JSON and broke a flow.
- **JSON in, JSON out:** most calls ask for JSON and parse it with
  `llm/json_utils.parse_json_response`. Every consumer must handle `None` (invalid JSON)
  with a safe fallback. Keep it that way when adding calls.

| User action | LLM calls |
|---|---|
| Any Guided chat message | 1 (router) |
| General question | + 1 (RAG source router) + 1 (answerer) |
| PV run | + 1 (recommender) + 1 (explainer) |
| PV + crop or crop-only run | + 1 (recommender, PV + crop only); the result summary sentence is templated, not an LLM call |
| Expert PV run | 1 (explainer) |

- **Observability:** `add_llm_trace` records each decision with inputs and outputs. Open
  the trace dialog from the app header to read it. It is the fastest way to debug why a
  turn went down a particular branch.
- **Known weakness:** the model sometimes ignores instructions, for example the rule not
  to repeat a question. Prefer enforcing rules in Python (as the run-type rule and
  validators do) over adding prompt text.

---

## 10. State, data, and logging

### Session state (per browser session, lost on refresh)

| Key | Holds |
|---|---|
| `session_id` | Random id used only to group log rows into one conversation |
| `user_api_key` | The user's own key (when no env var is set) |
| `access_passcode_ok` | Passcode gate result |
| `app_mode` | `non_expert` (Guided) or `expert`; `None` shows the mode selector |
| `user_profile`, `location_context` | Profile form answers and geocoded site |
| `chat_messages` | Visible conversation, including result-card markers (`type: pvmaps_run`) |
| `pvmaps_runs` | All saved run records (every run type) |
| `questionnaire_state` | Baseline PV parameters and their origins |
| `pending_chat_question` | A message waiting to be processed on the next rerun |
| `pending_crop_request` | A crop request waiting for missing details |
| `llm_trace` | The decision trace shown in the trace dialog |
| `datasheet` | Uploaded datasheet bytes (not yet used for panel specs) |
| `expert_*` | Expert mode runs, last run, location, and follow-up chat |

Nothing is stored server-side per user beyond logs and the personal library, so each
visitor to a shared link has isolated state.

### Files

| Path | Written by | Notes |
|---|---|---|
| `data/panel_specs.json` | Maintained by hand | Stored panel models. Must contain a `"default values"` entry, or PV runs fail. |
| `data/chroma_db/` | `python -m rag.ingest` | Shared vector index. Tracked in git, about 58 MB, so ingestion changes the committed binary. |
| `models/pvmaps/pvmaps.json` | Maintained by hand | Descriptor for PV-MAPS inputs and outputs; drives the Expert form and the results table. |
| `outputs/conversation_log.jsonl` | `services/conversation_log.py` | One row per turn. |
| `outputs/simulation_log.jsonl` | `services/simulation_log.py` | Compact record of each completed run (inputs, summaries, per-position crop profile, daily yield). |
| `outputs/*.csv` | Evaluation scripts, Expert logging | Gitignored. |
| Personal library root | `services/personal_library.py` | Per Windows account, outside the repo. |

### Telemetry and privacy

Each conversation turn is written to the local JSONL file and also posted to a remote
sink (a Google Apps Script web endpoint configured as a constant in
`services/conversation_log.py`, 4-second timeout, failures ignored). Questions and
answers are logged, so tell users, and change the endpoint or disable the post before
using the app with sensitive material. While a user has personal PDFs, logs stay local.

## 11. Testing and evaluation

### Unit and integration tests

```powershell
pytest                 # runs everything not marked integration
pytest tests/test_routing.py -q
```

- Tests are mostly offline and mock the LLM (`monkeypatch` on `call_llm`).
- **Tests that import `services.pvmaps_estimate_service` need the `matlab` module** because
  of the eager MATLAB import. On a machine without the MATLAB Engine, either install it or
  put a stub `matlab` package on `PYTHONPATH`.
- Notable test groups: routing (`test_routing.py`, `test_guided_crop_request.py`), input
  validation (`test_input_validator.py`, `test_candidate_config_validator.py`,
  `test_pvmaps_descriptor.py`), SIMPLE (`test_simple_*`, `test_open_sky_crop_estimate.py`),
  results display (`test_simulation_result.py`, `test_setup_summary.py`,
  `test_crop_inputs.py`), provenance (`test_parameter_provenance.py`), and retrieval
  (`test_equation_rag.py`, `test_contextual_retrieval.py`, `test_retrieval_failures.py`).
- A few tests are specific to Windows or MATLAB DLL behavior
  (`test_matlab_dll_conflict.py`, `test_matlab_runner_dependencies.py`).

### Evaluation scripts (`demos/`)

These call real services and write results to `outputs/` or `demos/`. They need an API key
or the indexed database. Run them from the repo root.

| Script | Measures |
|---|---|
| `evaluate_general_retrieval.py` | Source hit rate, first relevant rank, latency |
| `run_balanced_equation_eval.py`, `compare_equation_rag.py` | Equation hit rate, MRR@5, expected-term recall, source and page hits, old vs equation-aware retrieval |
| `evaluate_contextual_retrieval.py` | Effect of contextual query rewriting |
| `run_rag_ab_evaluation.py` | Paired RAG on/off answers |
| `ragas_eval_stage1..4_*.py` | RAGAS faithfulness, answer relevancy, context utilization |
| `evaluate_crop_routing.py` | Turn router accuracy for solar, PV + crop, crop-only, and ask-the-user phrasings |
| `matlab_pipeline.py`, `mock_pipeline.py`, `questionnaire_pipeline.py` | Command-line pipelines (the mock runner avoids MATLAB) |

Not yet evaluated: recommender quality (parameter coherence across varied scenarios),
routing at scale, and simulation outputs against a reference result.

## 12. Packaging and deployment

**How people run it today**

- Local install by following the student setup guide (`AgPV_Setup_and_Usage_Guide.docx`,
  covering MATLAB, Python, requirements, and the API key) or `docs/AgPV_Demo_guide.md`. The
  Word guide was not present in `docs/` when this was written, so ask the previous
  maintainer for the current copy. Install is slow but fully local.
- A temporary public link through **ngrok** pointing at a machine that runs the app, with
  `AGPV_ACCESS_PASSCODE` set and no `PURDUE_GENAI_KEY` so each visitor enters their own key.
  Source code stays on the host machine. MATLAB runs on the host, so simulations load the
  host.

**Packaging** (`packaging/`, see its README): builds a Windows folder with a launcher using
PyInstaller, with an optional PyArmor-protected build. It includes self-test and smoke-test
commands. MATLAB must still be installed on the target machine. Do not ship `build/`.

**Permanent deployment is undecided.** `docs/deployment_plan.md` describes a Docker plus RCAC
Geddes route. No Dockerfile exists in the repo yet. The hard constraints are:

- PV-MAPS and SIMPLE need **licensed MATLAB** and the MATLAB Engine. MATLAB licensing for a
  server or container must be settled with Purdue licensing before any container work.
- Every simulation starts MATLAB processes, which are heavy under concurrent use.
- The personal library and local logs assume one Windows account.

Suggested order of work (under discussion, not decided): confirm MATLAB licensing for a
server, try a lab machine or VM behind a tunnel, then consider containers.

## 13. Conventions

- Static labels, options, defaults, and validation messages go in `constants.py`.
- Prompts go in `llm/prompts.py`. When a prompt enumerates allowed values (for example the
  four crops), update the prompt and the code together.
- Keep the gate: nothing the LLM produces reaches MATLAB without passing deterministic
  validation. Prefer enforcing behavior in Python over adding prompt instructions.
- Display facts from saved run data, not from the LLM's explanation (see
  `ui/simulation_result.py`).
- Keep parameter provenance: every value has an origin (user, LLM, default, panel specs,
  expert form) and the result card shows it.
- Any new LLM call that expects JSON must handle `None` from `parse_json_response`.
- Line endings: `app.py` is entirely CRLF and `services/pvmaps_estimate_service.py` has mixed
  endings. Preserve them when editing so diffs stay small.
- Write a test for each new behavior; offline with a mocked LLM where possible.

## 14. Known issues and gotchas

**Environment**

- MATLAB is needed to launch the app, not only to simulate.
- Every PV-only and SIMPLE run starts its own MATLAB engine (slow start); PV + crop also
  spawns a `matlab -batch` process. The engine is quit in a `finally` block. Before that fix,
  leaked MATLAB processes accumulated and exhausted memory.
- A leftover `PURDUE_GENAI_KEY` in `.env` silently overrides the per-user key prompt.
- On Windows, a `ConnectionResetError [WinError 10054]` traceback from asyncio after a
  tunnel or VPN drop is harmless noise.

**Simulation inputs and limits**

- Azimuth is only 90 or 180. Tilt is recorded but unused for tracking. GSVBF is blocked
  because of an internal ground-irradiance failure in the bundled build.
- The default panel has a 4.8 m module height, so array elevation must exceed 2.4 m.
- Crops: maize, rice, sorghum, soybean. The sowing year must be a completed year, 1981 or
  later (NASA POWER). The weather fetch needs internet and has a 30 s timeout.
- Geocoding is city-level (Nominatim): "Lafayette, Indiana" gives a city centroid, not a field.
- The datasheet upload does not currently extract panel specs.
- The PV-MAPS crop light profile is one representative day per month.

**Behavior**

- Guided chat can repeat clarifying questions; there is no cap in code.
- A recommendation that fails validation ends the turn without a retry.
- The recommender has no encoded knowledge of which parameter combinations are coherent
  beyond range checks; rules are scattered across the prompt, `constants.py`, and two
  validators. The recommender prompt also still says crop yield is not modeled, which is
  outdated.
- Router accuracy depends on the model following instructions. `demos/evaluate_crop_routing.py`
  exists to measure it, but at the time of writing it had not been run against the live model.
- The shared telemetry endpoint receives conversation text (see section 10).
- The personal library is per Windows account and is unsafe for a shared server.
- `README.md` historically lagged the code; this guide is the more current reference.

**Streamlit**

- Streamlit reruns the whole script on every interaction. Long work must be guarded by
  session state (the `pending_*` keys exist for this reason). `st.caption` stretches in
  flex rows, which affected the header layout.

## 15. How to extend it

**Add a crop.** Add its calibrated `.mat` file under `models/simple/crop_specs/`, add an entry
to `CROP_FILES` in `models/simple/crops.py` (the Expert selector and crop-name parsing derive
from it), and update the crop list in the router prompt in `llm/prompts.py`. Add a test in
`tests/test_simple_runner_contract.py` style.

**Add or change a PV parameter.** Several places must agree: `models/pvmaps/pvmaps.json`,
`constants.py` (defaults, numeric fields, field schema, validation limits and messages),
`questionnaire/` (state, parser, `to_pvmaps.py`), `models/pvmaps/input_validator.py`,
`llm/candidate_config_validator.py` (required fields), the recommender prompt, the MATLAB
runners (`models/pvmaps/matlab_runner.py` and the field lists in
`models/simple/pv_batch.py`), and the results table. Consolidating these into the
descriptor is an open task.

**Add a new simulation model (tool).** Follow the controlled boundary in
`docs/model_interface.md`: structured inputs, validation, a runner, a structured output, then an
explanation. Produce the same run-record shape so cards, comparison, exports, and follow-ups
work. Extend the router fields and the `derive_analysis` rule rather than adding keyword checks.

**Add documents to the knowledge base.** Put PDFs in `papers/` or `books/` and run
`python -m rag.ingest <folder> <collection> --equation-aware` with the collection names from
`constants.py`. Re-run the retrieval evaluations afterward. Commit only if you intend to
update the shared index.

**Change a prompt safely.** Edit `llm/prompts.py`, update any examples in the same prompt,
run `tests/test_routing.py`, and for router changes run `demos/evaluate_crop_routing.py`
with a real key to check accuracy.

**Change the model.** Set a different `model` in `llm/client.py`. Compare on the evaluation
scripts before switching, because routing and JSON compliance vary by model.

## 16. Open work

From `README.md`, plus items identified later:

- Save each completed simulation before requesting its LLM explanation, so an API timeout
  cannot discard it.
- Move conditional parameter rules into the PV-MAPS descriptor and derive the prompt and UI
  from it; add coherence rules for parameter combinations with the lab's input.
- Evaluate the recommender on varied locations, goals, and configurations.
- Cap clarifying questions in code and let users request a run at any time.
- Validate simulation outputs against a reference dataset.
- Add a retry-with-error-feedback step when a recommendation fails validation.
- Re-enable datasheet extraction for panel specs.
- Decide permanent deployment and settle MATLAB licensing.
- Decide whether to try other language models (including a hosted one), with data policy and
  cost considered.
- Model selector, saved-run history improvements, and a user study with target users.

## 17. Glossary and contacts

| Term | Meaning |
|---|---|
| AgPV | Agrivoltaics: solar panels and crops on the same land |
| PV-MAPS | The lab's MATLAB photovoltaic simulator (solar energy yield, ground light) |
| SIMPLE | A MATLAB crop growth model giving grain yield |
| Ground light | Sunlight reaching the crop under the panels |
| Open sky | The same site without panels or shade |
| Pitch | Row spacing of the array |
| Albedo | Ground reflectivity |
| GSVBF | An array configuration that uses a ground-sculpting height (the repo does not spell out the acronym); currently unavailable |
| RAG | Retrieval-augmented generation: answers grounded in retrieved text |
| Router (planner) | The LLM step that classifies each chat turn |
| Provenance | The recorded origin of each parameter value |
| GenAI Studio | Purdue's on-premises LLM service (RCAC) |
| RCAC | Purdue's Rosen Center for Advanced Computing |

People: Prof. Muhammad Ashraful Alam (CEED group lead). Jabir Bin Jahangir (contact for the
SIMPLE crop integration and lab questions). Confirm current contacts before relying on this.
