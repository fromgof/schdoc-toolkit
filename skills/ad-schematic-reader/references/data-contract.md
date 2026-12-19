# Data Contract

## Response Envelope

Every command returns:

```json
{
  "api_version": "v1",
  "status": "pass | partial | fail",
  "ok": true,
  "read_only": true,
  "data": {},
  "diagnostics": [],
  "meta": {
    "request_id": "...",
    "action": "...",
    "runtime_version": "...",
    "runtime_mode": "python | packaged",
    "parser_backend": {"name": "altium-monkey", "version": "..."}
  }
}
```

`ok` is true only for `status: pass`. `project.snapshot` and `simulation.run` are write actions and require explicit output directories. Snapshot output must be outside the source project root. Simulation output receives a run report and process logs; the trusted deck may also write files according to its own SPICE commands.

## Actions

| CLI command | JSON action | Required inputs | Result |
| --- | --- | --- | --- |
| `manifest` | `runtime.describe` | none | Runtime and protocol capability metadata |
| `inspect` | `project.inspect` | `input_path` | Source closure, sheets, counts, parser diagnostics |
| `snapshot` | `project.snapshot` | `input_path`, `output_dir` | `snapshot.json` and `manifest.json` paths |
| `summary` | `project.summary` | `snapshot_dir` | Snapshot summary and verification state |
| `report` | `report.generate` | `snapshot_dir` | BOM, annotations, connectivity-review findings, and manual power checklist |
| `simulate` | `simulation.run` | `deck_path`, `output_dir` | ngspice execution, hashes, logs, diagnostics, and explicit review scope |
| `components` | `component.list` | `snapshot_dir` | Filtered, paged component summaries |
| `component` | `component.get` | `snapshot_dir`, `designator` | Full component and available pins |
| `nets` | `net.list` | `snapshot_dir` | Filtered, paged net summaries |
| `net` | `net.get` | `snapshot_dir`, `name` or `net_id` | One compiled net and all endpoints |
| `connection` | `connection.query` | `snapshot_dir`, `designator`, `pin` | One pin or two-pin relation |
| `verify` | `artifact.verify` | `snapshot_dir` | `current` or `stale` source state |

`request` accepts a JSON action object from stdin or `--request-file`. The Skill's formal request schema is `references/schemas/v1/request.schema.json`; response and snapshot schemas are in the same directory.

## Snapshot Entities

- `source_files[]`: Project closure with per-file SHA-256. Do not use names as connection evidence.
- `sheets[]`: Sheet filename, path, title, hierarchy metadata when available, and `annotation_state` (`complete`, `partial`, or `unavailable`).
- `components[]`: Source-scoped component occurrence. `component_origin` is either `compiled_project` or `source_symbol_group`.
- `pins[]`: Pin number, display metadata, explicit `connection_state`, net identity, and evidence fields.
- `nets[]`: Runtime-deterministic compiled net `id`, display name, source sheets, and endpoints. The Runtime derives `id` from canonical compiled connectivity evidence and excludes backend-local UIDs from the snapshot. An `id` is stable for unchanged inputs under the same Runtime version, but it may change when compiled evidence changes.
- `endpoints[]`: Net endpoint identity, role, mapped component ID, sheet, exact parser connection point when present, and mapping state.
- `annotations[]`: RECORD=4 text with source sheet, source file, record-stable ID, optional coordinates, and decode state. Empty or unavailable extraction is distinguished by sheet `annotation_state`.

Snapshots use `ad-schematic-reader/snapshot/v2`. Recreate v1 snapshots with this runtime instead of treating missing annotations as empty annotations.

`pin_inventory_state` has three values:

- `complete`: The source symbol inventory is safe for `unconnected` conclusions.
- `partial`: A multi-sheet or multi-part source occurrence exposes only parser-proven endpoint pins. A requested absent pin is `unknown`, not `unconnected`.
- `unknown`: Symbol pins could not be read or mapped. Do not make a pin conclusion.

## Connection Result

For a one-pin query, inspect `data.primary` and `data.confirmed`. A connected pin includes `data.network` and `data.connected_to` endpoint evidence.

For a two-pin query, inspect all of:

```json
{
  "data": {
    "primary": {"state": "connected"},
    "other": {"state": "connected"},
    "relation": "connected | not_connected | unknown",
    "confirmed": true
  }
}
```

Use the compiled net `id` to prove same-net membership. The display `name` is descriptive only.

## Report Result

`report.generate` returns `report_schema: ad-schematic-reader/report/v1` and four sections:

- `bom`: Groups by normalized value, library reference, and footprint after deduplicating matching logical designators. Missing or conflicting designators are listed in `unresolved_components`, excluded from quantities, and make the report partial. `UNANNOTATED_DESIGNATOR` is a review flag.
- `annotations`: All decoded RECORD=4 text, including Chinese GBK/UTF-8 text. `state: partial` means at least one sheet is unavailable or contains replacement decoding.
- `connectivity_issues`: Explicit unconnected pins and `single_pin_networks`. The latter are `possible_stub` review candidates, not proven errors; inspect ports and other endpoints before drawing conclusions.
- `power_review`: A six-item `not_evaluated` checklist referencing `power-review.md` and `ngspice-review.md`. The runtime does not assign electrical pass/fail states.

The response `status` is `partial` when source connectivity, BOM identity, or annotation extraction is incomplete. Findings such as unconnected pins do not by themselves make an otherwise complete report partial.

## Simulation Result

`simulation.run` returns `simulation_schema: ad-schematic-reader/simulation/v1` and writes `simulation.json` under the explicit output directory. Its `data` contains:

- `deck` and `dependencies[]`: Absolute paths and SHA-256 hashes for the independent deck and recursive `.include` / `.inc` / file-valued `.lib` closure. Missing dependencies have `exists: false` and prevent execution.
- `engine`: The resolved external ngspice path and version when available. `bundled` is always false.
- `command`, `working_directory`, and `execution`: The exact batch invocation, exit code, timeout state, and duration. `execution.attempted` distinguishes an engine run from validation failure.
- `artifacts`: Paths to the JSON report, ngspice log when created, and captured stdout / stderr after an attempted run.
- `diagnostics`: The same structured diagnostics returned in the response envelope.
- `design_review_status: not_evaluated` and `scope_note`: A mandatory boundary stating that the supplied model and operating condition do not prove hardware correctness or safety.

Simulation `status: pass` requires exit code zero and no recognized numerical-failure signature. Non-zero exit, timeout, missing engine or dependency, and recognized convergence / matrix / timestep failures return `fail`. Evaluate `.print`, `.measure`, waveforms, warnings, and acceptance limits manually; this Runtime does not infer hardware approval from simulator output.
