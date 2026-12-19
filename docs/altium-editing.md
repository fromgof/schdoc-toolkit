# Guarded Altium schematic editing

The CLI uses selected MIT-licensed `altium-mcp` schematic modules and DelphiScript sources. It is not a native `.SchDoc` writer: Altium performs document operations, while Python handles validation, request encoding, locking and evidence collection.

## Safety sequence

1. Close unrelated Altium dialogs and save your work.
2. Make a disposable project copy. Do not test a new operation on the only production copy.
3. Read the actual placed pins with `schdoc-toolkit pins`.
4. Prepare a minimal JSON request and review every path, designator, pin and coordinate.
5. For `edit`, supply both `--apply` and `--backup-dir`. Add `--save` only when saved-file readback is intended.
6. Run one command at a time. Commands sharing an exchange directory serialize through `bridge.lock`.
7. Review Altium's response and errors. An operation-level error can coexist with other applied operations.
8. After saving, regenerate the reader snapshot and run `verify`, the connection contract, drafting check and rendering. Native project compile/ERC remains a separate required engineering step.

A backup records the pre-call saved disk state and its SHA-256. The bridge cannot back up unsaved in-memory Altium changes. Keep your own version-control or Altium backup process as well.

## `pins`

```powershell
schdoc-toolkit pins C:\work\copy.SchDoc
schdoc-toolkit pins C:\work\copy.SchDoc --designator U1 --designator R1
```

Pin coordinates are Altium internal units in the raw bridge result. A pin's electrical endpoint is not its body location. Use returned pin references instead of predicting symbol geometry.

## `build`

The JSON fields are `parts`, `wires`, `junctions`, `net_labels`, `power_ports` and `notes`; coordinates are mils. Each part requires:

- `designator`, `symbol_library`, `symbol`, `x`, `y`;
- optional `design_item_id`, `orientation` (0–3), `mirror`, `comment`, `description`, `footprint`, and `parameters`.

Every symbol library must be an existing `.SchLib`. The encoder rejects missing libraries and `|` inside protocol fields. Wires are flat coordinate arrays, for example `[1000, 1000, 2000, 1000, 2000, 1500]`. Start with parts only when symbol geometry is not already known, retain the returned `pin_map`, and review the new sheet before wiring or saving.

```powershell
schdoc-toolkit build build.json --apply --timeout 180
```

`build` creates a new sheet. It does not infer a circuit, select production components, or check datasheet correctness.

## `edit`

Input:

```json
{
  "sheet_path": "C:/work/copy.SchDoc",
  "unit": "mil",
  "operations": [
    {"op": "set_parameter", "designator": "R1", "name": "Value", "value": "10k", "visible": true},
    {"op": "add_wire", "points": ["R1.2", "U1.IN"]},
    {"op": "add_net_label", "at": "R1.2", "text": "SENSE"}
  ]
}
```

Common operations supported by the selected encoder include:

- `move_component`, `delete_component`, `place_component`;
- `set_parameter`, `move_text`;
- `add_wire`, `add_net_label`, `move_net_label`, `add_power_port`, `add_junction`, `add_no_erc`, `add_port`;
- `edit_sheet_symbol`, `edit_sheet_entry`, `move_wire_vertex`;
- `delete_at` for wires, labels, power ports, junctions, no-ERC markers, ports and notes.

See `src/schdoc_toolkit/vendor/altium_mcp/sch_edit.py` for exact fields and validation. Database-library placement is not exposed by this standalone wrapper. References to a part moved, placed or deleted earlier in the same call are refused; use a second reviewed call after reading pins again.

```powershell
schdoc-toolkit edit edit.json --apply --backup-dir C:\review\backups
# After visual review in Altium, either save manually or deliberately use --save.
```

## Timeout and recovery

A read timeout is a failed read. A mutation timeout means **unknown outcome**, because Altium may still be executing or may have completed after the local wait ended. The request ID is retained in the JSON error. The CLI exits with status 3 for an unknown mutation outcome and never resends the request automatically.

Do not retry until you have inspected Altium, the exchange response, the document state and the backup. If a command reports operation errors, review the partial result rather than assuming an atomic rollback. The upstream edit operation is one Altium undo step, but that does not replace saved-file verification.
