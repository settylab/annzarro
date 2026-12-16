# The one-source foundation on main first (design for 0.9.6 and 0.10.0)

Fable design agent, 2026-12-16. Source: the operator's rulings of 2026-12-16 on maintainability (item 3: a main-first
slice; item 4: M5 ownership) and on bytes (do in-place descriptions slow the page?). Read at `5c0ca041b` (the
integration branch, "int") and `47a814302` (origin/main, v0.9.5; merge base `834817ee2`). No product code is changed
here. Every number names its job or commit in section 10; four probe branches hold the measurements and are not for
merging.

## 1. The result in twelve lines

1. **The foundation needs no agent code.** The descriptors, the rules registry, the generator and seven of the Node
   suites import nothing under `static/js/agents/`, `annzarro/agent/` or `annzarro/server/agent/` (import closure of
   339 files, 0 under `agents/`). A probe built from origin/main proves it: `5bbe206a2`, green in the Node lane and in
   `annzarro/tests/static` on Slurm.
2. **Its size, measured on that probe**: 53 files. 29 new hand-written files with 3,135 lines, all copied from the
   branch; 3 generated files with 11,038 lines; 21 files of main edited by +84/−58, nearly all the word `export`.
3. **It costs the page nothing.** In this slice no page module imports the schema folder. A cold load on the probe
   makes the same 535 module requests as v0.9.5 and fetches 3,526 bytes more (+0.05 % of the JavaScript, from the
   `export` edits). The acceptance (boot bytes under +1 %, no first-plot change) is met by construction.
4. **Its CI cost is under 10 s per run**: 89 Node tests and 13 pytest tests. The Node lane takes 84 s on main and 84 s
   on the probe; the pytest file takes 3.0 s. That is under 0.1 % of a full gate and under 2 % of L1's 600 s.
5. **What a main developer writes for a new panel option**: one line in the panel's descriptor, then one or two
   generator commands. Three checks name the missing piece, each with the file (section 6).
6. **One hole must be closed in the slice.** For the Cell Plot, the Gene Plot and the two tables, a key added to the
   panel's settings and not to the descriptor fails nothing today on main's form of those panels. The slice adds one
   guard for it (section 5.3). On the branch the hole is closed by building the settings from the descriptor.
7. **`colorsPast`, main's new key of 0.9.5, needed zero lines**: it is a Plot Options field, and the generator reads
   that registry. The port did find one stale key main carries today (`view.zoom_range_xy` in a docs panel set).
8. **Half of the schema folder is prose the page never reads**: 90,394 of 179,653 bytes. The page reads `label`,
   `default` and `defaultTitle`; it reads no sentence, no `why`, no `summary`.
9. **The branch as it stands misses the acceptance**: its page fetches 16 schema modules, 144,019 bytes, +1.96 % of
   main's boot JavaScript. With the prose and comments out it is 71,451 bytes, +0.97 % (+0.65 % of all boot bytes).
10. **So the prose moves beside the structure** before the page reads descriptors on main: a words file next to each
    descriptor, which only the generator and tests load (section 8). The sentence stays hand-written in one place.
11. **Recommended: now, as 0.9.6 work**, in two small pull requests into the laptop's release branch (the descriptors
    with their checks; the test ratchet). The step that makes the page read descriptors comes with 0.10.0.
12. **M5**: 23 of the 31 slices are wholly the laptop's, 8 are mixed, none is wholly the branch's. The inventory and
    one register row are updated (section 9; `design-0100-m5-inventory.md` A.5a).

## 2. What exists where

`static/js/panels/schema/` does not exist on main: the whole folder, the generator and the three generated files were
built on the branch. Main has the pieces they stand on: the Plot Options registry, the method definitions
(`utils/definitions.js`, held complete by `definitions-registry.test.mjs`), the limits table, `panel-types.json`.

The branch is 47 commits behind main and 1,052 ahead. So a diff of the two heads mixes directions: of the 66 files in
the schema's import closure that differ, 20 differ only because main moved. The sizes below are therefore measured on
a probe built from main, not read from that diff.

## 3. What goes to main, and what stays

### 3.1 Goes to main (needs no agent layer)

