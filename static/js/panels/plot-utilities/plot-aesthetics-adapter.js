/**
 * The settings adapter of the Cell Plot and the Gene Plot (pop-over unification U3; design note popover-unify-080 section 3):
 * what the shared Plot Options renderer (options-popover.js) needs of a panel that keeps its look on a mutable settings
 * object at keys of its own (aesthetics-kinds.js), rather than a configuration it replaces.
 *
 * `commit(next, label)` takes the configuration the renderer worked out (a copy of the settings with one field, or one
 * section's fields, changed) and, for every field whose value differs from the settings now:
 *   1. writes `settings[key]` (or deletes it), then lets `initialize` fill the defaults the plot stores (a value at its
 *      default is absent in `next`, but these plots have always kept it);
 *   2. runs the field's apply hook (`hooks[field.id]`: the plot's existing update function), once per hook;
 *   3. notifies `plotSettingsChanged` (Undo and the menu listen), one event per field;
 *   4. takes the plot off Default when the look changed (`styleDefault` true becomes false), as the menu always did.
 * A reset or a preset (the label says so) draws the plot from its settings in one go (`relook`) instead of
 * running each hook. There is no undo step of its own: plot-undo.js observes the settings.
 *
 * Pure: no DOM and no Plotly (everything that touches the plot is passed in), so annzarro/tests/js holds it in Node.
 */
import { fieldsOf, readField, readMargins, readAuto } from './options-schema.js';

const same = (a, b) => JSON.stringify(a ?? null) === JSON.stringify(b ?? null);
const clone = (v) => (v === undefined ? v : JSON.parse(JSON.stringify(v)));

/**
 * @param {Object} o
 * @param {string} o.kind - 'cell-plot' or 'gene-plot'
 * @param {Object} o.settings - the panel's settings, written in place
 * @param {Object<string, (settings: Object) => *>} o.hooks - apply hook by field id
 * @param {(settings: Object) => void} o.initialize - fills the defaults the plot stores
 * @param {(settings: Object) => void} o.relook - draws the plot from its settings
 * @param {(setting: string, value: *) => void} o.notify - one `plotSettingsChanged`
 * @returns {{config: () => Object, commit: (next: Object, label: string) => string[]}}
 */
export function createSettingsAdapter({ kind, settings, hooks, initialize, relook, notify: tell }) {
    // while a transaction is open the changes are held: Undo listens to them and would make a step of the drag's first preview
    let held = null;
    const notify = (setting, value) => { if (held) held.set(setting, value); else tell(setting, value); };
    return {
        config: () => settings,
        /**
         * A gesture of many changes that is one step (a slider being dragged in Plot Options, A5 V3): `preview(next)` is a commit with
         * no step of its own (plot-undo.js observes the settings once, at the release), `commit()` ends it, `cancel()` puts back what the
         * settings were at `begin`. The plot is drawn as the hooks draw it, at each preview.
         */
        transaction(label = '') {
            const before = clone(settings);
            let open = true;
            held = new Map();
            return {
                label, before,
                mode: () => 'live',
                preview: (next) => { if (!open) return false; this.commit(next, label); return true; },
                commit: () => {
                    if (!open) return false;
                    open = false;
                    const sent = held;
                    held = null;
                    for (const [setting, value] of sent) tell(setting, value);      // one notice per setting, at the end: Undo makes one step
                    return true;
                },
                cancel: () => {
                    if (!open) return false;
                    open = false;
                    held = null;
                    this.commit(before, label);
                    // exactly what it was: `initialize` fills the defaults a plot stores, and a key that was absent stays absent (a saved link
                    // or session stores the settings as they are)
                    for (const k of Object.keys(settings)) if (!(k in before)) delete settings[k];
                    for (const k of Object.keys(before)) if (!same(settings[k], before[k])) settings[k] = clone(before[k]);
                    return true;
                }
            };
        },
        commit(next, label = '') {
            const whole = /^reset|preset$/.test(label);
            // a preset or a reset also takes a stored value the control cannot show (a font that is not in the menu reads as the default):
            // no hidden state is left behind
            const raw = (f) => JSON.stringify(next[f.path]) !== JSON.stringify(settings[f.path]);
            const differs = (f) => !same(readField(next, f, kind), readField(settings, f, kind)) || (whole && raw(f))
                || (f.unlinkedPath && readMargins(next, f, kind).unlinked !== readMargins(settings, f, kind).unlinked)
                || (f.autoPath && readAuto(next, f) !== readAuto(settings, f));
            const was = settings.styleDefault === true;
            const changed = fieldsOf(kind).filter((f) => f.path && !f.element && differs(f));
            for (const f of changed) {
                if (next[f.path] === undefined) delete settings[f.path];
                else settings[f.path] = clone(next[f.path]);
                if (f.autoPath) settings[f.autoPath] = readAuto(next, f);      // stored as true or false, as the plot always did
                if (f.unlinkedPath) {
                    if (next[f.unlinkedPath] === undefined) delete settings[f.unlinkedPath];
                    else settings[f.unlinkedPath] = next[f.unlinkedPath];
                }
            }
            initialize(settings);
            // on Default or not: as `next` says (a preset), else a look of its own, whatever the default is (the renderer drops
            // `styleDefault` from `next` for a look field)
            if ('styleDefault' in next) settings.styleDefault = next.styleDefault;
            else if (was) settings.styleDefault = false;
            if (!changed.length) return [];
            if (whole) relook(settings);
            else {
                const ran = new Set();
                for (const f of changed) {
                    const hook = hooks[f.id];
                    if (!hook || ran.has(hook)) continue;
                    ran.add(hook);
                    hook(settings);
                }
            }
            if (whole && /^reset/.test(label)) notify(label, null);
            else for (const f of changed) notify(f.id, readField(settings, f, kind));
            return changed.map((f) => f.id);
        }
    };
}
