# Contributing

Thank you for improving evidence-driven schematic tooling.

## Development setup

Use Python 3.12 on Windows for the complete integration. Install with `python -m pip install -e .`, then run:

```powershell
python -m unittest discover -s tests -t . -v
python tools/check_release.py
```

Run the real ngspice RC example when changing simulation code. Altium-affecting changes additionally require a manual test on a disposable project with the installed Altium version recorded. Do not claim this coverage from mocked tests alone.

## Contribution rules

- Keep reader connectivity claims behind snapshot integrity, source freshness and explicit connection states.
- Do not infer missing pins, nets, component models, SPICE topology or circuit safety from names or appearance.
- Add positive and negative tests for every contract or simulation assertion change.
- New mutation operations require explicit consent, input validation, backup/readback semantics and timeout tests. Never add blind retries.
- Keep Altium edits serialized through the shared exchange lock.
- Use synthetic or permissively licensed minimal fixtures. Never upload customer schematics, proprietary libraries, datasheets, exchange responses or local absolute paths.
- Do not commit EXE/DLL files, simulator distributions, installed Python packages or generated review outputs.
- Preserve all upstream copyright and license notices. Update [NOTICE](NOTICE) when changing vendored code.
- Keep GPL/AGPL obligations in mind when proposing new dependencies or binary distributions.

## Commit and pull request description

State the evidence added, exact tests run and any untested platform/integration scope. For schematic edits, include the Altium version, whether the sheet was saved, and the readback results. Small, reviewable changes are preferred.

By contributing, you agree that your contribution is distributed under the repository's applicable licenses.
