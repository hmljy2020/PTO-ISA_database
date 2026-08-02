# pto-isa_benchmark

`pto-isa_benchmark` is a small benchmark pipeline for generating PTO-ISA test kernels, building them for Ascend AI Core, profiling them with `msprof`, and storing the extracted metrics as CSV data.

The repository is centered around a simple flow:

1. Read benchmark cases from [`data/inputs.yaml`](data/inputs.yaml).
2. Render `kernel.cpp`, `main.cpp`, and `CMakeLists.txt` from Jinja templates in [`templates/`](templates/).
3. Build the generated case with `cmake` and `make`.
4. Run `msprof op ./bin/run_test`.
5. Extract utilization and conflict metrics from the generated `OPPROF*` directory into [`data/results.csv`](data/results.csv).
6. Merge successful cases into a history database grouped by SOC version and operator name.

## Repository layout

- [`run.sh`](run.sh): runs the profiling pipeline and then merges the results into history storage.
- [`scripts/run_profiling.py`](scripts/run_profiling.py): generates code, builds it, runs profiling, and writes `data/results.csv`.
- [`scripts/merge_data.py`](scripts/merge_data.py): merges the current input/result pair into the history database.
- [`scripts/config.py`](scripts/config.py): central configuration for paths, SOC version, run mode, cleanup behavior, and merge targets.
- [`templates/`](templates/): Jinja2 templates for generated source files.
- [`data/inputs.yaml`](data/inputs.yaml): benchmark case definitions.
- [`data/results.csv`](data/results.csv): flattened profiling output for the latest run.
- [`code/`](code/): per-case generated source/build directories.

## Prerequisites

This project is not self-contained. It expects a working local Ascend development environment and a local `pto-isa` checkout.

Required tools and libraries:

- Python 3
- `PyYAML`
- `Jinja2`
- `pandas`
- `cmake`
- `make`
- `bisheng`
- `msprof`
- Ascend CANN runtime / headers / libraries

Environment assumptions in the current code:

- `ASCEND_HOME_PATH` must be set before running the build.
- Ascend driver headers are expected under `/usr/local/Ascend/driver`.
- PTO-ISA headers are expected under `/home/chao/pto-isa/include`.
- History output is currently configured to write to `/home/chao/pto-isa/pto-isa_benchmark/history`.

If your machine uses different locations, update [`scripts/config.py`](scripts/config.py) and the include path in [`templates/CMakeLists_template.j2`](templates/CMakeLists_template.j2).

## Configuration

The main knobs live in [`scripts/config.py`](scripts/config.py):

- `YAML_FILE`: input case file
- `TEMPLATE_DIR`: Jinja template directory
- `BASE_CODE_DIR`: directory used for generated case sources
- `RESULTS_DIR`: location for the latest merged CSV output
- `HISTORY_DIR`: root of the persistent benchmark history database
- `SOC_VERSION`: target SOC, for example `Ascend910B3`
- `RUN_MODE`: currently intended to be `npu` or `cpu`
- `AUTO_CLEANUP`: whether to remove generated build directories after each case
- `MERGE_PAIRS`: `(yaml, csv)` pairs that should be merged into history

## Input format

Each entry in [`data/inputs.yaml`](data/inputs.yaml) describes one benchmark case. The checked-in example includes:

- `case_name`
- `kernel_arch`
- `tile_groups`
- `op_name`
- `op_args`
- `id`

The templates also support fields such as `global_tensors` and `test_name` when present.

Example:

```yaml
- case_name: TADD_float_32x64_full_same
  kernel_arch: dav-c220-vec
  tile_groups:
    - group_name: T
      Loc: TileType::Vec
      Element: float
      Rows: 32
      Cols: 64
      BFractal: BLayout::RowMajor
      RowValid: 32
      ColValid: 64
      SFractal: SLayout::NoneBox
      SFractalSize: TileConfig::fractalABSize
      PadVal: PadValue::Null
      Compact: CompactMode::Null
      variables:
        - name: srcX
          address: "0x00000000"
        - name: srcY
          address: "0x00002000"
        - name: dst
          address: "0x00004000"
  op_name: TADD
  op_args: dst, srcX, srcY
  id: 1b355c27c8d62a3c9e3b8c1c93ef260e
```

## Running

To execute the full pipeline:

```bash
bash run.sh
```

This is equivalent to:

```bash
python scripts/run_profiling.py
python scripts/merge_data.py
```

During execution, the pipeline will:

- create a generated directory under [`code/`](code/) for each case
- render source files from the templates
- configure and build the case
- profile `build/bin/run_test` with `msprof op`
- parse `PipeUtilization.csv` and `ResourceConflictRatio.csv`
- append one row per case to [`data/results.csv`](data/results.csv)
- merge successful rows into the history database

If `AUTO_CLEANUP` is `True`, the per-case `build/` directories are deleted after extraction.

## Output data

[`data/results.csv`](data/results.csv) stores flattened profiling metrics such as:

- `aic_total_cycles`
- `aiv_total_cycles`
- `*_cycles`
- `*_ratio`
- `success`

Failed cases are still recorded, with `success=False` and an `error_message` column when available.

## History database layout

`scripts/merge_data.py` stores merged data under:

```text
<HISTORY_DIR>/<SOC_VERSION>/<op_name>/
```

Each operator directory contains:

- `inputs.yaml`: the unique case definitions for that operator
- `results.csv`: the accumulated benchmark rows for that operator and SOC

Case identity is derived from the case contents. If an input case has no `id`, one is generated automatically from a normalized hash of the YAML fields.

## Notes

- The repository currently assumes a local environment used for Ascend kernel development; several paths are hardcoded and should be treated as machine-specific defaults.
- `run.sh` does not create a Python virtual environment or install dependencies.
- There is no formal test suite in this repository at the moment; validation is mainly done by running the benchmark flow end to end.
