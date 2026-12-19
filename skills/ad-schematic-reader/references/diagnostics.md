# Diagnostics and Limits

Read the response in this order: `status`, `diagnostics[]`, then query-specific data. Never translate an error, warning, missing match, or stale snapshot into a connectivity conclusion.

## Status Handling

| Response condition | Required Agent behavior |
| --- | --- |
| `status: "pass"` and query `confirmed: true` | State only the supported connection fact with returned source evidence. |
| `status: "pass"` and query `confirmed: false` | Do not infer; explain the returned state. |
| `status: "partial"` | Treat all affected connection claims as unconfirmed. Read diagnostics and stop or request a complete saved input. |
| `status: "fail"` | Report the diagnostic code and path. Do not attempt a heuristic fallback. |
| `artifact.verify` returns `state: "stale"` | Recreate the snapshot before querying or answering. |

## Input and Parser Diagnostics

| Code | Meaning | Action |
| --- | --- | --- |
| `INPUT_NOT_FOUND` | Input path does not exist. | Correct the path or obtain the saved design. |
| `PARSER_UNSUPPORTED_FORMAT` | Input is not `.PrjPcb` or `.SchDoc`. | Supply a supported file. |
| `PARSER_IMPORT_FAILED` | Packaged parser could not load. | Stop and report the runtime failure. |
| `PROJECT_PARSE_FAILED` or `SHEET_PARSE_FAILED` | Backend could not parse the saved design. | Preserve the path and parser message; do not substitute visual reading. |
| `PROJECT_REFERENCE_MISSING` | A project-referenced source file is missing. | Restore the project closure and rerun. |
| `PROJECT_HIERARCHY_UNAVAILABLE` or `PROJECT_SHEETS_NOT_LISTED` | Project-level hierarchy could not be established. | Use only explicitly supported results; do not claim cross-sheet completeness. |
| `SYMBOL_PIN_PARSE_FAILED` | Symbol pin inventory could not be read. | Treat absent-pin conclusions as unknown. |

## Normalization Diagnostics

| Code | Meaning | Action |
| --- | --- | --- |
| `NET_ID_DUPLICATE` | Two distinct parser nets produced the same deterministic Runtime identity. | Treat the input as partial; do not use the affected net as connectivity proof. |
| `ENDPOINT_COMPONENT_AMBIGUOUS` or `ENDPOINT_COMPONENT_UNRESOLVED` | A compiled endpoint could not be mapped to one source component. | Qualify the affected relation as unconfirmed. |
| `ENDPOINT_SHEET_UNRESOLVED` | Endpoint sheet provenance is unavailable. | Do not use it for a sheet-specific conclusion. |
| `PIN_MULTI_NET` | One source pin maps to more than one compiled network. | Treat the pin relation as ambiguous. |
| `NETLIST_PIN_NOT_ON_SYMBOL` or `SYMBOL_PIN_MAP_MISSING` | Netlist and source symbol inventory disagree. | Do not infer absent pins or repair the mapping manually. |

## Report Diagnostics

| Code | Meaning | Action |
| --- | --- | --- |
| `ANNOTATION_PARSE_FAILED` | A sheet's raw text annotations could not be extracted. | Treat that sheet's annotation inventory as unavailable; connectivity evidence is unaffected unless another diagnostic blocks it. |
| `ANNOTATION_DECODE_PARTIAL` | Some annotation bytes required replacement characters. | Preserve the replacement text and report partial decoding; do not claim a complete annotation inventory. |
| `BOM_DESIGNATOR_MISSING` | A component has no usable designator. | Review `unresolved_components`; the affected item is excluded from BOM quantities. |
| `BOM_DESIGNATOR_CONFLICT` | Matching designators have conflicting value, library, or footprint identities. | Review all occurrences; do not guess which one belongs in the BOM. |

## Simulation Diagnostics

