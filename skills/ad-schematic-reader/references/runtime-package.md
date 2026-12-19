# Runtime Package

> **Source-distribution note:** this repository intentionally ships no runtime EXE. Install the Python 3.12 package and use `ad-schematic-reader`. The remaining text is retained as upstream packaging reference; review its paths and third-party source-availability obligations before building a binary.

The upstream normal runtime is `runtime/ad-schematic-reader-agent.exe`. It is a Windows console executable produced with PyInstaller from the locked project environment, without requiring a local C compiler or Windows SDK. Use this file directly from the Skill directory.

## Runtime Contract

- The EXE is script-only and emits JSON on stdout.
- It embeds the Python runtime, `altium-monkey`, and the `olefile` annotation-extraction dependency needed by this Skill.
- It does not require Altium Designer, a GUI, `pip`, `uv`, or a caller-created Python environment.
- It reads saved `.PrjPcb` and `.SchDoc` input files and creates snapshots only when explicitly asked. `simulate` additionally runs a trusted independent SPICE deck and writes its report and logs.
- ngspice is an optional external executable, not bundled in this Runtime. All other commands work without ngspice.
- It is intended for Windows x64 where it was built. Do not use it as a Linux or macOS binary.

The normal invocation is:

```powershell
<skill-dir>\runtime\ad-schematic-reader-agent.exe manifest --pretty
```

Run `manifest` first when diagnosing a copied Skill. Confirm `meta.runtime_mode` is `packaged` and `meta.parser_backend.name` is `altium-monkey`.

## Contents and Integrity

`runtime/` contains the executable and `manifest.json`. The build process computes SHA-256 for the distribution EXE and the copied Skill EXE, then rejects a copy mismatch.

For the current artifact's exact hash, read `runtime/manifest.json` after packaging. Rebuild the executable whenever runtime source, locked parser version, or protocol schema changes.

## Source-Mode Maintenance

Do not ask normal Agents to install Python dependencies. Maintainers can use the locked project environment to run tests or rebuild the EXE, but source mode is not a runtime fallback. If the bundled EXE is missing or fails, report that packaging/runtime issue rather than changing the parser backend or replacing its connectivity logic.

When redistributing the Skill, retain [olefile-LICENSE.txt](olefile-LICENSE.txt) alongside the existing project and `altium-monkey` license notices.