| Part | Files | Lines on the probe |
|---|---|---|
| The vocabulary and the nine descriptors | `schema/vocabulary.js`, `factor.js`, `table-common.js`, `cell-plot.js`, `gene-plot.js`, `cell-table.js`, `gene-table.js`, `gene-signature.js`, `gene-set.js`, `cell-grouping.js`, `cell-gene.js`, `cell-count.js` | 981 |
| The document grammar | `schema/document.js` | 101 |
| The index | `schema/index.js` (`TYPES`, `RESERVED_TYPES`, `DESCRIPTORS`, `PLOT_TYPES`) | 37 |
| The rules registry and the key classes | `schema/rules.js`, `schema/plots.js` | 276 |
| The generator | `scripts/gen-panel-schema.mjs`, `scripts/panel-words.mjs` | 360 |
| The generated files | `panel-schema.json`, `page-facts.json` (`methods`, `rules`), `panel-schema.words.json` | 11,038 |
| The reader of the facts for Python | `annzarro/core/page_facts.py` (the branch's `annzarro/agent/facts.py`, which imports only the standard library and `annzarro.utils.paths`) | 81 |
| Exports the descriptors read | 19 modules of `static/js` (`binning.js`, `count-plot-model.js`, `cell-grouping.js`, `source-registry.js`, `definitions.js` `FAMILY_LINKS`, the providers' `names`, …) and `panel-types.json` (`plot: true`) | +83/−51 |

The checks that go with it:

| Check of `design-0100-one-source.md` section 9 | Test | Tests |
|---|---|---|
| 1 `generated-current` | `panel-schema.test.mjs` (both JSON files, deterministic) | 18 in the file |
| 2 `key-described` (sentence, label) | `panel-schema.test.mjs` | in the same |
| 3 `key-plots-classed` | `rule-registry.test.mjs` | 22 in the file |
| 4 `rule-coverage` (every method of every family has a rule; every rule is named; `code` resolves) | `rule-registry.test.mjs`, `rule-params-descriptors.test.mjs` | 22 and 7 |
| 6 `method-parity` | `annzarro/tests/static/test_method_parity.py` (`test_method_parity`, `test_python_form`, `test_facts_reader`) | 13 |
| 9 `words-follow-shape` | `panel-schema-words.test.mjs` | 12 |
| allowed values come from the owning module; every key a normaliser writes is declared; the attributes | `panel-schema-dedupe.test.mjs`, `panel-schema-normalisers.test.mjs`, `descriptor-attributes.test.mjs` | 4, 16, 12 |
| the docs' documents hold no undeclared key | `panel-schema.test.mjs` (186 documents on main) | in the first |

Total: 7 Node test files with 89 tests, two helper modules, one pytest file with 13 tests. They run in main's L1 with
no workflow change: `npm test` and `gate.py`'s node stage take every `annzarro/tests/js/*.test.mjs`, and the static
stage runs `annzarro/tests/static` whole. The wheel already ships `js/**/*.json` (`setup.py:87`).

Every rule's `code` (a path and a symbol) resolves on main; no rule had to be dropped.

### 3.2 Stays on the branch

| Part | Why (the import that ties it) |
|---|---|
| `schema/opened-form.js`, `schema/settings.js`, `plot-utilities/dataset-fill.js`, `panels/registrations.js`, the 9 panel modules' use of `openedForm` | not agent code, but a change of every panel module and the reason the page fetches the folder: section 9, slice 5 |
| `schema/inspect-record.js`, the `record` and `states` of `page-facts.json`, three tests of `rule-registry.test.mjs` | the inspect record: `static/js/app/headless-inspect.js`, `utils/subset-record.js` are not on main |
| 16 accessors of `schema/index.js` (`labelOf`, `tileMinHeightOf`, `keysWith`, …) | read only by `agents/draw-guard.js`, `agents/draw-plan.js`, `app/headless.js`, `panels/registrations.js` |
| check 5 `rule-reference` | `annzarro/agent/plotspec/reference` |
| check 7 `spec-reads-every-key`, check 8 `spec-round-trips` | `annzarro/agent/plotspec/build.py`, `export.py` |
| check 9 for tools, check 10 `tool-declared` | `annzarro/server/agent/tools.py` |
| check 11 `no-type-literals` | scans the three agent folders; empty on main |
| check 12 `docs-name-what-exists`, `docs/_tools/one_source.py`, `mcp_page.py` | `annzarro/agent/check.py`, `render.py`, `annzarro/server/agent/tools.py` |
| two tests of `test_method_parity.py` (the record's keys, the tile states) | `annzarro/server/agent/renders.py`, `view_form.py` |
| `test_schema_parity.py`, `descriptor-readers.test.mjs`, `agents-panel-kinds.test.mjs` | `annzarro/agent/check.py`; `static/js/agents/` |
| `annzarro/agent/schema.py` and everything that reads `panel-schema.json` at run time | `check`, the tools, the plot specification. On main nothing reads the JSON at run time: it is a checked artifact |

### 3.3 One file on both sides

The slice must not fork a file. Four adaptations make each shared file the same on main and on the branch:

| File | Adaptation (made on the probe) |
|---|---|
| `scripts/gen-panel-schema.mjs` | writes `record` and `states` only when `schema/inspect-record.js` exists (+7/−4) |
| `rule-registry.test.mjs` | the three inspect-record tests and their four imports move to a file of their own, which stays on the branch (−27) |
| `schema/index.js` | the 16 accessors move to a branch-only sibling module (−79 here) |
| `test_method_parity.py`, `annzarro/core/page_facts.py` | the reader lives in `annzarro/core`; `annzarro/agent/facts.py` becomes its re-export plus the record functions; the two agent tests move to a branch file |

Slice 1 of the plan makes these on the branch first, so the pull request for main is a copy.

## 4. Size and CI cost, measured

### 4.1 Size (`git diff --numstat 47a814302 5bbe206a2`: 53 files, +14,257/−58)

| Group | Files | Added | Deleted |
|---|---|---|---|
| New product modules (16 schema modules, `page_facts.py`) | 17 | 1,476 | 0 |
| New scripts | 2 | 360 | 0 |
| New tests (7 suites, 2 helpers, 1 pytest file) | 10 | 1,299 | 0 |
| New generated files | 3 | 11,038 | 0 |
| Edits to files of main | 21 | 84 | 58 |

The 21 edited files: 19 `static/js` modules (+83/−51; the largest are `definitions.js` +16, `group-stat-source.js`
+11/−11, `source-registry.js` +9), `frontend_ratchets.json` (one ceiling, 643 to 644), and one docs panel set (the
stale `view.zoom_range_xy`, −6). Int's hunks applied to main's files without a conflict, also in the two files main
changed since the merge base.

The same parts on int (`wc -l` at `5c0ca041b`): the 16 schema modules 1,473 lines (index 116, cut to 37 for main), the
generator 238 and 119, the seven suites and helpers 1,310, `test_method_parity.py` 75, `facts.py` 109, the generated
files 8,431 + 1,765 + 902. Left on the branch from the folder: `opened-form.js` 318, `settings.js` 31,
`inspect-record.js` 69.

### 4.2 CI cost per run (Slurm, `gate.sbatch`, 6 CPUs)

| Run | main `47a814302` | probe `5bbe206a2` | int `5c0ca041b` |
|---|---|---|---|
| Node lane: tests | 5,885 | 5,974 | 6,533 |
| Node lane: `node --test` time | 60.3 s | 59.9 s | 63.9 s |
| Node lane: wall, with lint | 84 s | 84 s | 85 s |
| `annzarro/tests/static`: tests, time | 141, 25.4 s | 154, 30.2 s | not run |
| `test_method_parity.py` alone | absent | 13 passed, 3.0 s | 14 passed and 1 xfail, 3.6 s |

- The seven Node suites and `definitions-registry.test.mjs` take 6.4 s when run one after another on a login node
  (0.5 to 1.4 s each); in the lane they run in parallel and the lane's time does not move at a resolution of 1 s.
- `annzarro/tests/static` fails one test on both commits, `test_bundle_within_budget`, the known baseline (LQ1).
  The 4.8 s between the two static runs is two jobs on two nodes; the added file itself takes 3.0 s.
- **Share of a full gate**: the last complete array (`14154060`, nine tasks) took 12,261 s of task time and 2,272 s
  from start to end. The slice's checks are under 10 s: under 0.1 % of the task time, under 0.5 % of the elapsed
  time, under 2 % of L1's 600 s limit for one job.

## 5. What a main developer writes

All three examples were run on the probe as failing commits and their fixes (section 10).

### 5.1 A new panel option: a stored key of the Cell Plot

| Step | What fails | The message |
|---|---|---|
| Key declared with no sentence | "every spec carries a sentence" | `+ 'cell-plot.probeOption'` (no file named) |
| Sentence, no label | check 2 | `cell-plot.probeOption has no label (static/js/panels/schema/cell-plot.js)` |
| Label, no class | check 3 | ``cell-plot.probeOption: say what it does to the plot: `plots: 'data'` with `rule`, `'look'`, or `'none'` with `why` (static/js/panels/schema/cell-plot.js)`` |
| Complete, not regenerated | check 1 | `panel-schema.json differs from the generator output: regenerate and commit it` |
| Regenerated | check 9 | ``cell-plot changed shape and its sentence did not. Read the sentence; change it, or confirm it: `node scripts/gen-panel-schema.mjs --confirm cell-plot` `` |

**What is written by hand: one line**, in `static/js/panels/schema/cell-plot.js`:
`probeOption: boolean('What it does.', { default: false, plots: 'look', label: 'Probe option' })`. Then
`node scripts/gen-panel-schema.mjs` and the confirm command, which add 7 generated lines to `panel-schema.json` and 1 to the words file, and change 1 there. A Plot Options field needs no line at all: `colorsPast` arrived in `panel-schema.json` from the
registry by itself, with its label and its three values.

Two rough edges, to fix in slice 1 (branch side, before the copy):

- The first message names no file. It should read as check 2 does.
- Check 9 fires on the panel type when a key is added, so every new key needs the confirm command. A new key cannot
  make the type's summary false; the type's shape hash should leave out the list of key names (Q-draft M4).

### 5.2 A new binning method

`'probe_method'` added to `BINNING_METHODS` in `utils/binning.js`:

| Order | What fails | The message | The edit |
|---|---|---|---|
| 1 | main's own `definitions-registry.test.mjs` | `No definition for binning.probe_method` | 5 lines in `utils/vocabulary.js` (as today) |
| 2 | check 4 | ``binning.probe_method is offered and has no rule `bin.probe_method` (static/js/panels/schema/rules.js)`` | 2 lines in `rules.js` |
| 3 | check 1 | ``page-facts.json is stale: run `node scripts/gen-panel-schema.mjs` `` | the command |
| 4 | check 9, five keys | `cell-grouping.partitionings[].binning.method changed shape and its sentence did not …` | 1 line in `factor.js` (its sentence lists the methods), the command |
| 5 | check 6 | `binning: the page offers ['probe_method'] that annzarro.core.binning:METHODS lacks` | 1 line in `annzarro/core/binning.py` |

New for the developer: 3 hand-written lines and the command (steps 2 and 4), beside what main asks today (steps 1 and
5's server list). Step 5 was read and its comparison run; pytest ran it only in the green state.

### 5.3 A new statistic

`probe_stat` added to the group statistics. Main's own tests fire first (`definitions-registry`, a fixed id list in
`group-statistics.test.mjs`). Then check 4 asks for the rule `stat.probe_stat`; `rule-params-descriptors` asks which
descriptor keys are its parameters (its message names no file); checks 1, 9 and 6 follow as for binning. Hand-written:
1 line in `rules.js`, 2 in `schema/cell-gene.js`, 1 in `annzarro/core/group_statistics.py`. The example was taken to
the last three failures and reverted, not to green.

### 5.4 The hole, and the guard that closes it

**A key added to the Cell Plot's `_settings` in `static/js/panels/cell-plot.js`, and to nothing else, fails no check
on the probe** (commit `3e38b6e1e`: all seven suites pass, `--check` passes). "Every key a normaliser writes is
declared" exists for the five types with a pure normaliser (Cell Count, Cell-Gene, Cell Grouping, Gene Signature,
Gene Set). The Cell Plot, the Gene Plot, the Cell Table and the Gene Table hold a `_settings` literal in the panel
module, which no test reads. Control: the same key planted in the Cell Count's normaliser fails with `+ 'probeOption'`.

The branch closes this by construction: the four panels build `_settings` from the descriptor. That step is slice 5,
which is not for 0.9.6. **So slice 2 carries one more test, not built on the probe**: it reads the four panel
modules' `_settings` literals from their source and holds the key names to the descriptors, with a message in the
form of check 2. It leaves again when slice 5 lands. Without it the slice does not do what the ruling asks of it.

A second, smaller gap: a Plot Options field has a label, and 39 of the 55 of a Cell Plot have no help sentence. No
check asks for one (Q-draft M5).

## 6. Bytes: do in-place descriptions slow the page?

Operator's addition of 2026-12-16. The page loads `static/js` as plain modules, with no build step. Measured also: the
server sends JavaScript uncompressed and with `cache-control: no-cache`, so raw bytes are the boot bytes.

### 6.1 Prose against structure (probe `478527f3a`, scripts in `scripts/probe/`)

Method: `strip-schema-prose.mjs` parses each module with espree and removes the sentence argument of every
vocabulary constructor, the prose properties no page code reads, and comments; nothing else is minified.
`measure-schema-bytes.mjs` measures both halves. Control: 179,653 raw bytes reproduced exactly; gzip as one stream
gives 47,841 with zlib level 9 and 47,795 with `gzip -9` (the laptop's 47,812 lies between).

| | Raw bytes | Gzip, one stream |
|---|---|---|
| The folder, 19 modules | 179,653 | 47,841 |
| Structure only | 89,259 | 18,475 |
| Prose the page never reads | 90,394 (50.3 %) | 29,366 (61.4 %) |
| of it: sentences (`doc`) | 36,541 | |
| of it: `why`, `summary`, `defaultNote`, `notCaptured`, `math`, `pseudocode`, the record's sentences | 17,301 | |
| of it: comments | 36,552 | |

**Only 16 of the 19 modules are fetched.** `rules.js`, `plots.js` and `inspect-record.js` (35,634 bytes) have no
importer in the page; the cold load confirms it (16 requests). For the 16: 144,019 bytes, of which 72,568 are prose
(36,541 sentences, 6,049 other prose, 29,978 comments) and 71,451 structure.

**What the page reads at run time** (by `git grep` and by reading the accessors; group i is the page proper, group ii
the agent and headless paths):

| Field | Read by the page | Where |
|---|---|---|
| `doc`, `why`, `summary`, `defaultNote`, `notCaptured` | no | only the generator (`gen-panel-schema.mjs:49, 57, 135, 136`), `panel-words.mjs:23` and tests |
| `math`, `pseudocode`, `code`, `reference`, `params`, `outputs` | no: `rules.js` is not imported | the generator and `rule-registry.test.mjs` |
| `label` of a key | yes | `schema/index.js` `labelOf`, `viewKeyLabel`, through `registrations.js` to `utils/view-diff.js:124, 135, 189` (the "What will change" card) |
| `label` of a type | group ii only | `agents/panel-kinds.js:9` (the page takes it from `panel-types.json`) |
| `default`, `initial`, `defaultTitle` | yes | `opened-form.js:214, 281`, `settings.js:22`; `app/headless.js:43` |
| `plots`, `rule`, `param`, `family`, `aspects`, `names`, `holds` | no reader in the page | left in the structure half: they are structure |

No page code walks a spec's fields generically; the sentences ride along on frozen objects and nothing enumerates them.
The stripped tree was run: 15 Node suites pass on it (`opened-form-matrix` 228 of 228, `view-diff`, `url-history`);
13 tests in 3 suites fail, all of them tests that read the prose.

### 6.2 A cold load, measured (Slurm, headless Chromium, `test_probe_boot_measure.py`)

One view of three tiles (a Cell Plot, a Gene Plot, a Cell Table) on `fixture_small.zarr`; one warm-up load, then 7
cold loads, each in a new browser context with the cache off. Requests and bytes were identical in every load of a
commit. "First plot" is the first frame in which a plot container has drawn data; times are medians of 7.

| Commit | Requests | Module requests | Boot JavaScript, bytes | Schema folder | All boot bytes | First plot, ms (per job) | Last module to first plot, ms |
|---|---|---|---|---|---|---|---|
| main v0.9.5 (`ea507b246`) | 598 | 535 | 7,347,765 | 0 | 11,073,661 | 2,267; 2,650 | 612; 615 |
| **the slice on main** (`58a56a09a`) | 598 | 535 | 7,351,291 | 0 | 11,077,187 | 2,759; 2,694 | 666; 617 |
| int (`aab5978c7`) | 616 | 553 | 7,529,973 | 16 requests, 144,019 | 11,255,641 | 1,991; 2,208; 2,585 | 602; 670; 678 |
| int, prose stripped (`839da6fb4`) | 616 | 553 | 7,457,405 | 16 requests, 71,451 | 11,183,071 | 2,117; 2,701 | 651; 661 |

Against main's boot JavaScript (7,347,765) and all boot bytes (11,073,661):

| | Bytes | Of the JavaScript | Of all boot bytes | Module requests |
|---|---|---|---|---|
| The slice on main | +3,526 | +0.05 % | +0.03 % | +0 |
| int's schema folder as it is | +144,019 | +1.96 % | +1.30 % | +16 |
| int's schema folder, prose out and comments kept | +101,429 | +1.38 % | +0.92 % | +16 |
| int's schema folder, prose and comments out | +71,451 | +0.97 % | +0.65 % | +16 |
| int in all (schema, agent code, other changes) | +182,208 | +2.48 % | +1.64 % | +18 |

**First-plot time cannot resolve these differences here.** Within one quiet job its standard deviation is 57 to 504
ms; two jobs on the same commit differ by up to 590 ms in their medians, and one job on a busy node took 4.4 s.
The time from the last module to the first plot is steadier (standard deviation 16 to 44 ms within a job) and reads
612 to 678 ms on all four commits, with the two main-based commits overlapping each other and int's range. A
difference under about 300 ms cannot be ascribed to the code on this cluster.

**What the laptop must measure**, since the cluster cannot: its usual cold-load timing rule (the standard view, first
plot) on v0.9.5 and on the slice's pull request, where the request list must be identical; and, before 0.10.0 merges,
on the branch before and after the prose split. The test file runs anywhere:
`pytest annzarro/tests/browser/test_probe_boot_measure.py -s` (it needs only pytest and Playwright; it prints one
`PROBE_BOOT` line per load and a summary, and imports no helper).

### 6.3 Against the acceptance

| Step | Boot bytes | First plot | Meets it |
|---|---|---|---|
| Slices 1 to 3 (0.9.6): the page imports nothing of the folder | +0.05 % | the same 535 requests | yes |
| Slice 5 with the prose in place (the branch today) | +1.96 % of the JavaScript | not resolvable here | **no** |
| Slice 5 after slice 4 (prose beside) | +0.97 % of the JavaScript, +0.65 % of all boot bytes, by the stripped probe | not resolvable here; the laptop measures | at the line; see below |

To be clear of the line and not at it, slice 4 also keeps long explanations out of the structure files
(`vocabulary.js` falls from 11,644 to 3,585 bytes, most of it its header comment). The 16 requests need a remedy only
if the laptop's timing shows that they matter. Two cheaper levers exist outside this
design and are the laptop's to judge: compressing JavaScript responses (the folder is 13,930 bytes gzipped after the
split, 36,835 before) and letting the browser cache modules.

## 7. The design that keeps prose in place and off the boot path

### 7.1 The form (recommended): a words file beside each descriptor

```
static/js/panels/schema/cell-plot.js          structure: kind, default, bounds, label, values, attributes
static/js/panels/schema/cell-plot.words.js    prose: one entry per key path
```

```js
// cell-plot.js
title: string({ maxLength: 200, plots: 'none', label: 'Title' }),
// cell-plot.words.js
export const words = {
    $type: { summary: 'A scatter of the cells (2D or 3D) with …' },
    title: { doc: 'The panel title shown in its header.', why: 'the title names the panel; nothing is computed from it' },
    'viewport2D.xrange': { doc: 'x limits.' },
};
```

- **Who imports what.** The page imports only the structure files. The words files are imported by the generator and
  the tests, which join the two by key path before anything else reads a descriptor. The agent, inspect and headless
  paths need no words in the page: they read `panel-schema.json` on the server.
- **What stays in the structure**: `label` and `defaultTitle` (the page shows them), `default`, and every attribute
  (`plots`, `rule`, `names`, …). What moves: `doc`, `why`, `summary`, `defaultNote`, `notCaptured`, and for the rules
  `math` and `pseudocode` (`rules.js` is not fetched today, so its split is for uniformity and can wait).
- **A sentence built from a value** (`hoverInfo` names `cellGroupType()`, the axis helper writes "The x axis") is
  built in the words file, which may import what it needs: only the generator pays for that import.

### 7.2 What it costs the single-source rule

| The rule | Before | After |
|---|---|---|
| A description is written where the structure is defined | in the same expression | in the file beside it, under the same key path |
| A new key | one line in one file | one line in each of two files of the same folder |
| A key without a sentence | check 2 fails, naming the descriptor | check 2 fails, naming the words file and the path to add |
| A sentence without a key (a removed or renamed key) | cannot happen | check 2 fails the other way: "cell-plot.words.js has `oldKey` and the descriptor does not" |
| A shape changed and its sentence not | check 9 | check 9, unchanged: the generator hashes the joined form |
| Each fact has one home | yes | yes: no sentence is generated or copied; `panel-schema.json` is as today |

**What the generator and the checks change**: the generator imports `<type>.words.js` for each descriptor and joins
(about 30 lines); the constructors lose their first argument; check 2 compares the two key-path sets in both
directions; the 13 tests that read prose from a spec read the joined form through `panel-schema-lib.mjs`. The move
itself is mechanical: the probe's stripper already separates every sentence from its key, so the same pass writes the
words files. The five places it handles by convention (prose passed through `input`, `pair`, `statistic`, `section`
and `binningOf`; the `[id, visible, doc]` tuples of `gene-set.js`) are rewritten by hand, and `rule()`'s import-time
demand for `math` moves into check 4.

**Drift between the halves** is caught by check 2 (both directions, at every L1), by check 9 (a shape change needs
its words read) and by check 1 (the joined output is committed).

### 7.3 The alternative: a generated structure file

Keep every sentence exactly where it is, and let the generator also write a stripped copy of each descriptor, which
the page imports. It keeps the rule to the letter. It costs more elsewhere: the page then runs generated JavaScript,
which this code base has nowhere else ("there is no build step"); a developer who edits a descriptor and does not run
the generator sees the old behaviour in the browser, until CI's check 1; and the stripping rests on conventions (the
five places above) that a new helper can silently break, which would put prose back on the boot path with no failing
test unless a byte budget guards it. Recommended only if the operator holds the letter of "in the same place" above a
second file (Q-draft M2).

## 8. Now or after 0.10.0

**Recommended: now, as 0.9.6 work (0.9.7 if 0.9.6 is cut within days)**: slices 1 to 3 below. Slices 4 and 5 with 0.10.0.

| | Now | After 0.10.0 |
|---|---|---|
| What main gains | from the next feature on, a new stored key, method or statistic is declared, described and ruled by its author, at the commit that adds it | nothing until the merge |
| Measured cost per feature | one line and a command for a key; three lines for a method (section 5) | none on main; the same work done later by the nexus, without the author's knowledge of the feature |
| Drift meanwhile | caught at main's L1 | found at each merge of main: 0.9.5 alone brought 47 commits over 45 product JavaScript files; this pass found one stored key (`colorsPast`, derived) and one stale document key that no check on main sees |
| The 0.10.0 merge | smaller by 53 files and 14,257 lines, already exercised by main's own changes and by the laptop's M5 slices | carries the whole foundation untested by main's development |
| Page cost | +0.05 % boot bytes, the same requests | none |
| CI cost | under 10 s per run | none |

**Risk of now.**

1. Edits in 19 modules of main, among them hot ones (`cell-group-source.js` 4 commits on main since the merge base,
   `source-registry.js`). They are one-word edits and applied cleanly; the pull request is rebuilt from the release
   branch's head on the day it is opened.
2. Until slice 5, a descriptor is a second declaration beside the panel's code for four panel types. The guard of
   5.4 holds the key names; it does not hold defaults. Main's developers can declare a default the panel does not
   use. Slice 5 removes the second declaration.
3. Main's developers meet checks 3, 4 and 9, which ask for knowledge of the rules registry. The messages name the
   file and the form; two are improved first (5.1). The laptop should try one real feature against the pull request
   before merging it.
4. The branch must take the slice back by its merge of main with no fork: section 3.3, made first, in slice 1.

**Risk of after.** The checks exist to stop silent drift between a feature and its description. Until they run on
main, every release repeats the replay the operator asked for in item 2, by hand; and the M5 slices the laptop makes
on main (18 of them name a module main changed since the merge base) change modules the descriptors read with nothing
holding the two together.

## 9. The plan, ranked

Days are agent-days and chosen estimates; sizes are measured where a probe exists.

| # | Slice | Lands | Size | Days | Owner |
|---|---|---|---|---|---|
| 1 | **Align the branch** so shared files are the same on both sides (3.3): the generator's optional record, the record tests in their own file, the 16 accessors in a branch-only module, the facts reader in `annzarro/core`; the two message fixes of 5.1 | branch | about −130/+130 lines moved in 6 files | 1 | nexus |
| 2 | **Descriptors, rules and their checks on main**: section 3.1, as a copy of the aligned branch files with the `export` hunks, regenerated on main; plus the settings-literal guard of 5.4 (new, one Node test) | pull request into the laptop's release branch, 0.9.6 | 53 files: 3,135 hand-written lines copied, 11,038 generated, 21 files of main +84/−58 (probe `5bbe206a2`); the guard about 60 lines | 1.5, with the full gate and one review round | nexus builds; the laptop reviews and merges |
| 3 | **The test ratchet on main**: `annzarro/tests/static/test_test_ratchet.py` (182 lines, standard library only) and a `test_names.json` written on main. M5's rule for removing a test needs it there (section 10 below) | pull request, 0.9.6; independent of 2 | 1 file and 1 generated file | 0.25 | nexus builds; the laptop merges |
| 4 | **Prose beside structure** (section 7), applied by one script to the branch and to main in the same week | branch, and a pull request for main | 16 descriptor modules rewritten, 16 words files; 36,541 bytes of sentences moved | 1.5 | nexus; needs Q-draft M2 |
| 5 | **The panels read their descriptors**: `opened-form.js`, `settings.js`, `dataset-fill.js`, `registrations.js` and the nine panel modules (on int: +34/−140 in the panel modules, −209 in `panel-ui-update.js`). From here the page fetches the folder | with the 0.10.0 merge; not before slice 4 and not before the laptop's timing passes | on int 318 + 31 + 202 + 10 new lines | none extra: it is in the branch | arrives with the branch; the laptop's timing gates it |
| 6 | The schema page of the docs on main (`docs/_tools/schema_page.py`, the pure half of `annzarro/agent/schema.py` moved to `annzarro/core`) | pull request, any 0.9.x | about 300 lines, 4 lines of docs config | 0.5 | nexus; only if the laptop wants the page before 0.10.0 |

Slices 2 and 3 do not wait for each other. Slice 2 waits for slice 1 (one day). Nothing in 1 to 3 waits for a
question: M1, M3, M4 and M5 below are taken as recommended meanwhile, and only slice 4 needs M2 answered.

**If it must be smaller**: slice 2 without `rules.js`, `plots.js`, `page-facts.json` and checks 3, 4 and 6 (about
−560 hand-written lines and −1,679 generated). It then covers "every stored key has a description" and not "every
binning method has a rule"; not recommended, since the rule checks cost under 2 s and are the half that main's
statistics work exercises.

## 10. M5 under the new ownership rule (item 4)

Recomputed at `5c0ca041b` against main `47a814302`; the detail is `design-0100-m5-inventory.md` A.5a, committed with
this design.

- **23 slices are wholly main-owned** and so the laptop's: 1a, 1b, 1c, 1e, 1g, 2a to 2f, 3a to 3f, 3h, 4a to 4e
  (34.5 of the 44.75 days, about −4,050 product lines).
- **8 are mixed** (1d, 1f, 1h, 2g, 2h, 2i, 3g, 3i): the laptop's on main, with a branch-only part for the nexus.
  The nexus's whole implementing share is about 108 product lines, about 130 test lines, the scripted reruns of 2g
  (26 files) and 3g (10 files) after the merge, and the test-ratchet half of 1f.
- **None is wholly branch-owned.** The inventory's Owner column was wrong for seven slices; it is corrected.
- **Main moved**: 88 paths in 47 commits since the merge base; 18 slices now name a hot module, where the
  inventory said none did. A main-owned slice takes its baseline with `files.py --ref` at the main commit.
- **The test ratchet is branch-only**, so the inventory's procedure for removing a test (4.7) cannot run on main.
  Slice 3 above puts it there; until then a main slice that removes a test lists the names in its commit message.
- **The scripts are current**: `files.py`, `ceilings.py` and the two self-tests run unchanged at head; no script holds
  a commit or a path. One row of `legacy_register.tsv` had moved with `check.py` and is corrected (`legacy.py
  --check` passes). Not rerun: the dead-code and duplication instruments, so 1g's and 1h's file lists stand as
  measured at `5c1c5bc92`.

## 11. Q-drafts for the operator

Each has a recommendation, taken meanwhile unless said otherwise.

**M1. The main-first slice now?** Slices 1 to 3 as 0.9.6 work, built by the nexus as pull requests into the laptop's
release branch. Measured: +0.05 % boot bytes and no new request, under 10 s of CI, one line per new key.
**Recommended:** yes. **If answered "after 0.10.0":** the nexus replays each main release by hand until then, and the
0.10.0 merge carries the foundation untested by main's own work.

**M2. Where does the prose live once the page reads descriptors?** In place it costs +1.96 % of boot JavaScript,
which misses the acceptance. Choices: (a) a words file beside each descriptor, hand-written, joined by the generator,
held by a two-way check (recommended; +0.97 %, no generated code on the page); (b) the sentences stay in place and
the page imports a generated, stripped copy (keeps the rule to the letter; the page runs generated code and a
forgotten regeneration shows stale behaviour); (c) leave it and accept about +2 %. **Meanwhile:** not started; slices
1 to 3 do not depend on it.

**M3. The settings-literal guard in slice 2?** Without it a new key of four panel types fails no check on main (5.4).
**Recommended:** yes, about 60 lines of test, removed again by slice 5. **If answered no:** the slice covers five of
nine panel types.

**M4. Should adding a key require the confirm command?** Today check 9 treats a new key as a change of the panel
type's shape, so each new key needs `--confirm <type>`. **Recommended:** no; the type's shape leaves out its key
names, and the command stays for a real change of a key's own shape (Q42). **If answered otherwise:** one more
command per key, with no sentence it protects.

**M5. A sentence for every Plot Options field?** 39 of a Cell Plot's 55 fields have a label and no help sentence, and
nothing asks for one, so "every stored key has a description" holds for descriptor keys only. Choices: (a) a check
that a new field has a sentence, with today's fields on a list that may only shrink (recommended, with slice 2 or
after it); (b) write all of them now (main-owned registry: the laptop's); (c) leave labels as the description.

**M6. Who measures first-plot time?** The cluster cannot resolve under about 300 ms. **Recommended:** the laptop runs
its timing rule on the slice-2 pull request (expected: an identical request list) and again on the branch before
0.10.0 merges, before and after slice 4; the probe test is offered as the common instrument.

## 12. Measurements and probes

Probe branches (local, not pushed, not for merging):

| Branch | Head | Holds |
|---|---|---|
| `local/v0100-main-first-probe-port` | `58a56a09a` | from main: the slice (`5bbe206a2`), the three worked examples as failing commits and fixes (`3e38b6e1e` to `23487ed90`), their revert, the boot test |
| `local/v0100-main-first-probe-strip` | `839da6fb4` | from int: `scripts/probe/strip-schema-prose.mjs`, `measure-schema-bytes.mjs`, a README (`478527f3a`); the stripped folder (`5e8479b74`); the boot test |
| `local/v0100-main-first-probe-boot` | `aab5978c7` | from int: `annzarro/tests/browser/test_probe_boot_measure.py` |
| `local/v0100-main-first-probe-boot-main` | `ea507b246` | from main: the same test |

Slurm jobs (`gate.sbatch`, all COMPLETED unless said):

| Job | Commit | Mode | Result |
|---|---|---|---|
| 14158864 | int `5c0ca041b` | node | 6,533 passed, 63.9 s, wall 85 s |
| 14158865 | main `47a814302` | node | 5,885 passed, 60.3 s, wall 84 s |
| 14159724 | probe `5bbe206a2` | node | 5,974 passed, 59.9 s, wall 84 s, lint 178 warnings |
| 14158866 | int | pytest `test_method_parity.py` | 14 passed, 1 xfailed, 3.6 s |
| 14159760 | probe | pytest `test_method_parity.py` | 13 passed, 3.0 s |
| 14159727 | probe | pytest `annzarro/tests/static` | 153 passed, 1 failed (`test_bundle_within_budget`, baseline), 30.2 s |
| 14159735 | main | pytest `annzarro/tests/static` | 140 passed, 1 failed (the same), 25.4 s |
| 14158655, 14158779 | int `4a6f77723` | boot | first plot 4,436 (busy node); 1,991 |
| 14158820, 14159087 | int `aab5978c7` | boot | 2,208; 2,585 |
| 14159083, 14159084 | stripped `839da6fb4` | boot | 2,117; 2,701 |
| 14159085, 14159086 | main `ea507b246` | boot | 2,267; 2,650 |
| 14159743, 14159751 | slice on main `58a56a09a` | boot | 2,759; 2,694 |

The boot records (every request of every load) are in the workspace's
`scratch-fsprobe/main-first-boot/<sha>-<job>.json`. The full-gate reference is array `14154060` at `907430763`.

**Not measured, and said so**: pytest outside `annzarro/tests/static` and the browser suites on the probe (the slice
adds no page import, and the full gate belongs to the pull request); the settings-literal guard (designed, not
built); whether main's 186 documents stay clean after 0.9.6's own changes; first-plot time below the cluster's noise;
the worked example for a statistic was not taken to green.