| Code | Meaning | Action |
| --- | --- | --- |
| `NGSPICE_DECK_NOT_FOUND` | The independent SPICE deck is absent. | Supply the reviewed deck; do not substitute a generated connectivity dump. |
| `NGSPICE_NOT_FOUND` | No ngspice executable was found on `PATH` or at the explicit path. | Install ngspice or pass `--ngspice` / `ngspice_path`. |
| `NGSPICE_DEPENDENCY_MISSING` | A file-valued `.include`, `.inc`, or `.lib` reference cannot be resolved. | Restore the model/include closure relative to the referencing deck. |
| `NGSPICE_DEPENDENCY_READ_FAILED` | A deck dependency could not be read while hashing its closure. | Fix access or file integrity before running. |
| `NGSPICE_VERSION_UNAVAILABLE` | The engine ran without a usable version response. | Treat this as a warning; preserve the run evidence and verify engine provenance separately. |
| `NGSPICE_START_FAILED` | The selected engine could not be started. | Check the executable and Windows runtime dependencies. |
| `NGSPICE_TIMEOUT` | The configured simulation timeout expired. | Inspect the saved partial output; do not infer convergence or completion. |
| `NGSPICE_EXIT_NONZERO` | ngspice returned a non-zero exit code. | Inspect the saved log and process output; treat the run as failed. |
| `NGSPICE_NUMERICAL_FAILURE` | A convergence, matrix, timestep, stepping, or fatal-analysis signature was found even if the exit code was zero. | Treat the affected analysis as failed and investigate the model and operating condition. |
| `NGSPICE_OUTPUT_WRITE_FAILED` | The report or process-output artifact could not be written. | Use a writable output directory and rerun. |

## Query Diagnostics

| Code | Meaning | Action |
| --- | --- | --- |
| `AMBIGUOUS_COMPONENT` | More than one component occurrence matches. | Rerun with `--sheet`. |
| `AMBIGUOUS_NET_NAME` | More than one compiled net shares the display name. | List nets, then select `net --id`. |
| `PIN_INVENTORY_UNAVAILABLE` | Pin inventory is partial or unknown. | Return `unknown`, not `unconnected`. |
| `CONNECTION_QUERY_INCOMPLETE` | Only one endpoint of a requested pair was specified. | Supply both other designator and pin, optionally sheet. |
| `NET_QUERY_MISSING_SELECTOR` | No valid net selector was supplied. | Use exactly one name or compiled ID. |

## Snapshot and Protocol Diagnostics

| Code | Meaning | Action |
| --- | --- | --- |
| `OUTPUT_PATH_INVALID` | Snapshot destination is inside the source root or invalid. | Use a separate artifact directory. |
| `SNAPSHOT_NOT_FOUND`, `SNAPSHOT_READ_FAILED`, or `SNAPSHOT_SCHEMA_UNSUPPORTED` | Snapshot cannot be loaded. | Recreate it using this runtime. |
| `SNAPSHOT_INTEGRITY_FAILED` | Snapshot or manifest hash check failed. | Discard the artifact and recreate it. |
| `MANIFEST_NOT_FOUND`, `MANIFEST_READ_FAILED`, `MANIFEST_SCHEMA_UNSUPPORTED`, or `MANIFEST_INVALID` | Snapshot metadata is absent or invalid. | Recreate the snapshot. |
| `SNAPSHOT_STALE` | One or more source files changed after snapshot creation. | Recreate the snapshot before answering. |
| `CLI_USAGE`, `REQUEST_READ_FAILED`, `REQUEST_JSON_INVALID`, `REQUEST_INVALID`, `REQUEST_FIELD_MISSING`, `REQUEST_FIELD_INVALID`, or `ACTION_UNSUPPORTED` | Invocation protocol is invalid. | Correct the command or JSON request; do not retry with guessed semantics. |

`UNEXPECTED_ERROR` is an implementation failure. Preserve the full JSON response for maintainers and make no source claim.
