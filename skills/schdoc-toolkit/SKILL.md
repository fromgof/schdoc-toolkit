---
name: schdoc-toolkit
description: Read, audit, validate, render and carefully edit Altium Designer .SchDoc schematics; validate explicit pin contracts and run independent ngspice assertions. Use for .SchDoc/.PrjPcb connectivity reviews, schematic drawing/editing, BOM/net evidence, save/readback workflows and schematic simulation. Do not infer missing connectivity, SPICE decks, hardware correctness or safety.
---

# SchDoc Toolkit

Install the repository into Python 3.12 with `python -m pip install .`. Use `ad-schematic-reader` for parser evidence and `schdoc-toolkit` for contracts, drafting checks, rendering, simulations and Altium operations.

## Evidence workflow

1. Keep the original design unchanged and write review artifacts outside its directory.
2. Read `skills/ad-schematic-reader/SKILL.md` and run `inspect`, `snapshot`, `verify`, `summary` and targeted queries. Use `report` for BOM, annotations, unconnected pins and possible stubs.
3. Record design intent independently in a `schdoc-toolkit/connection-contract/v1` JSON. Never derive an expectation from an unverified assumption and then call it independent proof.
4. Run `schdoc-toolkit validate contract.json`. A same-name net on one sheet must have the same reader `net_id`; `partial`, `unknown`, absent pins and stale snapshots fail the relevant evidence gate.
5. Run `schdoc-toolkit check` and `render` on the saved file. Inspect the full image and dense regions; geometry checks do not replace connectivity evidence.
6. When thresholds, timing or operating states matter, read `skills/draw-clear-schematics/references/ngspice.md`. Supply a separately reviewed deck, models, stimuli and numeric assertions. Do not infer the deck from the schematic.
7. State precisely which evidence passed and what remains unverified: Altium native compile/ERC, datasheet compliance, ratings, isolation, thermal, EMC and hardware testing as applicable.

## Altium mutation workflow

Read `docs/altium-editing.md` and `docs/schematic-conventions.md` before editing.

- Use a disposable copy, save documents and close Altium dialogs.
- Read live electrical endpoints with `schdoc-toolkit pins`; never guess a pin endpoint from its body location.
- `build` creates a new sheet and requires `--apply`. Use a reviewed `.SchLib`, start with parts when geometry is unknown, and retain the returned `pin_map`.
- `edit` requires `--apply --backup-dir`; `--save` is a separate deliberate choice. Resolve pin references before encoding and review every operation.
- Never run Altium edits concurrently. The shared exchange `bridge.lock` must remain in use.
- A mutation timeout has unknown outcome. Never retry automatically; inspect Altium, response files, document state and backup first.
- After saving, regenerate and verify snapshots, rerun the contract/check/render, and require native project compile/ERC separately. Backups contain only the last saved disk state.

## Simulation gate

Run `schdoc-toolkit simulate deck.cir --assertions assertions.json --out output-dir`. A pass requires zero exit, no recognized numerical-failure signatures and all numeric assertions. Execution without numeric assertions fails the toolkit gate. Declare model provenance and never equate convergence with hardware approval.
