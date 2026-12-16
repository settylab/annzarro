/**
 * Check 9 (`words-follow-shape`): a key whose shape changed has had its sentence read.
 * The memory is static/js/panels/panel-schema.words.json (scripts/panel-words.mjs holds the rule).
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { join } from 'node:path';
import { ROOT, readSchema } from './panel-schema-lib.mjs';
import { currentOf, updated, confirmed, problems, driftText, readSnapshot } from '../../../scripts/panel-words.mjs';

const SNAPSHOT = join(ROOT, 'static', 'js', 'panels', 'panel-schema.words.json');
const withSpec = (schema, edit) => { const copy = structuredClone(schema); edit(copy.panelTypes['cell-plot'].keys.colorMin); return copy; };

test('every key of the schema has its sentence read after its last shape change (check 9)', () => {
    const { stale, drift } = problems(readSnapshot(SNAPSHOT), currentOf(readSchema()));
    assert.deepEqual(stale, [], 'panel-schema.words.json is stale: run `node scripts/gen-panel-schema.mjs`');
    assert.deepEqual(drift.map(driftText), []);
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
