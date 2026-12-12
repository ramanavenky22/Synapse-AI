# Synapse AI

Synapse AI is a repository-wide, dependency-aware framework for explainable bug localization and AI-assisted repair. It analyzes a local or GitHub repository, builds a file and symbol dependency graph, connects reported failures to relevant code, generates a targeted reproduction test, and proposes a structured repair in an isolated workspace.

The project is designed for evidence-first debugging. A repair is not treated as successful merely because an AI model produced a suggestion: Synapse applies the proposed change to a temporary copy of the repository and evaluates it against the reproduction test and available repository tests.

## Core workflow

```text
Repository URL or local path
        ↓
Isolated task workspace
        ↓
Repository manifest and dependency graph
        ↓
Automatic detectors or user bug report
        ↓
Dependency-aware bug localization
        ↓
Targeted reproduction test
        ↓
Gemini repair proposal
        ↓
Structured patch application and repair retries
        ↓
Validation and dependency-graph rebuild
        ↓
Approved GitHub branch and pull request
```

The system supports two entry points:

- **Automatic bug finding** for issues such as Python parse errors, unresolved internal imports, unresolved symbols, circular dependencies, and other structural findings supported by the detectors.
- **Bug Resolver** for a user-provided issue, stack trace, log, or reproduction description. The resolver uses the repository graph and relevant source context to localize the likely faulty files.

## Main capabilities

- Loads local repositories and public GitHub repositories into isolated workspaces.
- Traverses source files while filtering common generated, cache, and build artifacts.
- Parses supported Python and JavaScript source files and records files, functions, classes, imports, and calls.
- Resolves internal imports and represents repository relationships as a dependency graph.
- Ranks likely faulty files using bug text, stack traces, symbols, and dependency relationships.
- Generates targeted reproduction tests from the reported behavior and repository context.
- Uses Gemini to produce explainable root-cause reasoning and structured file changes.
- Applies exact `old_text` → `new_text` changes instead of trusting malformed raw AI diffs.
- Retries failed repair attempts with patch-application and test-output feedback.
- Runs existing tests, generated tests, and configured runtime scenarios in a temporary workspace.
- Rebuilds the dependency graph after an accepted repair.
- Provides a dry-run GitHub PR preview and, after approval, can create a branch, commit, push, and open a pull request through GitHub CLI.

## Repository layout

```text
streamlit_ui/                  Streamlit dashboard
synapse_ai/
  agents/                      Testing and repair agents
  ai_testing/                  AI-generated test extraction
  bug_finder/                  Automatic structural detectors
  bug_localization/            Dependency-aware localization
  dependency_graph/            Parsers, import resolution, graph builder
  evaluation/                  Fixtures and localization evaluation
  functional_testing/          Existing-test discovery and execution
  github_integration/          GitHub preview and PR workflow
  ingestion/                   Repository loading and manifest creation
  patching/                    Gemini context, proposals, and structured patches
  repair/                      Isolated repair loop and retry handling
  runtime_testing/             HTTP/API scenario execution
  validation/                  Patch and final validation
  workspace/                   Temporary task workspace management
tests/                         Automated project tests
evaluation/                    Benchmark template and evaluation documentation
main.py                        Command-line repository analysis entry point
```

## Requirements

- Python 3.11 or newer
- Git
- A virtual environment is recommended
- `gh` is required only for GitHub branch/PR delivery
- A Gemini API key is required for AI proposal and test-generation features

## Installation

From the project root:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install streamlit pytest requests certifi plotly pyvis
```

For the optional LangChain repair agent:

```bash
python -m pip install langchain langchain-google-genai
```

## Project-local Gemini configuration

Create a `.env` file in the project root. The file is ignored by Git and must never be committed:

```text
GEMINI_API_KEY=your_gemini_api_key
SYNAPSE_AI_MODEL=your_available_gemini_model
SYNAPSE_AI_TIMEOUT_SECONDS=120
```

Use a model that is currently available for the user’s Gemini API account. The application reads these values for proposal generation, AI-generated tests, and the optional LangChain repair agent.

## Run the dashboard

Activate the virtual environment and start Streamlit:

```bash
source .venv/bin/activate
python -m streamlit run streamlit_ui/streamlit_app.py
```

Open the displayed local URL, normally `http://localhost:8501`.

In the dashboard:

1. Enter a public GitHub URL or a local repository path.
2. Analyze the repository and review the dependency graph.
3. Use **Automatic Bug Finding** or enter a bug report and stack trace in **Bug Resolver**.
4. Review the localized files and AI context.
5. Generate and run the reproduction test.
6. Generate the repair proposal.
7. Run the repair agent in the isolated workspace.
8. Review validation results and the final patch.
9. Rebuild the graph and use the GitHub preview/PR action only after approving the result.

## Command-line repository analysis

The command-line entry point creates repository artifacts without starting the dashboard:

```bash
python main.py --repo /path/to/repository
```

A GitHub URL can be used instead of a local path:

```bash
python main.py --repo https://github.com/example/project
```

Useful options:

```bash
python main.py --repo /path/to/repository --json
python main.py --repo /path/to/repository --max-files 500
python main.py --repo /path/to/repository --manifest-out output/manifest.json
```

Generated analysis artifacts are written to `output/`, including the repository manifest, parsed-file records, resolved dependencies, and `dependency_graph.json`.

## Run tests

Run the project test suite from the repository root:

```bash
python -m pytest -q
```

The repair workflow may also execute a target repository’s own test command. If a repository has no discoverable test command, configure a command or runtime scenario before starting repair.

## Localization evaluation

The evaluator compares a filename/token-overlap baseline with Synapse’s dependency-aware localizer:

```bash
python synapse_ai/scripts/evaluate_localization.py \
  --benchmark evaluation/benchmark_template.json \
  --out output/localization_evaluation.json
```

The report includes Top-1 accuracy, Top-5 accuracy, mean reciprocal rank, and per-case rankings. Published comparison values should be supplied from their original sources; project mock values must be labeled as illustrative.

## GitHub delivery

The GitHub workflow uses the GitHub CLI and requires authentication outside the application:

```bash
brew install gh
gh auth login
gh auth status
```

Synapse first provides a dry-run preview containing the proposed branch, commit, PR title, explanation, patch, and test results. After user approval, it can create the branch, commit the validated patch, push it, and open the pull request.

Do not put GitHub tokens or Gemini keys in source files, README files, presentation files, or commits. Keep `.env` local and revoke any key that has accidentally been exposed.

## Design principles

1. **Repository context over isolated snippets** — localization uses dependency and call relationships, not only the line mentioned in a stack trace.
2. **Evidence before repair** — a targeted reproduction test should confirm the reported behavior before a repair is accepted.
3. **Structured changes over raw diffs** — exact file, old-text, and new-text fields make AI output safer to validate and apply.
4. **Isolation by default** — analysis and repair occur in temporary task workspaces.
5. **Human approval for delivery** — GitHub changes are previewed and require an explicit approval step.

## Current scope and limitations

Synapse AI is a research and capstone prototype. Detector coverage, language support, generated-test quality, runtime scenarios, and repair success depend on repository structure, available tests, model behavior, and configuration. A passing generated test is evidence for the tested behavior; it is not proof that every possible defect has been removed.

## Project contributors

The project was developed collaboratively by Chanukya Vejandla, Bhaskara Venkata Ramana Garbham, Jahnavi Shivakumar, and Sreya Atluri, with guidance from Prof. Vidhyacharan Bhaskar.
