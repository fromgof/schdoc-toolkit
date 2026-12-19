---
name: draw-clear-schematics
description: Create, revise, visually verify and simulate clear engineering schematic diagrams, electrical concept schematics, and signal-chain block diagrams. Use for requests such as 绘制／重绘／修改示意原理图、电路连接图、功能框图、隔离采样图、V/F 电路图、ngspice仿真、收敛验证, especially when the drawing needs explicit IC power pins, standard transistor terminals, isolation boundaries, unambiguous junctions, feedback-polarity review, backend selection, connectivity-preserving revisions, executable threshold/timing checks, or repair of overlapping labels and crossing wires.
---

# Draw Clear Schematics

Produce a drawing that communicates **electrical connectivity and operating sequence**, not merely a collection of symbols. Treat visual clarity and electrical correctness as separate required checks. Resolve relative resource paths against this skill's directory.

## 1. Fix the drawing contract

Classify the requested output before drawing:

- **功能框图**：show signal flow and functions; do not imply unshown component-level connections.
- **电气示意原理图**：show real pins, power, grounds, feedback, switches, and isolation; allow clearly labelled undetermined values.
- **生产原理图**：require the project's EDA source, verified symbols and footprints, complete values, design rules, ERC, and design-review outputs. Never call a generated illustration a production schematic.

State the input range, supply rails, grounds, signal direction, and intended output. Mark unknown thresholds, timing, and component values as `按设计／待仿真／待实测`; never invent precision by copying values from a different topology.

## 2. Select a backend that matches the deliverable

Read [references/backends.md](references/backends.md) before choosing a renderer.

- Default to **SchemDraw** for code-driven small or medium electrical concept schematics with SVG/PNG output.
- Use **CircuiTikZ** for publication-quality vector drawings when a TeX environment is available.
- Use **KiCad** for editable production schematics, real libraries, and ERC; do not imitate an EDA review with a picture.
- Use **SKiDL** when parameterized net connectivity and KiCad interchange matter; still review automatic placement visually.
- Use Mermaid, Graphviz, or D2 only for functional block diagrams, never as evidence of component-level electrical connectivity.
- Preserve the user's existing EDA/source format when revising an existing design. Do not redraw a production design as an unrelated image merely to simplify editing.

Run `python scripts/probe_backends.py` from the skill directory when availability is uncertain. It reports installed libraries and commands but never installs anything.

## 3. Write the network contract first

Before placing symbols, make a compact table containing:

1. Each power rail and its reference ground.
2. Each IC's `IN+`, `IN−`, `OUT`, `V+`, `V−` or equivalent pins.
3. Each transistor's control terminal and power terminals, such as `G／S／D` or `B／C／E`.
4. Every feedback source and destination, with its required polarity.
5. Every switch's on/off state during each operating phase.
6. Every isolation barrier, the nets allowed on each side, and the components crossing it.

For an electrical schematic, also create a connectivity JSON from [assets/connection-contract.example.json](assets/connection-contract.example.json). For a revision, save the before and after contracts and compare their signatures. Follow [references/verification.md](references/verification.md).

Derive the operating sequence from this contract. For an oscillator, verify startup, normal charging, both switching thresholds, reset/discharge, zero input, and saturation/end stops.

When simulation is requested or the conclusion depends on thresholds, timing, startup or reset, create an ngspice deck from the same contract and follow [references/ngspice.md](references/ngspice.md). Declare whether each model is ideal, functional-equivalent or vendor-supplied; never present functional convergence as verified hardware performance.

## 4. Lay out the complete visual envelope

- Put the primary signal flow left to right. Put supply rails above devices and ground symbols below them.
- Reserve space for module titles, body labels, pin labels, values, supply stubs, ground symbols, and feedback routes before placing the circuit.
- Estimate the full visible envelope, including text and arrows—not only symbol bounding boxes. Enlarge the canvas instead of shrinking text until labels collide.
- Use horizontal and vertical wire segments. Do not run diagonal wires through symbols or labels.
- Route feedback above or below the complete local circuit, including supply stubs and labels.
- Keep related circuits together. Use consistent colours for normal signals, control/reset, and isolated control; never use colour as the only carrier of meaning.

## 5. Draw explicit, standard symbols

### Op-amps and comparators

Draw and label all five connections when the request concerns an electrical schematic:

- `IN+` and `IN−` at the correct input pins, with visible `+` and `−` signs.
- `OUT` at the output pin.
- `V+` and `V−` connected to explicitly named rails or grounds.

Keep the device name inside or immediately beside the body. Do not let the body hide a pin label. For an open-drain/open-collector comparator, show or explicitly require the correct pull-up and recalculate the resulting output levels.

### Transistors and controlled switches

Label every electrode. Show the source-to-drain or collector-to-emitter power path independently from the gate/base drive. Where it affects off-state leakage or discharge, include the body connection/body diode or state the assumption.

For a high-side PMOS, explicitly verify source, drain, gate off-level, gate on-level, body-diode orientation, and which capacitor or power nodes the source/drain path bridges.

