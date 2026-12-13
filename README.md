# AgPV AI Consultant

AI-assisted agrivoltaic planning prototype for the CEED group at Purdue.

This repository contains a Streamlit application that combines conversational
intake, validated PVMAPS inputs, MATLAB/PVMAPS simulation, the SIMPLE crop model,
research retrieval, and LLM-generated plain-language explanations.

**New to the codebase? Start with [`docs/KT_Guide.md`](docs/KT_Guide.md)**, the
knowledge-transfer guide covering architecture, setup, data flow, testing,
deployment, known issues, and how to extend the project.

## Repository Contents

The current prototype supports:

- Two modes: **Guided** (conversational) and **Expert** (direct input form).
- Location-aware solar-yield estimation with PV-MAPS.
- Crop-yield estimation with the SIMPLE model, either under a PV layout
  (PV + crop) or without panels (crop only), using NASA POWER weather.
- LLM-assisted discussion of AgPV planning tradeoffs.
- Research retrieval over CEED papers and two textbooks, plus a personal PDF
  library, with sources shown.
- Deterministic validation before MATLAB/PVMAPS is called.
- Result cards that show the inputs used, saved-run comparison, and
  Excel/CSV/transcript exports.
- Optional access passcode and per-user API keys for shared demo links.

Economic analysis and multi-model decision support are planned extensions.

## Current Application Flow

```text
user profile and optional site location
-> every chat message is classified (general question, intake, or run request)
-> general questions: research retrieval + grounded answer
-> run requests: the LLM reports what was asked for (solar, crop, panels)
   and a fixed rule picks PV only, PV + crop, or crop only
-> LLM proposes a PVMAPS configuration (PV runs)
-> Python validation checks the inputs
-> MATLAB runs PV-MAPS and/or SIMPLE
-> results, assumptions, and inputs are shown; the conversation continues
   with the result available as context
```

## Technology Stack

- Python
- Streamlit
- Purdue GenAI Studio API (default model `llama4:latest`)
- MATLAB Engine for Python
- PV-MAPS and the SIMPLE crop model (MATLAB)
- NASA POWER daily weather API
- ChromaDB, Docling, and sentence-transformer embeddings (retrieval)
- pandas, openpyxl, matplotlib
- geopy
- pytest

## Personal research library

In Guided or Expert mode, open **My library** to add searchable PDFs. The app
uses Docling to read PDF text and tables, indexes passages in a separate local Chroma collection,
and searches those passages alongside the shared CEED library when answering
general questions or Expert follow-ups. Answers list the retrieved sources.
Docling can also attempt OCR on scanned PDFs; results depend on scan quality. A PDF
may be at most 20 MB and 100 pages. Parsing a long PDF can take a few minutes.
To refresh a PDF indexed by an older version, add the same file again.

On Windows, the original PDFs and personal vector index live in
`%LOCALAPPDATA%\AgPV-Assistant\personal_library`, outside this repository.
The folder belongs to the Windows account running the app. Removing a PDF from
**My library** removes its stored original and index entries. While personal
PDFs are present, conversation logs are kept in that same local folder rather
than sent to the shared research sheet; the local log still contains questions
and answers. Relevant passages may be sent to the configured AI service to
answer a question.

This is local Windows-account separation, not browser-user authentication. A
future shared web deployment would need login and a user-scoped storage path
before different visitors could have private libraries on one server.

## Project Structure

```text
app.py          Streamlit application entry point (Guided and Expert modes)
constants.py    labels, defaults, validation limits, field schema, session keys
llm/            LLM client, all prompts, turn router, PV config recommender,
                answerers, retrieval routing, explanation generator
services/       run orchestration, provenance, geocoding, logging, exports,
                personal library, and other app services
models/pvmaps/  PVMAPS input descriptor, validators, runner, bundled runtime
models/simple/  SIMPLE crop model runner, weather, light conversion, crop specs
questionnaire/  PV input state, parsing, and PVMAPS conversion helpers
rag/            PDF parsing, chunking, equation handling, Chroma retrieval
ui/             result cards, plots, comparison views, export controls
data/           panel_specs.json and the shared Chroma index (data/chroma_db)
papers/, books/ source PDFs for the two research collections
demos/          evaluation and demo scripts
tests/          unit and integration tests
packaging/      separate Windows packaging (see packaging/README.md)
docs/           KT guide, design notes, evaluation notes, and demo guide
```

## Prerequisites

**MATLAB and MATLAB Engine for Python are required just to launch this app --
not only to run a PVMAPS simulation.** `models/pvmaps/matlab_runner.py` does
`import matlab.engine` at module load time, and that module is imported
eagerly as soon as `app.py` starts, before any mode is even selected. Without
a working MATLAB Engine for Python install, the app will fail on startup.

