# AD Schematic Reader

**Languages:** English · [简体中文](README.md)

[![Skill](https://img.shields.io/badge/skill-1-00a6a6?style=flat-square)](skill/ad-schematic-reader/)
[![Python](https://img.shields.io/badge/python-3.12%2B-3776AB?logo=python&logoColor=white&style=flat-square)](pyproject.toml)
[![Platform](https://img.shields.io/badge/platform-Windows-0078D4?logo=windows&logoColor=white&style=flat-square)](skill/ad-schematic-reader/runtime/)
[![License](https://img.shields.io/badge/license-GPL--3.0-orange?style=flat-square)](https://www.gnu.org/licenses/gpl-3.0.html)

An Altium schematic connectivity and review-assistance Skill for AI Agents. It handles verifiable structured facts: sheets, components, pins, nets, connectivity, BOM groups, and decoded text annotations, with unconnected-pin and possible-stub reports plus a manual power-review checklist. It does not require the Altium Designer GUI and does not automatically infer circuit function or safety.

## Upstream and Derivative Work

This project is a derivative development based on an upstream project and is not an official upstream release.

- Upstream project: [`Tansuo2021/ADtoKeil`](https://github.com/Tansuo2021/ADtoKeil)
- Upstream author/maintainer: GitHub user `Tansuo2021`
- Referenced upstream Skill: `altium-schematic-reader`
- Derivative developer: `Chsier`

The runtime and Skill interface were reorganized around precise, robust, script-based, and verifiable connectivity extraction. The project provides:

- A fixed JSON CLI/Runtime protocol;
- A Windows single-file Runtime EXE;
- An `inspect -> snapshot -> verify -> query` evidence workflow;
- Snapshot checksums and stale-artifact detection;
- State gates for `connected`, `partial`, `unknown`, and `unconnected`;
- Structured evidence output and reference documentation for Agents;
- Logical-designator-deduplicated BOM, GBK/UTF-8 text annotations, unconnected pins, and possible-stub reports;
- A manual power-review checklist that does not claim automatic electrical correctness;
- Optional ngspice operating-condition runs with independent-deck and dependency hashes, logs, convergence diagnostics, and timeout handling.

## Layout

```text
skill/ad-schematic-reader/        Skill for direct Agent use
skill/ad-schematic-reader/runtime/ Windows Runtime EXE and manifest
src/ad_schematic_reader/           Python source and JSON Runtime
tests/                             Unit and project integration tests
build_agent_exe.py                 Runtime EXE build script
```

## Using the Runtime

```powershell
$runtime = "skill\ad-schematic-reader\runtime\ad-schematic-reader-agent.exe"

& $runtime inspect <project-or-sheet> --pretty
& $runtime snapshot <project-or-sheet> --out <snapshot-dir> --pretty
& $runtime verify <snapshot-dir> --pretty
& $runtime summary <snapshot-dir> --pretty
& $runtime report <snapshot-dir> --pretty
& $runtime simulate <review-deck> --out <simulation-output> --ngspice <ngspice.exe> --timeout 120 --pretty
```

Normal use does not require Python, `pip`, `uv`, Altium Designer, or GUI automation. Only `simulate` requires an external ngspice installation plus an independently reviewed SPICE deck, models, and stimuli; it never guesses a simulation netlist from an Altium snapshot. Simulation `pass` is not a hardware design approval. See [`skill/ad-schematic-reader/SKILL.md`](skill/ad-schematic-reader/SKILL.md) for command syntax, JSON Schemas, evidence gates, and Runtime packaging details.

## Development and Verification

```powershell
uv sync
uv run python -m unittest discover -s tests -v
uv run python build_agent_exe.py
```

After building the Runtime, validate it with the Skill's `manifest`, `inspect`, `snapshot`, and `verify` workflow. Any connection that cannot be confirmed must retain its diagnostic state; do not fill gaps from matching net names or circuit conventions.

## License and Third-Party Components

### Project License

The original code in this project and derivative portions based on the upstream project are distributed under the **GNU General Public License v3.0 (GPLv3)**.

This project is a derivative version of [`Tansuo2021/ADtoKeil`](https://github.com/Tansuo2021/ADtoKeil):

- Upstream author/maintainer: GitHub user `Tansuo2021`;
- Derivative developer: `Chsier`;
- Upstream origin and modification scope are described in [Upstream and Derivative Work](#upstream-and-derivative-work);
- The upstream repository's `LICENSE` file is the GPLv3 basis used for upstream-derived code;
- Other license wording in the upstream README is not used as this project's license basis.

When distributing this project or modified versions, retain upstream copyright and license notices, identify modifications, and provide the corresponding source code and GPLv3 terms. This project is provided as-is, without express or implied warranty. See the [GNU GPLv3](https://www.gnu.org/licenses/gpl-3.0.html) for the complete terms.

This GPLv3 statement does not relicense third-party components. Third-party components remain under their respective licenses.

### `altium-monkey`

The project fixes and bundles [`altium-monkey`](https://github.com/wavenumber-eng/altium_monkey) `2026.8.11.post1` in the Windows Runtime EXE.

`altium-monkey` is an independent third-party component distributed under the **GNU Affero General Public License v3.0 or later (AGPL-3.0-or-later)**. It is not relicensed by this project's GPLv3 statement. A distribution containing the Runtime EXE must retain the component's copyright and license information and provide this project's source, build scripts, and a way to obtain the `altium-monkey` source.

If the Runtime functionality is offered to other users through a network service, the corresponding AGPL network-interaction requirements also apply. See the [GNU AGPLv3](https://www.gnu.org/licenses/agpl-3.0.html) for details.

### `olefile`

Text annotation extraction uses `olefile==0.47`. This independent third-party component uses the BSD license and includes its upstream PIL license notice; the full copyright and license text is bundled with the Skill at `references/olefile-LICENSE.txt`.
