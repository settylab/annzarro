# M5 measurement tools

The instruments behind `design/agents/design-0100-m5-inventory.md`. They read a snapshot of one commit and write to a
data folder; they change nothing in the repository. Standard library Python (3.11 or later) and the npm packages of
the repository's own `package.json` (espree, eslint); no network. Each script's header gives its usage; `--selftest`
(or `--plant` and `--check-plant` for `dup.py`) runs its planted positives and negative controls.

`DATA` is one folder per measured commit. `NODE_MODULES` names the checkout's `node_modules`. Heavy runs go through
the workspace's Slurm wrapper (`slurm/m5.sbatch DATA <log-name> <command...>`, 4 CPUs, 8 GB, one hour), which runs
the command in `DATA/src` with a copy of this folder as `TOOLS/`.

| Step | Command | Writes |
|---|---|---|
| 0. Snapshot and file list | `python files.py --repo REPO --ref SHA --main origin/main --base MERGE_BASE --data DATA` | `DATA/src` (git archive), `DATA/files.tsv` |
| 1. Duplication | `node --max-old-space-size=2048 dup_js_tokens.mjs --data DATA`; `python dup.py --data DATA`; `python dup_pylint.py --data DATA`; `python dup_linecheck.py --data DATA` | `dup_*.json`, `dup_*.tsv`, `dup_summary.json` |
| 2. Complexity | `python complexity.py --data DATA --check --report 30` | `complexity.json`, `complexity-modules.tsv`, `complexity-areas.tsv` |
| 2b. Before and after | `python complexity.py --data AFTER --against BEFORE` | `AFTER/complexity-diff.tsv` |
| 3. Dead code | `git ls-tree -r --name-only SHA > DATA/allfiles.txt`; `node dead_js.mjs --data DATA --vendor VENDOR/js`; `python dead_py.py --data DATA`; `python dead_web.py --data DATA --vendor VENDOR`; `python dead_tables.py --data DATA` | `dead_js.json`, `dead_py.json`, `dead_web.json`, `dead_summary.json` |
| 4. Ceilings and ratchets | `python ceilings.py --data DATA --node NODE --node-modules CHECKOUT --eslint` (in `DATA/src`, with it on `PYTHONPATH`) | `ceilings.json`, `ceilings_*.tsv` |
| 5. Legacy paths | `python legacy.py --data DATA`; `python legacy.py --data DATA --check` (validates `legacy_register.tsv`; rc 1 when a row no longer matches) | `legacy_survey.*`, `legacy_register_check.tsv` |
| 6. Tests | `python tests_collect.py --data DATA` (pytest collection, Slurm); `python tests_py.py --data DATA`; `node tests_js.mjs --data DATA`; `python tests_dup.py --data DATA` | `tests_collect.txt`, `tests_counts.tsv`, `tests_dup_*.tsv`, `tests_support.tsv` |

Rules for a slice: run step 0 and 2 on the slice's base and on its head and quote `complexity.py --against` (code
lines and `decisions` per module); run the instrument of the slice's kind and show that its item is gone and nothing
new appeared; update `legacy_register.tsv` when a registered range moves.

`files.py` lists only the files present at `--ref`: for a slice on main-owned modules, `--ref` is the main commit (files
new on main are absent from a branch that has not merged it).

Known fault: `files.py` classes `annzarro/desktop/electron/test/*.js` (3 files, 455 lines at `5c1c5bc92`) as product
JavaScript. It is left so that the inventory's numbers reproduce at that commit; correct `classify` when the first
slice takes its baseline, and state the change beside the new baseline.

Chosen parameters (not tool defaults): duplication windows of 50 tokens (exact) and 70 (renamed), variety floor 0.2;
"near a ceiling" means at least 85 % of the limit; test body similarity by 5-token shingles, bodies under 30 tokens
left out.
