/**
 * The presets are sets of options reachable through Plot Options (operator, 2026-11-30: "The presets should just be a set of options that
 * are all reachable through the plot options."). Every value a preset sets belongs to a control Plot Options shows, and once the preset is
 * applied that control reads the value the preset set: no state of the preset's own (Bare once hid every axis, so Grid did nothing).
 *
 * Run:  node --test annzarro/tests/js/preset-reach.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { fieldsOf, readField, schema, CASES } from './helpers/plot-figures.mjs';

const { applyPreset, PRESETS } = schema;
await import('../../../static/js/panels/plot-utilities/aesthetics-kinds.js');
const PO = await import('../../../static/js/panels/plot-utilities/plot-options.js');

const isObject = (v) => v !== null && typeof v === 'object' && !Array.isArray(v);

/** The settings keys a kind's controls hold (their paths, the switches beside them, a margins field's four sides). */
function reachable(kind) {
    const keys = new Set();
    for (const f of fieldsOf(kind)) for (const p of [f.path, f.unlinkedPath, f.autoPath]) if (p) keys.add(p);
    return keys;
}

/** Whether a control of `kind` for the key is shown in some mode and view of the plot (a hidden one comes back with its mode). */
const shownSomewhere = (kind, field) => kind === 'cell-plot' || kind === 'gene-plot'
    || CASES.some((c) => c.kind === kind && (typeof field.when !== 'function' || field.when(c.base, kind, { kind })));

test('the Cell Plot\'s and Gene Plot\'s presets set only keys a Plot Options control holds', () => {
    for (const kind of ['cell-plot', 'gene-plot']) {
        const keys = reachable(kind);
        for (const name of ['default', 'publication', 'bare']) {
            const changes = PO.presetChanges(name);
            const orphans = Object.keys(changes).filter((k) => !keys.has(k));
            assert.deepEqual(orphans, [], `${kind} / ${name}: values no Plot Options control holds: ${orphans.join(', ')}`);
        }
    }
});

test('the Cell-Gene and Count presets set only fields of their kind, each shown somewhere, and the field then reads the preset\'s value', () => {
    for (const kind of ['cell-gene', 'cell-count']) {
        for (const name of PRESETS.filter((n) => n !== 'default')) {
            const next = applyPreset({}, name, kind);
            for (const f of fieldsOf(kind)) {
                const stored = f.path.split('.').reduce((o, k) => (isObject(o) ? o[k] : undefined), next);
                if (stored === undefined) continue;
                assert.ok(shownSomewhere(kind, f), `${kind} / ${name}: ${f.id} is set but no Plot Options control of ${kind} shows it`);
                assert.deepEqual(readField(next, f, kind), stored, `${kind} / ${name}: ${f.id}`);
            }
        }
    }
});

test('Default sets nothing but defaults: every control reads its default', () => {
    for (const kind of ['cell-gene', 'cell-count']) {
        const next = applyPreset({ look: { grid: false, axisLines: true, fontSize: 20 } }, 'default', kind);
        for (const f of fieldsOf(kind)) {
            if (f.section === 'export' || f.copy === false) continue;
            assert.deepEqual(readField(next, f, kind), schema.defaultOf(f, kind, next), `${kind}: ${f.id}`);
        }
    }
});

test('no preset leaves a state that hides a whole axis (an axis `visible`)', () => {
    for (const name of ['default', 'publication', 'bare']) assert.equal('bare' in PO.presetChanges(name), false, name);
});
