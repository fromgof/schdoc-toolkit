# Parser Backend

The runtime has one fixed parser backend: `altium-monkey==2026.8.11.post1`. It is not a candidate or fallback. The runtime does not automate Altium Designer, open a GUI, or infer electrical connectivity from rendered graphics or net-name text.

## Actual Backend Calls

For a `.PrjPcb`, the adapter calls:

```python
from altium_monkey import AltiumDesign

design = AltiumDesign.from_prjpcb(project_path)
design_json = design.to_json()
netlist_json = design.to_netlist().to_json()
```

For a standalone `.SchDoc`, the adapter calls:

```python
from altium_monkey import AltiumSchDoc
from altium_monkey.altium_netlist_single_sheet import AltiumNetlistSingleSheetCompiler

schematic = AltiumSchDoc(str(sheet_path))
netlist_json = AltiumNetlistSingleSheetCompiler(schematic).generate().to_json()
```

The adapter additionally reads `AltiumSchDoc.components`, each component's `pins`, and its parameter fields to build a source symbol inventory. The normalizer combines this inventory only with compiled netlist endpoints and retains source sheet context.

## Input Behavior

- A `.PrjPcb` is preferred because its compiled netlist can represent project-level connectivity.
- A `.SchDoc` is supported but compiles only that sheet; it cannot prove project-level cross-sheet relations.
- The runtime reads saved files on disk. Unsaved Designer edits are invisible.
- The adapter reads `DocumentPath=` records from the project file to construct the source closure and hashes those inputs in snapshots.
- Missing referenced `.SchDoc` sheets, project hierarchy issues, and parser exceptions remain diagnostics. Referenced `.PcbDoc` and `.SchLib` files are retained as provenance but do not block schematic connectivity parsing when the parser can read the project without them.
- The runtime does not silently scan arbitrary sibling files to fill gaps.

## Connectivity Boundary

The runtime assigns `connected` only from parser-emitted compiled net endpoints. It does not merge same-named labels, designators, or textual net names on its own. The Runtime derives a deterministic compiled `id` from canonical endpoint and source-object evidence and excludes backend-local UIDs, because a standalone-sheet backend UID can be process-local. The runtime `id`, not a display `name`, is the identity used for proof.

For multi-part or multi-sheet symbols, a pin absent from a partial source inventory remains `unknown`; it is not converted to `unconnected`.

## Annotation Extraction

Connectivity still comes only from `altium-monkey`. A separate read-only SchDoc RECORD=4 extractor uses the pinned `olefile` dependency for text annotations and GBK/UTF-8 decoding. Annotation diagnostics affect report completeness, not compiled connectivity. The extractor does not reconstruct graphical layout or use text labels as connectivity evidence.

## Environment Boundary

The bundled EXE contains its Python runtime and parser dependencies. Calling Agents need neither a Python virtual environment nor Altium Designer. Source-mode maintenance does require the locked Python 3.12 project environment; that is not part of normal Skill use.

Read `runtime-package.md` for the packaged artifact and `diagnostics.md` for parser-related failures.
