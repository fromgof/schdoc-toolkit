# SchDoc Toolkit

[简体中文](README.zh-CN.md) · GPL-3.0-only · Python 3.12 · Windows for Altium integration

An evidence-first toolkit for Altium Designer schematic files:

- **Read** `.PrjPcb` and `.SchDoc` connectivity without opening Altium.
- **Review** BOM, annotations, unconnected pins, possible stubs and drafting issues.
- **Validate** an explicit pin-level connection contract against integrity-checked, source-current snapshots.
- **Simulate** independently authored ngspice decks with required finite measurements and numeric assertions.
- **Render** a saved `.SchDoc` to PNG for visual review.
- **Build and edit** schematics through Altium Designer scripts with measured pin locations, explicit mutation consent, mandatory edit backups, request correlation and no automatic retry after a mutation timeout.

The repository includes reusable Agent Skills under [`skills/`](skills/). It contains source code and synthetic examples only: no customer schematics, proprietary libraries, datasheets, bundled parser EXE or simulator binaries.

## Evidence boundaries

| Output | What it supports | What it does **not** prove |
|---|---|---|
| Reader snapshot/report | Parsed structure and verified connectivity evidence | Circuit purpose, ratings or safety |
| Connection contract | Listed pins, net identities, values and freshness | Unlisted connections, native Altium compile/ERC |
| Drafting check/render | Saved-file geometry and readability findings | Electrical connectivity or design correctness |
| ngspice result | The supplied deck, models, stimuli and assertions | Hardware performance, vendor-model fidelity or production approval |
| Altium edit response | Operations reported by Altium and backup/hash records | A reviewed result until saved-file readback is complete |

The toolkit never infers a SPICE deck from a schematic. A successful process exit alone is not a passing simulation: numeric assertions are required.

## Install

Use 64-bit Python 3.12. Create a project virtual environment and install:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install .
```

This installs `altium-monkey`, `olefile` and Pillow from their external sources. Review [NOTICE](NOTICE) for their separate licenses, especially altium-monkey's AGPL terms. No Altium installation is needed for parsing, contracts or simulation.

Install [ngspice](https://ngspice.sourceforge.io/) separately and either add it to `PATH`, set `NGSPICE_BIN`, or pass `--ngspice <path-to-executable>`.

## Run the independent examples

From the repository root:

```powershell
schdoc-toolkit validate examples\synthetic\connection-contract.json

schdoc-toolkit simulate examples\simulation\rc.cir `
  --assertions examples\simulation\assertions.json `
  --out review-output\rc --ngspice C:\path\to\ngspice_con.exe
```

The contract example is deliberately fabricated data for testing the validator; it is **not** parser output or a real circuit. The RC deck checks the ideal 1 kΩ / 1 µF response at one and five time constants. Its acceptance limits are independent numeric gates, not hardware criteria.

## Read and review a real project

Keep outputs outside the source project:

```powershell
ad-schematic-reader inspect C:\work\board.PrjPcb --pretty
ad-schematic-reader snapshot C:\work\board.PrjPcb --out C:\review\board-snapshot --pretty
ad-schematic-reader verify C:\review\board-snapshot --pretty
ad-schematic-reader summary C:\review\board-snapshot --pretty
ad-schematic-reader report C:\review\board-snapshot --pretty

