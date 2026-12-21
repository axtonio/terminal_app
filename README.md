# Terminal App

`terminal_app` is a Python utility package for terminal-oriented automation.
It groups helpers for:

- configuration loading from `.env`, `.yaml`, `.yml`, and `.json` files;
- logging to files and terminal streams;
- request helpers for SSH, cURL conversion, and browser/proxy automation;
- processing pipelines;
- formatting, path, and general-purpose utility functions.

## Installation

Activate the project environment and install the package in editable mode:

```bash
# locally
pip install -e .
# remote
pip install "terminal_app @ git+https://github.com/axtonio/terminal_app.git"
```

If you need optional integrations, install the relevant extras:

```bash
# locally
pip install -e ".[request_utils]"
pip install -e ".[google_sheets]"

# remote
pip install "terminal_app[request_utils] @ git+https://github.com/axtonio/terminal_app.git"
pip install "terminal_app[google_sheets] @ git+https://github.com/axtonio/terminal_app.git"
```

The `request_utils` package imports its browser dependencies explicitly and
requires the corresponding extra. Core processing and utilities do not require
these integrations. GPU discovery loads PyTorch only when needed, if available;
PyTorch is not a required dependency of this library.

## Python Usage

```python
from terminal_app.env import source
from terminal_app.logging import register_logger
from terminal_app.utils import AllParams

config = source("configs/dev/.terminal.env")
logger = register_logger("logs/app.log", name="app")
params = AllParams({"a": 1, "b": 2})

logger.info("Loaded %s keys", len(config))
print(params["all_params"] is params)
```

## Main Modules

- `terminal_app.env` for project configuration and `.env` / YAML / JSON loading.
- `terminal_app.logging` for file-backed loggers and terminal-aware handlers.
- `terminal_app.request_utils` for SSH, browser, and cURL helpers.
- `terminal_app.processing_utils` for staged file processing pipelines.
- `terminal_app.utils` for small reusable helpers and formatting utilities.

## Development

Use Python 3.11 and an isolated development environment. Install the optional
integrations too: quality checks inspect all production modules, including the
browser, SSH and Google Sheets helpers.

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev,request_utils,google_sheets]"
make format PYTHON=python
make quality PYTHON=python
python -m pytest -q
```

The repository vendors the shared Templates Python quality profile in
`.quality/`; its release is recorded in `.quality/VERSION`. `make format` sorts
imports and formats production code. `make quality` checks formatting, imports,
types, complexity, module size, architecture and unused code without changing
source files. The profile covers `src`; tests also provide references for the
unused-code analysis.

Dynamic imports through `importlib.import_module` and `__import__` are rejected,
including import aliases. GPU discovery has one documented line exception for
optional PyTorch; the rest of the module remains checked.

Analyzers and their pinned dependencies are installed automatically in a separate
`.quality-venv`. Keep the application's environment active when running either
Make target. Review formatting changes before committing. To run the same
quality check automatically before commits:

```bash
.quality-venv/bin/pre-commit install
```

GitHub Actions runs `make quality PYTHON=python` and the test suite on pull
requests and pushes to `main`, using Python 3.11. These tests run locally without
service credentials, browser sessions or calls to external integrations.

## Composable processing

`SequenceStages` passes successful items to its next child. `ParallelStages`
passes a separate metadata snapshot of the same input to every child and merges
only the fields each branch changed. Branch execution is currently sequential.
Conflicting edits reject the affected item with an explicit error.

```python
from pathlib import Path
from terminal_app.processing_utils.core import ParallelStages, SequenceStages, run_stages
from terminal_app.processing_utils.types import StageItem

