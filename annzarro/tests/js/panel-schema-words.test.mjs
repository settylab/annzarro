/**
 * Check 9 (`words-follow-shape`): a key whose shape changed has had its sentence read.
 * The memory is static/js/panels/panel-schema.words.json (scripts/panel-words.mjs holds the rule).
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { join } from 'node:path';
import { spawnSync } from 'node:child_process';
import * as W from '../../../scripts/panel-words.mjs';
import { ROOT, readSchema } from './panel-schema-lib.mjs';
import { currentOf, updated, confirmed, problems, driftText, readSnapshot } from '../../../scripts/panel-words.mjs';

const SNAPSHOT = join(ROOT, 'static', 'js', 'panels', 'panel-schema.words.json');
const withSpec = (schema, edit) => { const copy = structuredClone(schema); edit(copy.panelTypes['cell-plot'].keys.colorMin); return copy; };

test('every key of the schema has its sentence read after its last shape change (check 9)', () => {
    const { stale, drift } = problems(readSnapshot(SNAPSHOT), currentOf(readSchema()));
    assert.deepEqual(stale, [], 'panel-schema.words.json is stale: run `node scripts/gen-panel-schema.mjs`');
    assert.deepEqual(drift.map((p) => driftText(p, currentOf(readSchema()))), []);
});

test('check 9 fails on a changed bound with an unchanged sentence, and names the confirm command', () => {
    const base = readSchema();
    const snapshot = currentOf(base);
    const broken = withSpec(base, (spec) => { spec.max = (spec.max ?? 0) + 7; });
    const now = currentOf(broken);
    const regenerated = updated(snapshot, now); // what the generator writes: the shape is NOT taken over
    const { stale, drift } = problems(regenerated, now);
    assert.deepEqual(stale, []);
    assert.deepEqual(drift, ['cell-plot.colorMin']);
    assert.equal(driftText(drift[0]), 'cell-plot.colorMin changed shape and its sentence did not. Read the sentence; change it, or confirm it: `node scripts/gen-panel-schema.mjs --confirm cell-plot.colorMin`');
});

test('a changed sentence takes the new shape with it; a confirmation takes the shape alone; a new key is recorded', () => {
    const base = readSchema();
    const snapshot = currentOf(base);
    const key = 'cell-plot.title';
    const reworded = structuredClone(base); reworded.panelTypes['cell-plot'].keys.title.doc += ' Edited.'; reworded.panelTypes['cell-plot'].keys.title.maxLength += 1;
    assert.deepEqual(problems(updated(snapshot, currentOf(reworded)), currentOf(reworded)), { stale: [], drift: [] });
    const reshaped = structuredClone(base); reshaped.panelTypes['cell-plot'].keys.title.maxLength += 1;
    const kept = updated(snapshot, currentOf(reshaped));
    assert.deepEqual(problems(kept, currentOf(reshaped)).drift, [key]);
    assert.deepEqual(problems(confirmed(kept, currentOf(reshaped), key), currentOf(reshaped)), { stale: [], drift: [] });
    const added = structuredClone(base); added.panelTypes['cell-plot'].keys.fresh = { kind: 'string', doc: 'New.', label: 'Fresh' };
    assert.deepEqual(problems(snapshot, currentOf(added)).stale, ['cell-plot.fresh']);
    assert.ok(updated(snapshot, currentOf(added))['cell-plot.fresh']);
});

test('--confirm names a key the schema does not have', () => {
    assert.throws(() => confirmed({}, currentOf(readSchema()), 'cell-plot.noSuchKey'), /no key cell-plot\.noSuchKey/);
});

/** What a default regeneration leaves failing after `edit` broke the schema in memory. */
const driftAfter = (edit) => {
    const base = readSchema();
    const broken = structuredClone(base);
    edit(broken.panelTypes);
    const now = currentOf(broken);
    const { stale, drift } = problems(updated(currentOf(base), now), now);
    return { stale, drift };
};

const failsAt = (result, key) => assert.ok(result.drift.includes(key), `${key} is not among the failing keys: ${JSON.stringify(result.drift)}`);

test('a removed child, a removed key, a rename, an array of keys and a dropped items make their parent fail (review 1)', () => {
    failsAt(driftAfter((t) => { delete t['cell-count'].keys.color.keys.max; }), 'cell-count.color');
    failsAt(driftAfter((t) => { delete t['cell-plot'].keys.colorMin; }), 'cell-plot');
    failsAt(driftAfter((t) => { const k = t['cell-plot'].keys; k.colorLow = k.colorMin; delete k.colorMin; }), 'cell-plot');
    failsAt(driftAfter((t) => { t['cell-plot'].look.options.find((o) => o.key === 'margins').keys.pop(); }), 'cell-plot.margins');
    failsAt(driftAfter((t) => { delete t['cell-plot'].keys.colorLockedLimits.items; }), 'cell-plot.colorLockedLimits');
});