schdoc-toolkit check C:\work\board.PrjPcb --out C:\review\drafting.json
schdoc-toolkit render C:\work\sheet.SchDoc --out C:\review\sheet.png
```

Use `components`, `nets`, `component`, `net` and `connection` for narrow evidence queries. Treat `partial`, `unknown`, `not_in_source`, stale snapshots and incomplete annotations as non-confirmation. See the [reader skill](skills/ad-schematic-reader/SKILL.md) and its references for the full protocol.

### Connection contracts

Create a contract from reviewed design intent, not from assumptions. The example schema is [`examples/synthetic/connection-contract.json`](examples/synthetic/connection-contract.json):

```json
{
  "schema": "schdoc-toolkit/connection-contract/v1",
  "snapshots": {"logic": "../board-snapshot"},
  "connections": [{
    "name": "sense_input",
    "net": "SENSE",
    "pins": [
      {"sheet": "logic", "designator": "R1", "pin": "2"},
      {"sheet": "logic", "designator": "U1", "pin": "1"}
    ]
  }],
  "expected_values": [{"sheet": "logic", "designator": "R1", "value": "1k"}],
  "fail_on_unconnected": true,
  "allowed_unconnected": [{"sheet": "logic", "designator": "U1", "pin": "3"}]
}
```

Snapshot paths are resolved relative to the contract. Override one with `--snapshot logic=C:\review\board-snapshot`. Source freshness is checked by default; `--no-verify-source` is available only for deliberate offline analysis and is reported separately from integrity checks.

For multiple expected pins on one sheet, matching display names are insufficient: reader `net_id` values must also match. Cross-sheet/native project semantics still require an Altium compile and engineering review.

## Build or edit with Altium Designer

Prerequisites:

1. Windows with a compatible Altium Designer installation and DelphiScript support.
2. Your own reviewed `.SchLib` symbols. `.IntLib` placement is not supported by this path.
3. A disposable project copy, saved documents and no open Altium dialogs.
4. Explicit approval for every mutation. `build` and `edit` refuse to run without `--apply`.

Pass `--altium C:\path\to\X2.EXE` or set `ALTIUM_EXE`. Otherwise the registry and common installation folders are searched. `SCHDOC_EXCHANGE_DIR` or `--exchange` selects the bridge directory; the default is the public `altium_mcp` exchange folder. Commands using the same folder share `bridge.lock`.

```powershell
# Read actual electrical pin endpoints from Altium.
schdoc-toolkit pins C:\work\copy.SchDoc --designator U1

# Create a new sheet from parts; customize the template first.
schdoc-toolkit build examples\altium\build-parts.example.json --apply

# Edit a copy. --save is optional; the saved-file backup is mandatory either way.
schdoc-toolkit edit examples\altium\edit.example.json `
  --apply --backup-dir C:\review\backups --save
```

`build` returns measured `pin_map` coordinates. Do not guess a pin endpoint from its body origin. `edit` resolves references such as `R1.2`, `U1.VCC` and multipart `U1A.3` through live Altium pin data before encoding operations. See [Altium editing](docs/altium-editing.md) and [schematic conventions](docs/schematic-conventions.md).

After saving, run `snapshot`, `verify`, `validate`, `check` and `render` again. If a mutating command times out, its outcome is **unknown**: inspect Altium and the file before deciding what to do. The toolkit never blindly retries it. Backups contain the last saved disk state; unsaved Altium edits are not a substitute for a backup.

## Development and tests

```powershell
python -m pip install -e .
python -m unittest discover -s tests -t . -v
python tools/check_release.py
```

The test suite uses synthetic snapshots, compound-file fixtures and mocked Altium processes. Real Altium interaction requires a separate manual integration test on Windows. The RC example can be run against a real ngspice executable as shown above.

## Repository layout

```text
src/ad_schematic_reader/          GPLv3 reader and JSON runtime
src/schdoc_toolkit/               Contracts, simulation, CLI and guarded bridge
src/schdoc_toolkit/vendor/        Selected MIT Altium MCP modules and scripts
skills/                           Reader and clear-schematic Agent Skills
examples/                         Synthetic contract, RC deck and Altium templates
tests/                            Offline unit/regression tests
docs/                             Integration and review guidance
tools/                            Example generator and release scan
```

## Contributing and security

See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md). Never commit production schematics, customer libraries, local exchange responses, tokens, datasheets or binary dependency bundles. New electrical claims need independent evidence; new edit operations need failure and readback tests.

## License and provenance

The repository as a whole is **GPL-3.0-only**. The enhanced reader derives from [Tansuo2021/ADtoKeil](https://github.com/Tansuo2021/ADtoKeil), with the enhanced-version author identified as `Chsier`. Selected schematic modules and DelphiScript sources come from [coffeenmusic/altium-mcp](https://github.com/coffeenmusic/altium-mcp), copyright Siddharth Ahuja, under MIT; their license is retained in the vendor directory. See [NOTICE](NOTICE) for integration modifications and external dependency obligations.

This is an independent integration, not an Altium product or an electrical-safety certification tool.
