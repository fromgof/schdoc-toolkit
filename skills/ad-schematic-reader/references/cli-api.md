# CLI API

Run the bundled Windows executable directly. Every invocation writes exactly one JSON response to stdout. Do not parse human-readable output and do not use `--help`; invalid usage also returns protocol JSON.

```powershell
<runtime> manifest --pretty
<runtime> inspect <input-path> --pretty
<runtime> snapshot <input-path> --out <snapshot-dir> --pretty
<runtime> verify <snapshot-dir> --pretty
```

## Commands

| Command | JSON action | Required input | Optional input | Purpose |
| --- | --- | --- | --- | --- |
| `manifest` | `runtime.describe` | none | `--pretty` | Report runtime version, parser version, API version, and actions. |
| `inspect` | `project.inspect` | `<input-path>` | `--pretty` | Parse a `.PrjPcb` or `.SchDoc`; return source closure and compact counts. |
| `snapshot` | `project.snapshot` | `<input-path>`, `--out <snapshot-dir>` | `--pretty` | Write a normalized, hash-checked snapshot. |
| `verify` | `artifact.verify` | `<snapshot-dir>` | `--pretty` | Check that every recorded source file still matches the snapshot. |
| `summary` | `project.summary` | `<snapshot-dir>` | `--pretty` | Return snapshot input, verification state, and aggregate counts. |
| `report` | `report.generate` | `<snapshot-dir>` | `--pretty` | Return BOM, decoded annotations, unconnected pins, possible stubs, and the manual power-review checklist. |
| `simulate` | `simulation.run` | `<deck-path>`, `--out <output-dir>` | `--ngspice <path>`, `--timeout <seconds>`, `--pretty` | Run an independent SPICE deck with external ngspice and save execution evidence. |
| `components` | `component.list` | `<snapshot-dir>` | `--designator`, `--sheet`, `--limit`, `--offset`, `--pretty` | Discover component occurrences. |
| `component` | `component.get` | `<snapshot-dir>`, `--designator <ref>` | `--sheet`, `--pretty` | Return one source-scoped component and its pin inventory. |
| `nets` | `net.list` | `<snapshot-dir>` | `--contains`, `--limit`, `--offset`, `--pretty` | Discover compiled nets. |
| `net` | `net.get` | `<snapshot-dir>`, exactly one of `--id <net-id>` or `--name <name>` | `--pretty` | Return one compiled net and endpoints. |
| `connection` | `connection.query` | `<snapshot-dir>`, `--designator <ref>`, `--pin <number>` | `--sheet`, `--other-designator`, `--other-pin`, `--other-sheet`, `--pretty` | Query one pin or prove the relation between two pins. |
| `request` | supplied JSON `action` | JSON from stdin or `--request-file <file>` | `--pretty` | Invoke the versioned JSON API directly. |

## Invocation Rules

- The JSON protocol uses UTF-8 for stdin and stdout, including Windows PowerShell pipes.
- Prefer a saved `.PrjPcb`. Use `.SchDoc` only when no project is available.
- `snapshot --out` must target a directory outside the source project root. Only `snapshot` and `simulate` write data.
- `simulate` requires a trusted, independently reviewed SPICE deck. It does not convert an Altium snapshot into a SPICE netlist. Omit `--ngspice` to search `PATH`; `--timeout` is a positive finite number of seconds, default `120`. Use a separate `--out` directory per operating condition.
- `--limit` must be at least `1`; `--offset` must be non-negative.
- A duplicate designator is not resolved by guessing. Add `--sheet`.
- A duplicate net display name is not resolved by guessing. Use `nets` to discover runtime `id` values, then call `net --id`.
- Run `verify` immediately before making a connection claim or treating report evidence as current when source files may have changed.
- A report `status: pass` describes report generation, not electrical design correctness. Possible stubs and checklist items still require review.
- A simulation `status: pass` is limited to the supplied deck and operating condition. Inspect measurements and warnings; exit code zero alone is not sufficient because the Runtime also rejects recognized numerical-failure signatures.

## Process Status

| Process exit code | Meaning |
| --- | --- |
| `0` | Response `status` is `pass`. |
| `1` | Response is `partial` or `fail`; inspect `diagnostics`. |
| `2` | CLI usage error; stdout still contains a JSON response with diagnostic `CLI_USAGE`. |

Always decide from the JSON `status`, `data`, and `diagnostics`, not only from the process exit code.

## Minimal Agent Workflow

```powershell
<runtime> inspect D:\Design\Board.PrjPcb --pretty
<runtime> snapshot D:\Design\Board.PrjPcb --out D:\AgentArtifacts\BoardSnapshot --pretty
<runtime> verify D:\AgentArtifacts\BoardSnapshot --pretty
<runtime> connection D:\AgentArtifacts\BoardSnapshot --designator U20 --pin 29 --sheet JTAG-USB.SchDoc --other-designator U1 --other-pin D20 --other-sheet FPGA1.SchDoc --pretty
```

Read `verification-rules.md` before translating the last response into prose.
