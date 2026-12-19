---
name: ad-schematic-reader
description: Read verified Altium schematic connectivity from .PrjPcb projects or .SchDoc sheets, generate BOM, decoded text-annotation, unconnected-pin, and possible-stub reports, and optionally run independently authored ngspice decks through the installed Python JSON runtime. Use for sheet, component, pin, net, connection, BOM, schematic-review, power-review, or operating-condition simulation evidence tasks. Do not use for GUI automation, automatic SPICE-deck inference, or automatic circuit-function or safety conclusions.
---

# AD Schematic Reader

Use the runtime as the only source for connectivity claims. It uses the fixed `altium-monkey` backend and does not require Altium Designer or a GUI.

## Runtime

Install the repository into a Python 3.12 environment with `python -m pip install .`, then use the installed `ad-schematic-reader` command. This source-only Skill distribution does not contain an EXE. Altium Designer and GUI automation are not required for reading. The external ngspice executable is needed only for `simulate`.

Every command emits one JSON response on stdout. Prefer a `.PrjPcb` input; use a standalone `.SchDoc` only when no project is available.

## Workflow

1. Run `inspect <input>` and stop if its `status` is not `pass`.
2. Run `snapshot <input> --out <snapshot-dir>` outside the source project directory.
3. Run `verify <snapshot-dir>` before answering after any possible source-file change.
4. Run `summary`, then a narrow component, net, or connection query. Run `report` for BOM, decoded text annotations, unconnected pins, and possible stubs.
5. When a trusted independent SPICE deck, reviewed models, stimuli, and acceptance criteria are available, read `references/ngspice-review.md` and run `simulate <deck> --out <output-dir>` for each defined operating condition. Never infer a deck or model pin order from the snapshot.
6. Answer only from the returned structured evidence. For a power review, also read `references/power-review.md` and keep manual electrical judgments separate from parser and simulator evidence.

```powershell
ad-schematic-reader inspect <project-or-sheet> --pretty
ad-schematic-reader snapshot <project-or-sheet> --out <snapshot-dir> --pretty
ad-schematic-reader verify <snapshot-dir> --pretty
ad-schematic-reader summary <snapshot-dir> --pretty
ad-schematic-reader report <snapshot-dir> --pretty
ad-schematic-reader simulate <review-deck> --out <simulation-output> --ngspice <ngspice.exe> --timeout 120 --pretty
ad-schematic-reader component <snapshot-dir> --designator U1 --sheet FPGA1.SchDoc --pretty
ad-schematic-reader net <snapshot-dir> --name USB2_STP --pretty
ad-schematic-reader connection <snapshot-dir> --designator U20 --pin 29 --sheet JTAG-USB.SchDoc --other-designator U1 --other-pin D20 --other-sheet FPGA1.SchDoc --pretty
```

Use `components` and `nets` with `--limit` and `--offset` for discovery. Use `net --id` after a name lookup if a display name is ambiguous. Pass the returned runtime `net.id`; it is deterministic for unchanged source inputs with this fixed Runtime.

## Evidence Gate

- State that two pins are connected only when `status` is `pass`, `data.confirmed` is `true`, and `data.relation` is `connected`.
- State that one pin is connected or unconnected only when `status` is `pass` and `data.confirmed` is `true`.
- Treat `partial`, `unknown`, `not_in_source`, and a stale snapshot as non-confirmation. Report the returned state and diagnostics instead of filling gaps.
- Never infer a connection from matching net text, a filename, empty output, symbol appearance, or circuit knowledge.
- Cite the returned `source_file`, `sheet`, designator, pin, net ID, and net name when present.
- Treat `single_pin_networks` as possible stubs for review, not proven errors. Treat BOM `complete: false` or annotation `state` other than `complete` as incomplete report data.
- Do not infer circuit purpose, behavior, or safety from connectivity alone. The power-review checklist requires explicit manual evaluation and supporting datasheets.
- Run simulation only when an independent deck, reviewed models, stimuli, and acceptance criteria exist. Treat `simulation.run` `status: pass` as evidence for that exact deck and condition only; `design_review_status` remains `not_evaluated`.
- Reject non-zero exits, timeouts, and recognized numerical-failure signatures as failed simulations even if partial output exists. Never translate one passing operating condition into hardware approval.

## References

- Read [cli-api.md](references/cli-api.md) for exact command syntax, argument rules, and exit codes.
- Read [json-api.md](references/json-api.md) before sending `request` payloads or integrating the runtime programmatically. The formal schemas are in [schemas/v1](references/schemas/v1).
- Read [data-contract.md](references/data-contract.md) for normalized snapshot entities and response evidence fields.
- Read [verification-rules.md](references/verification-rules.md) before handling ambiguity, partial pin inventories, stale artifacts, or answer wording.
- Read [parser-backend.md](references/parser-backend.md) for the fixed `altium-monkey` integration, supported inputs, and parser boundaries.
- Read [diagnostics.md](references/diagnostics.md) when a command returns `partial` or `fail`.
- Read [power-review.md](references/power-review.md) before evaluating power topology, gate drive, BOM consistency, derating, or operating-condition coverage.
- Read [ngspice-review.md](references/ngspice-review.md) before running or interpreting a simulation deck.
- Read [runtime-package.md](references/runtime-package.md) when copying, rebuilding, or distributing the bundled executable.