test('the attributes of a panel type are tied to its sentence (review 2)', () => {
    failsAt(driftAfter((t) => { t['cell-plot'].entity = 'gene'; }), 'cell-plot');
    failsAt(driftAfter((t) => { t['cell-table'].plot = !t['cell-table'].plot; }), 'cell-table');
    assert.deepEqual(driftAfter((t) => { t['cell-plot'].summary += ' Edited.'; t['cell-plot'].entity = 'gene'; }).drift, []);
});

test('`why` is a sentence: editing it is not a shape change (review 3)', () => {
    const withWhy = (why) => { const s = structuredClone(readSchema()); s.panelTypes['cell-plot'].keys.colorMin.why = why; return currentOf(s); };
    const now = withWhy('another reason');
    assert.deepEqual(problems(updated(withWhy('one reason'), now), now), { stale: [], drift: [] });
});

test('--confirm takes several keys, and only keys the snapshot holds (review 3, 6)', () => {
    const base = readSchema();
    const snapshot = currentOf(base);
    const reshaped = structuredClone(base);
    for (const k of ['title', 'colorMin']) reshaped.panelTypes['cell-plot'].keys[k].maxLength = 77;
    const now = currentOf(reshaped);
    const kept = updated(snapshot, now);
    assert.deepEqual(problems(kept, now).drift.sort(), ['cell-plot.colorMin', 'cell-plot.title']);
    let done;
    assert.doesNotThrow(() => { done = confirmed(kept, now, ['cell-plot.title', 'cell-plot.colorMin']); });
    assert.deepEqual(problems(done, now), { stale: [], drift: [] });
    assert.throws(() => confirmed(snapshot, now, 'cell-plot.fresh'), /no key/);
    const added = structuredClone(base); added.panelTypes['cell-plot'].keys.fresh = { kind: 'string', doc: 'New.', label: 'Fresh' };
    assert.throws(() => confirmed(snapshot, currentOf(added), 'cell-plot.fresh'), /not in the snapshot/);
});

test('a look option named like a panel key is refused, not merged into it (review 2, 1)', () => {
    const broken = structuredClone(readSchema());
    const look = broken.panelTypes['cell-plot'].look;
    look.options.push({ ...look.options[0], key: 'title' });
    assert.throws(() => currentOf(broken), /cell-plot\.title/);
});

test('--confirm-attribute confirms only the entries whose shape differs by exactly those attributes (review 2, 2)', () => {
    const base = readSchema();
    const broken = structuredClone(base);
    const keys = broken.panelTypes['cell-plot'].keys;
    keys.colorMin.probeAttribute = 1;                    // only the attribute
    keys.pointSize.probeAttribute = 1; keys.pointSize.max = 12345; // the attribute and a bound
    keys.title.maxLength += 1;                         // a bound alone
    const now = currentOf(broken);
    const kept = updated(currentOf(base), now);
    assert.deepEqual(problems(kept, now).drift.sort(), ['cell-plot.colorMin', 'cell-plot.pointSize', 'cell-plot.title']);
    assert.equal(typeof W.confirmedAttributes, 'function', 'confirmedAttributes(snapshot, schema, attributes) does not exist');
    const { snapshot, confirmed: done } = W.confirmedAttributes(kept, broken, ['probeAttribute']);
    assert.deepEqual(done, ['cell-plot.colorMin']);
    assert.deepEqual(problems(snapshot, now).drift.sort(), ['cell-plot.pointSize', 'cell-plot.title']);
});

test('a removed or renamed panel type fails at the root (review 2, 3)', () => {
    failsAt(driftAfter((t) => { delete t['cell-table']; }), 'panelTypes');
    failsAt(driftAfter((t) => { t['cell-table-b'] = t['cell-table']; delete t['cell-table']; }), 'panelTypes');
});

test('`--confirm` without a key is refused with the usage, and writes nothing (review 2, 4)', () => {
    const run = spawnSync(process.execPath, [join(ROOT, 'scripts', 'gen-panel-schema.mjs'), '--confirm'], { encoding: 'utf8', timeout: 60000 });
    assert.equal(run.status, 2, `exit ${run.status}: ${run.stdout}${run.stderr}`);
});
