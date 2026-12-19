# Verification Rules

## Required Preconditions

1. Use a saved `.PrjPcb` when available.
2. Run `inspect` and require `status: pass`.
3. Generate a snapshot outside the source directory.
4. Run `verify` and require `data.state: current` immediately before a conclusion if files may have changed.

## Truth Table

| Runtime result | Allowed statement |
| --- | --- |
| `status: pass`, two-pin `relation: connected`, `confirmed: true` | The two specified pins are confirmed connected by the reported compiled net. |
| `status: pass`, two-pin `relation: not_connected`, `confirmed: true` | The two specified pins are confirmed not connected in this snapshot. |
| `status: pass`, one-pin `state: connected`, `confirmed: true` | The pin is confirmed connected to the reported net. |
| `status: pass`, one-pin `state: unconnected`, `confirmed: true` | The pin is confirmed unconnected in this snapshot. |
| Any `partial` status, `relation: unknown`, `state: unknown`, stale artifact, or parser diagnostic that blocks verification | Connection is not confirmed. State the limitation and do not infer the missing relation. |
| `state: not_in_source` | The selected component or pin was not found in the loaded source. It is not proof of an unconnected pin. |

## Identity Rules

- Treat Runtime compiled net IDs and endpoint groups as connectivity evidence.
- Never equate two endpoints only because their net display names match.
- Treat a duplicate component designator as ambiguous until `--sheet` identifies exactly one source occurrence.
- Treat a duplicate net display name as ambiguous until `net --id` selects one Runtime net.
- Keep source sheet context for every component, pin, and endpoint. Do not merge local labels across sheets outside the compiled netlist.

## Multi-Part and Multi-Sheet Symbols

Some Altium source symbols appear as multiple graphical occurrences while the parser exposes a complete library pin table for each occurrence. The runtime does not convert omitted pins into `unconnected` in that case:

- Endpoint pins explicitly emitted by the compiled netlist remain queryable and may be confirmed.
- A requested pin not present in a `partial` inventory returns `unknown`.
- The response endpoint provides the exact sheet and parser connection point used for a confirmed relation.

## Answer Shape

For a confirmed result, include the designator, pin, net ID/name, sheet, and source file. For a non-confirmed result, include the returned state and diagnostic code. Do not add electrical-function conclusions, topology guesses, or explanations based on component names.
