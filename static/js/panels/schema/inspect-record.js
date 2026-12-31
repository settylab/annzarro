/**
 * What the page reports of a tile: the keys of the record `annzarroHeadless.inspect()` answers (app/headless-inspect.js), of the facts
 * inside it, and the part of it the view upload keeps. One sentence for each key, so the server's lists of them (annzarro/server/agent/
 * view_form.py FACT_KEYS and RECORD_KEYS) have one source: the generator writes this into page-facts.json (`record`, `states`)
 * and annzarro/agent/facts.py reads it (design-0100-one-source.md 3 and appendix row S7). Pure: no DOM.
 */
import { PANEL_STATES } from '../../utils/headless-ready.js';

/** The record of one tile, `inspect()`'s answer for it: key -> what it holds. */
const TILE = Object.freeze({
    panel: 'The tile\'s panel id.',
    type: 'The panel type, such as `cell-plot`.',
    title: 'The panel\'s title as the tile shows it.',
    state: 'Where the tile ended: one of `states`, `pending` while it is not final, or `missing` for a tile that is not open.',
    message: 'What the tile says about its state, in its own words.',
    rect: 'The tile in page pixels: [x, y, width, height], whole numbers.',
    coverage: 'What the status strip says is shown of what, or null (the coverage fact).',
    notices: 'The notices the tile states, by kind (the notice fact).',
    drawn: 'What the graph holds, read from its own layout and data, or null (the drawn fact; null too while the plot asks the user, whatever it shows meanwhile).',
    inputs: 'What the panel reads, as the summary of its configuration: [{label, value, missing?}].',
    problems: 'What the configuration\'s normalizer objects to, as [{field, reason}]; empty for a type with no normalizer.'
});

/** The facts a tile carries, and the keys of each (the server keeps these and drops any other key). */
const FACTS = Object.freeze({
    coverage: Object.freeze({
        doc: 'What is shown of what: the status strip\'s own value.',
        keys: Object.freeze({
            shown: 'How many are shown.', total: 'Out of how many, or null when unknown.', unit: 'What is counted (cells, genes, ...).',
            role: 'Whether what is missing hides data (`restricts`) or only describes it (`describes`).', complete: 'Whether nothing is left out.',
            headline: 'The strip\'s one line.', lines: 'The strip\'s lines.', gaps: 'What is left out and why: a list of gap facts.'
        })
    }),
    gap: Object.freeze({
        doc: 'One thing the coverage leaves out (never the names of cells or genes).',
        keys: Object.freeze({
            reason: 'Why: `filtered`, `outside`, `unfocused`, `sampled`, `empty`, `unavailable`, `capped`, `failed` or `unreported`.', detail: 'The reason in words.',
            source: 'Which source it concerns.', count: 'How many.', hides: 'What it hides.', kind: 'The kind of gap.'
        })
    }),
    notice: Object.freeze({
        doc: 'One notice of a tile: the source\'s state, a strip tag or a gap.',
        keys: Object.freeze({
            kind: 'The state, tag or gap kind.', level: '`notice`, `warning` or `error`.', text: 'What it says.',
            origin: '`source`, `tag` or `gap`.', reason: 'Why, for a source that refused or a gap.'
        })
    }),
    drawn: Object.freeze({
        doc: 'What a graph holds, read from the page\'s own layout and data.',
        keys: Object.freeze({
            points: 'Points drawn, or null for a graph with none.', traces: 'Traces in the graph.', mode: '`large` (the large-plot mode) or `normal`.',
            legend_entries: 'Entries the legend lists.', x_range: 'The x axis range [low, high] or null.', y_range: 'The y axis range or null.',
            color_range: 'The range of a numeric color, [low, high], or null.'
        })
    }),
    subset: Object.freeze({
        doc: 'The subset the set asked for and the one the page applied.',
        keys: Object.freeze({
            requested: 'The set\'s subset (null: every cell).', applied: 'The subset the page applied.', n: 'Cells in the subset.', n_total: 'Cells in the dataset.'
        })
    })
});

/** The keys of a tile record that the view upload keeps (agents/view-upload.js). */
const VIEW_KEYS = Object.freeze(['state', 'message', 'coverage', 'notices']);

/** The record as the generator writes it into page-facts.json: `{tile, facts, view}` and the end states of a tile. */
// export-unused-ok: scripts/gen-panel-schema.mjs imports the module and reads it
export const INSPECT_RECORD = Object.freeze({ tile: TILE, facts: FACTS, view: VIEW_KEYS, states: Object.freeze([...PANEL_STATES]) });