- Install a licensed copy of MATLAB.
- Install the matching `matlabengine` PyPI package for your exact MATLAB
  release (each `matlabengine` version supports exactly one MATLAB release --
  see the pin note in `requirements.txt`, and check the "Required MathWorks
  Products" on each release's PyPI page if your MATLAB version differs).
- A Purdue GenAI Studio API key (see `docs/AgPV_Demo_guide.md` for how to get
  one) -- this can be entered directly in the app on first launch, no `.env`
  file required.

## Setup

Create and activate a virtual environment:

```powershell
python -m venv .venv
.\.venv\Scripts\activate
```

Install Python dependencies:

```powershell
pip install -r requirements.txt
```

Optionally, create a `.env` file in the repository root if you don't want to
re-enter your API key every time you launch the app:

```text
PURDUE_GENAI_KEY=your_api_key_here
```

The `.env` file should not be committed. If you skip this, the app will ask
for your API key in the browser on first launch instead. Do not keep a real key
in `.env` on a machine that serves other users: it replaces the per-user key
prompt for everyone.

Other optional environment variables: `AGPV_ACCESS_PASSCODE` (adds a passcode
screen for shared links), `AGPV_CONTEXTUAL_RAG` (set to `0` to turn off
contextual query rewriting), and `AGPV_PERSONAL_LIBRARY_ROOT` (personal library
folder). See `docs/KT_Guide.md`, section 3.

## Running the App

```powershell
streamlit run app.py
```

See Prerequisites above -- MATLAB and a matching MATLAB Engine for Python
install are required for the app to start at all, not just to run PVMAPS.

## Testing

Run tests with:

```powershell
pytest
```

## Data and Large Files

Large local datasets, MATLAB data files, generated outputs, API keys, and
environment-specific files should not be committed directly unless they are
small, public, and required for the repository to run.

Use Git LFS or a shared lab storage location for large files when needed.

## Current Status

This is an active research prototype. The main development goal is to turn
PVMAPS into one background tool within a broader AgPV assistant, rather than
making the conversation end after one simulation.

## Development Targets

The guided conversation, routed research retrieval, optional PVMAPS runs, and
saved-run comparison are implemented. The next tasks focus on making their
results easier to inspect and evaluating their quality.

### Near term

- [x] Add one per-session Excel download for successful PVMAPS runs. The Runs
  sheet contains run ID, location, finalized inputs and their origins,
  annual/monthly yield, and units; Daily yield contains ordered day indices and
  values. Exports use saved data and do not need an LLM request.
- [x] Place one results-download control after the simulation explanation so it
  does not interrupt the result, assumptions, and explanation flow.
- [x] Disable the expert-mode tilt control for tracking and GSVBF, mark the
  retained schema value as unused in reports, and prevent explanations from
  presenting it as an operating angle.
- [x] Generalize the PVMAPS recommender prompt by removing example numbers that
  could anchor recommendations and by labeling unsupported choices as
  provisional assumptions rather than optimized values.
- [ ] Save each completed simulation before requesting its LLM explanation, so
  an API timeout cannot discard the result.
- [ ] Move conditional parameter rules, such as tilt applying only to fixed
  arrays and ground-sculpting height applying only to GSVBF, into the shared
  PVMAPS descriptor. Derive recommender schema context and UI behavior from that
  descriptor instead of maintaining duplicate rules in prompts and constants.
- [ ] Evaluate the recommender on a fixed set of varied locations, user goals,
  and fixed/tracking/GSVBF requests. Check schema validity, parameter
  applicability, provenance, unsupported optimization claims, and whether
  different contexts produce appropriately different configurations.
- [ ] Create a paired RAG-on/RAG-off evaluation using the same logged user
  questions, model, prompt, and conversation context. Record both answers and
  retrieved sources; score answer quality and support with a human-reviewed
  rubric rather than text similarity alone.
- [ ] Add a test-only RAG toggle to make paired evaluation reproducible.
- [ ] Confirm the GenAI Studio models available to users, add a model selector,
  and record the model used with each response. Hold the model fixed in RAG
  comparisons.
- [ ] Pass the user's selected simulation comparison to chat so follow-up
  answers can discuss the actual runs, reference run, changed inputs, and
  calculated differences.
- [ ] Ask for missing site or equipment evidence before making practical
  suitability claims; evaluate responses against real user questions.

### Student access and evaluation

- [ ] Clarify whether the proposed local distribution is a Windows executable,
  Python package, or repository setup script; verify the separate MATLAB,
  MATLAB Engine, PVMAPS, and license requirements for that route.
- [ ] After the install route is verified, write the student setup guide and
  record a short installation and usage demo.
- [ ] Benchmark retrieval on representative questions before adding query
  rewriting. Test whether relevant conversation context improves the retrieved
  evidence.
- [ ] Test the report and comparison workflow with target users. Record where
  they misunderstand assumptions, units, or supported conclusions.

### Later extensions

- [ ] Add saved-run history and comparison to expert mode.
- [ ] Extract and validate panel specifications from uploaded datasheets.
- [ ] Assess additional PVMAPS outputs and plots only where they support a user
  decision, including power profiles and tracking angles when applicable.
- [ ] Integrate and evaluate the group's quick solar-yield ML model as a second
  estimate tool.
- [ ] Plan Purdue-restricted hosting with RCAC, including allocation, MATLAB
  licensing, access controls, and API-key handling.