pipeline = SequenceStages("evaluation", [
    prepare_stage,
    ParallelStages("metrics", [distance_stage, overlap_stage], pass_condition=any),
])
results = run_stages(
    [pipeline],
    filtered_files=[StageItem("attempt-1", Path("sample.py"), {})],
    use_meta=["evaluation/prepare"],
)
all_items, successful_items, errors = results["evaluation"]
```

Each result has `(all_files, filtered_files, errors)`. `all_files` retains each
input attempt once, including rejected attempts. Callbacks read `item.path`,
`item.meta` and `item.item_id`. Keep the original ID when changing a path or
combining branches. Each metadata JSON record and each exported pickle row
includes that ID under the reserved key `item_id`. Cache reads require an exact
match. Per-file writes require separate destinations for distinct attempts.
All producers must return `StageItem` with the original identity and use `StageError` for failures. Paths alone do not identify attempts.
Errors are keyed events with `StageError(item_id, path, stage, message)` values.
A leaf holds its own errors; composites aggregate their direct children's errors.
Final statistics should consume the target composite once rather than concatenate
its descendant snapshots.

Result keys and callback stage names are full paths such as
`evaluation/metrics/distance`. Callbacks run after their node completes, including
cache hits. **Transitions now transform a node's input before it executes**;
move transitions previously attached to the preceding stage onto their target.
The parallel `pass_condition` receives success booleans in declaration order.
Its separate `output_path_selector` receives ordered `BranchResult` objects;
the default uses the first successful branch's path. All metadata and errors
remain available regardless of which path is chosen.

`use_meta=[]` disables cache everywhere; a list of paths enables the named nodes
and their descendants. Unknown paths fail before execution. Boolean policies
remain available for older callers. Cache selection is resolved by `run_stages`,
not by the truthiness of the list. A leaf saves only its own statistics section
and associated file field, preserving newer sibling sections already on disk.
The caller supplies `file_key` explicitly; it is not inferred from `stats_key`.
Saving a new section through a metadata symlink creates a local file and leaves
the source unchanged. Cached paths are resolved relative to the source metadata.
Callbacks with nothing to save leave existing links untouched.

Worker exceptions, task timeouts and missing replies become item errors in both
safety modes. `process_timeout` also limits a non-isolated task; a dead worker's
outstanding items remain in `all_files` with their incoming metadata.
Timeout cleanup stops library-managed workers. Worker functions remain responsible
for external subprocesses they launch.

## Structured statistics

`calculate_stats` describes one selection; callers own grouping predicates and
any overall metrics. Its result contains `statistics`, `ratios`, and `summary`.

```python
from terminal_app.processing_utils.statistics import calculate_stats

result = calculate_stats(
    [("sample.stl", {"distance": 0.0, "invalid": False})],
    {
        "distance": {"kind": "statistics", "store_examples": True},
        "invalid": {
            "kind": "ratio", "store_examples": True,
            "classes": [{"value": True, "label": "Invalid"}, {"value": False, "label": "Valid"}],
        },
    },
)
```

Numeric summaries contain `{value, example}` for mean, median, min, max, standard
deviation and 25/75/90 percentiles. Representative examples are the nearest real
observation; standard deviation has no example. Zero values remain visible.
Ratio fields contain `observed_count`, `observed_ratio` and an ordered `classes`
array with `value`, `count`, `ratio` and the first available `example` per class.
Coverage divides observations by `summary.count`. Class proportions divide by
`observed_count`. A zero denominator gives `null`. Only missing and null values
are unobserved. JSON strings, booleans and numbers are distinct classes.

Expand field patterns against metric declarations before grouping. Pass all
explicit fields even for an empty selection. Missing kinds and unknown classes
are rejected.
Use the keyword argument `statistics` to select the exact numeric calculations.
The two additional statistics `best_second_gap` and `best_quantile_90_gap`
measure the distance from the best observation to the runner-up and to the
linearly interpolated 90th percentile. Set the field's `direction` to `min`
or `max`. Both gaps have null examples. Missing direction leaves both values
null. One observation gives a zero percentile gap and a null runner-up gap.

Use terminal_app.google_sheets.send_to_google to upload a report. Drive,
formatting and credential helpers are available in their respective modules.
The browser adapter uses Selenium directly. Supply host:port or URL-escaped
user:password@host:port. Credentials are scoped to challenges from that proxy.

### Local file aliases

`to_relative(data, root, reverse=False, *, resolve_symlinks=True)` follows
links by default. When recording a local reference such as `part_gt.stl`,
pass `resolve_symlinks=False` to preserve its name relative to the JSON
directory. This applies to paths and existing filenames inside nested lists
and mappings. Linked JSON metadata still resolves relative to its source
directory when read or materialized.

### Group ratios

Use `terminal_app.processing_utils.statistics.validate_ratios(groups)` on
the final grouped statistics before publication to check coverage, class
counts and proportions. A failed check identifies the group and field.

## Shared quality checks

The repository includes Python quality 2.0.4 from [usecoreai/Templates](https://github.com/usecoreai/Templates/tree/bb5c47cd06168d1ddd9578cb28c37fd04fb30d3a/code/quality/). With the development dependencies installed under Python 3.11, run `make quality PYTHON=python`.