Separate a controlled source's control input from its actual current/power path. Use a dashed control line only if labelled as control; never let a control arrow resemble a supply or collector connection.

## 6. Make connectivity unambiguous

- Put a solid junction dot at every intentional multi-wire junction. Do not use a wire crossing as a substitute for a junction; prefer rerouting over relying on “no dot means no connection”.
- Never route a wire through a resistor body, IC body, ground symbol, or unrelated pin.
- Keep an op-amp `OUT → base/gate` wire separate from the transistor collector/drain path. If they meet graphically, stop and reroute.
- Give every feedback network its own trace and junction. Do not merge it visually with an unrelated reset or output branch.
- Verify feedback from the operating direction. For a comparator with a fixed reference at `IN−`, output feedback intended to create hysteresis must enter the `IN+` network; derive both thresholds. Feeding that output back to `IN−` creates negative feedback instead.
- When a network loads a sensing or integration node, include that current in the equations or add a buffer.

## 7. Show power, ground, and isolation explicitly

- Name grounds according to their actual nets, such as `AGND`, `BUS−`, or `0V_H`; do not use one ground symbol to imply that isolated grounds are common.
- Draw the isolated converter's input and output rails and reference grounds. If a single-point reference connection is intentional, mark its location and purpose.
- Draw both sides of an optocoupler or digital isolator, including pull-ups, driver return, receiver return, and each side's supplies.
- Run the isolation boundary through the isolation device, not through labels. Break or reroute the boundary around text.
- State that isolated grounds must not be commoned when isolation is required.
- Add notes for local decoupling, insulation rating, creepage, clearance, and continuous working voltage when relevant; topology alone is not proof of compliance.

## 8. Annotate equations and states

Place a compact state table or waveform near the circuit when operation is not obvious. Include node-voltage direction, output level, and switch state for each phase; include upper/lower thresholds for hysteresis and `tCHG`, `tDIS`, and `f = 1/(tCHG + tDIS)` where applicable.

Distinguish ideal relations from actual limitations. Include reset time, propagation delay, leakage, charge injection, loading, input/output range, and minimum transmitted pulse width where they matter. Recalculate displayed formulas and example values from the drawn topology.

## 9. Render for legibility

- Draw device bodies above background modules and text at the top layer so symbol fills cannot hide labels.
- Use a CJK-capable font for Chinese and check for missing-glyph warnings. Replace unsupported arrows or symbols with clear text.
- Keep reference designators and values close to their own components without touching wires or pins.
- Save a high-resolution PNG with enough canvas margin. Preserve SVG/vector/EDA source when it exists; do not overwrite the user's source file unless explicitly requested.

## 10. Pass independent verification gates

Read [references/verification.md](references/verification.md) and run the applicable checks. A script exit code of zero is only a screening result, not proof of electrical correctness.

### Visual review

Read the rendered full image, then inspect native-resolution crops of every dense region. Check for text overlap, clipping, missing glyphs, labels touching wires, diagonal wires through devices, supply/ground/isolation graphics crossing text, missing junction dots, and untraceable feedback. If any region requires guessing, revise and render again.

For SVG, run `python scripts/audit_svg.py drawing.svg --expect-text R1 --expect-text C1`, adding every critical label as another `--expect-text`. Review every warning and the script's limitations; path-outlined text cannot satisfy a text-presence check.

### Electrical review

Trace each critical network pin by pin against the contract:

1. Follow every IC supply and ground.
2. Follow op-amp/comparator inputs, output, and feedback separately.
3. Follow transistor control and power paths separately.
4. Confirm switch states and threshold polarity over a complete cycle.
5. Confirm both isolation-side returns and the absence of unintended ground connections.
6. Recalculate every displayed formula and example value from the drawn topology.

For appearance-only revisions, compare connectivity signatures before and after. A signature change requires explicit electrical review; an unchanged signature does not validate values, ratings, footprints, physics, or safety.

### ngspice simulation and convergence

When simulation is applicable, follow [references/ngspice.md](references/ngspice.md) and run `scripts/ngspice_runner.py` with task-specific `--expect-measure` checks. Preserve the simulator version, deck, model provenance, complete log, finite measurements and functional assertions. Use applicable `.op`, `.dc` and `.tran` analyses to verify operating points, thresholds and the complete normal/fault/recovery sequence; cross-check results against equations.

Treat a zero exit code only as an execution gate. Screen singular matrices, iteration limits, non-convergence, timestep failures and failed measurements. Fix topology or models before changing numerical settings, and never hide failures or relax tolerances without justification. Clearly separate ideal, functional-equivalent and vendor models; numerical convergence does not prove actual device performance, hardware ratings, safety or the requested production limit.

Fix every failed applicable item before delivery. Label the result `示意原理图，不是生产原理图` until required simulation, measurement, safety, and EDA checks are complete.

## 11. Deliver concisely

Embed the finished image inline and preserve its editable source. Summarize the topology and the most important remaining design inputs in a few bullets. Do not present intermediate crops, scripts, or draft images as finished deliverables. Offer the next concrete step, normally threshold/component calculation, simulation, or EDA/ERC review, without claiming the circuit is production-ready.
