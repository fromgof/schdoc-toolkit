# Security and safe operation

## Reporting a vulnerability

Please report security issues privately to the repository owner through GitHub rather than attaching secrets, customer designs or exploit documents to a public issue. Include the affected version, impact and a minimal synthetic reproduction. Remove access tokens, personal paths and proprietary design data.

## Data handling

The reader processes local design files and writes snapshots containing design structure. Altium exchange requests and responses can contain sheet paths, component values and net names. Treat these as sensitive project artifacts. They are excluded by default and must not be committed.

`tools/check_release.py` is a local screening aid, not a complete secret scanner or confidentiality guarantee. Review the staged file list and diff before every public release.

## Altium execution

The bridge starts Altium's `ScriptingSystem:RunScriptFile` against the bundled DelphiScript units. Install updates only from reviewed source. Use a dedicated exchange directory and do not replace scripts or request files while a command is active. The lock prevents concurrent requests through cooperating bridge clients; it cannot protect against a user or another program manually changing the same documents.

Build/edit operations can modify design data. They require `--apply`; edits additionally require a saved-file backup. Mutation timeouts have unknown outcomes and are never automatically retried. Work on disposable copies, inspect operation errors, and verify saved files independently.

## Dependencies

Pin and review dependencies deliberately. altium-monkey has AGPL obligations, and binary distributions add corresponding-source requirements. See [NOTICE](NOTICE). This repository does not ship executable parser or simulator binaries.
