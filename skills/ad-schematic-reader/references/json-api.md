# JSON API

Use `request` when an Agent needs a stable machine-to-machine interface instead of command-specific arguments. The action names are versioned by the response field `api_version: "v1"`.

```powershell
'{"action":"runtime.describe","request_id":"runtime-check"}' | <runtime> request --pretty
<runtime> request --request-file D:\AgentArtifacts\request.json --pretty
```

The request must be one JSON object. `request_id` is optional and is echoed in `meta.request_id`; use it to correlate logs.

## Actions and Fields

| Action | Required fields | Optional fields |
| --- | --- | --- |
| `runtime.describe` | none | `request_id` |
| `project.inspect` | `input_path` | `request_id` |
| `project.snapshot` | `input_path`, `output_dir` | `request_id` |
| `project.summary` | `snapshot_dir` | `request_id` |
| `report.generate` | `snapshot_dir` | `request_id` |
| `simulation.run` | `deck_path`, `output_dir` | `ngspice_path`, `timeout_seconds`, `request_id` |
| `component.list` | `snapshot_dir` | `designator`, `sheet`, `limit`, `offset`, `request_id` |
| `component.get` | `snapshot_dir`, `designator` | `sheet`, `request_id` |
| `net.list` | `snapshot_dir` | `contains`, `limit`, `offset`, `request_id` |
| `net.get` | `snapshot_dir`, exactly one of `name` or runtime `net_id` | `request_id` |
| `connection.query` | `snapshot_dir`, `designator`, `pin` | `sheet`, `other_designator`, `other_pin`, `other_sheet`, `request_id` |
| `artifact.verify` | `snapshot_dir` | `request_id` |

`limit` is an integer of at least `1`; `offset` is a non-negative integer. `timeout_seconds` is a finite number greater than zero and defaults to `120`. All required text fields must be non-empty after trimming. `simulation.run` requires an independent deck and external ngspice; read `ngspice-review.md` before using it.

## Examples

Create a snapshot:

```json
{
  "action": "project.snapshot",
  "request_id": "snap-001",
  "input_path": "D:\\Design\\Board.PrjPcb",
  "output_dir": "D:\\AgentArtifacts\\BoardSnapshot"
}
```

Generate the combined review report:

```json
{
  "action": "report.generate",
  "request_id": "report-001",
  "snapshot_dir": "D:\\AgentArtifacts\\BoardSnapshot"
}
```

Run one independently authored simulation deck:

```json
{
  "action": "simulation.run",
  "request_id": "simulation-001",
  "deck_path": "D:\\Review\\power.cir",
  "output_dir": "D:\\AgentArtifacts\\PowerNominal",
  "ngspice_path": "C:\\Tools\\ngspice\\ngspice.exe",
  "timeout_seconds": 120
}
```

Prove a two-pin relation:

```json
{
  "action": "connection.query",
  "snapshot_dir": "D:\\AgentArtifacts\\BoardSnapshot",
  "designator": "U20",
  "pin": "29",
  "sheet": "JTAG-USB.SchDoc",
  "other_designator": "U1",
  "other_pin": "D20",
  "other_sheet": "FPGA1.SchDoc"
}
```

Fetch an ambiguous display-name net only after selecting the exact Runtime ID
returned by `net.list`:

```json
{
  "action": "net.get",
  "snapshot_dir": "D:\\AgentArtifacts\\BoardSnapshot",
  "net_id": "net:v1:0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
}
```

## Response Rules

Every response uses the envelope documented in `data-contract.md`.

- `status: "pass"` permits an answer only if the query-specific `confirmed` field also supports it.
- `status: "partial"` means the runtime intentionally withholds a definitive conclusion.
- `status: "fail"` means no requested conclusion was produced.
- `project.snapshot` and `simulation.run` are the responses with `read_only: false`.
- Parser version and runtime mode are in `meta.parser_backend` and `meta.runtime_mode`.

For the formal contracts, load exactly the schema required by the integration:

- `schemas/v1/request.schema.json`
- `schemas/v1/response.schema.json`
- `schemas/v1/snapshot.schema.json`

Read `diagnostics.md` for failure handling and `verification-rules.md` before making connectivity statements.
