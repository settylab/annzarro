/**
 * The item chooser (ui/item-chooser.js, UX 7 of design-sets-order-ux.md): the entries a layer row's select lists, what each
 * choice does to the row's lock, the search that merges the sets with the genes, and that the wiring is in the one place every
 * consumer shares. Nothing is stored beyond `column` and `locked`.
 *
 * Run:  node --test annzarro/tests/js/item-chooser.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, existsSync } from 'node:fs';
import { chooserEntries, heldItem, lockOfKind, localHits, mergeHits, pushRecent, lockUsable, markNamed } from '../../../static/js/ui/item-chooser-model.js';
import { NameSearchModel } from '../../../static/js/utils/name-picker.js';

const label = (name, kind) => `${kind === 'kept' ? 'Locked' : 'Focused'} gene ${name}`;
const base = { focused: 'Cd3e', kept: '', locked: false, follow: true, recents: [], label };
const kinds = (r) => r.entries.map((e) => `${e.kind}:${e.value}`);

test('an unlocked row lists the focused gene first and follows it', () => {
  const r = chooserEntries({ ...base, recents: ['A', 'B'] });
  assert.deepEqual(kinds(r), ['focus:Cd3e', 'recent:A', 'recent:B']);
  assert.equal(r.chosenKind, 'focus');
  assert.equal(r.chosen, 'Cd3e');
  assert.equal(r.entries[0].text, 'Focused gene Cd3e');
});

test('a locked row lists the focus, then the locked gene, then the recent picks; the locked one is chosen', () => {
  const r = chooserEntries({ ...base, kept: 'Gata1', locked: true, recents: ['Gata1', 'Pu1'] });
  assert.deepEqual(kinds(r), ['focus:Cd3e', 'kept:Gata1', 'recent:Pu1']);
  assert.equal(r.chosenKind, 'kept');
  assert.equal(r.chosen, 'Gata1');
  assert.equal(r.entries[1].text, 'Locked gene Gata1');
});

test('a gene locked while it is also the focus is listed twice, so "Focused" is still a way back to following', () => {
  const r = chooserEntries({ ...base, kept: 'Cd3e', locked: true });
  assert.deepEqual(kinds(r), ['focus:Cd3e', 'kept:Cd3e']);
  assert.equal(r.chosenKind, 'kept');
});

test('a recent pick is not listed again as the focus, and at most five are listed', () => {
  const r = chooserEntries({ ...base, recents: ['Cd3e', 'a', 'b', 'c', 'd', 'e', 'f'] });
  assert.deepEqual(kinds(r), ['focus:Cd3e', 'recent:a', 'recent:b', 'recent:c', 'recent:d', 'recent:e']);
});

test('a row with no focus and nothing kept lists nothing to choose', () => {
  const r = chooserEntries({ ...base, focused: '' });
  assert.deepEqual(r.entries, []);
  assert.equal(r.chosenKind, '');
});

test('a set condition never follows: it keeps its gene, and a gene that is the focus is the focused entry', () => {
  const cond = { ...base, follow: false };
  assert.deepEqual(kinds(chooserEntries({ ...cond, kept: 'Gata1' })), ['focus:Cd3e', 'kept:Gata1']);
  assert.equal(chooserEntries({ ...cond, kept: 'Gata1' }).chosenKind, 'kept');
  const same = chooserEntries({ ...cond, kept: 'Cd3e' });
  assert.deepEqual(kinds(same), ['focus:Cd3e']);
  assert.equal(same.chosen, 'Cd3e');
});

test('what a choice does to the lock: Focused follows, any other gene keeps, a set is no item', () => {
  assert.equal(lockOfKind('focus'), false);
  for (const kind of ['kept', 'recent', 'picked']) assert.equal(lockOfKind(kind), true, kind);
  assert.equal(lockOfKind(''), undefined);
  assert.equal(lockOfKind(undefined), undefined);
});

test('the last picks are newest first, without a repeat, at most five', () => {
  let list = [];
  for (const g of ['a', 'b', 'c', 'd', 'e', 'f']) list = pushRecent(list, g);
  assert.deepEqual(list, ['f', 'e', 'd', 'c', 'b']);
  assert.equal(list.length, 5);
  assert.deepEqual(pushRecent(list, 'd'), ['d', 'f', 'e', 'c', 'b']);
  assert.deepEqual(pushRecent(list, ''), list);
});

const SETS = [
  { value: '\u0001none', text: 'No signatures', disabled: true },
  { value: 'sig:1', text: 'B score', alt: 'signature one' },
  { value: 'tbl:2', text: 'Markers T cell' }
];

test('typing narrows the sets by name or by another name, and an empty query lists them all', () => {
  assert.deepEqual(localHits(SETS, 'score').map((h) => h.value), ['sig:1']);
  assert.deepEqual(localHits(SETS, 'ONE').map((h) => h.value), ['sig:1']);
  assert.deepEqual(localHits(SETS, '').map((h) => h.value), ['sig:1', 'tbl:2']);
  assert.deepEqual(localHits(SETS, 'zzz'), []);
  assert.equal(localHits(SETS, 'marker')[0].tag, 'set');
});

test('the drop-down lists the set hits first and keeps the server\'s flags', () => {
  const merged = mergeHits(localHits(SETS, 'b'), { matches: [{ name: 'Bcl2' }], truncated: true });
  assert.deepEqual(merged.matches.map((m) => m.name), ['B score', 'Bcl2']);
  assert.equal(merged.truncated, true);
  assert.deepEqual(mergeHits([], null).matches, []);
});

test('an answer to an older query never replaces the answer to the newer one', async () => {
  const asked = [];
  const model = new NameSearchModel((query) => new Promise((resolve) => {
    asked.push({ query, resolve: () => resolve({ matches: [{ name: `hit ${query}` }], truncated: false }) });
  }));
  const first = model.setQuery('GENE0');
  const second = model.setQuery('GENE01');
  asked[1].resolve();
  assert.equal(await second, true);
  asked[0].resolve();
  assert.equal(await first, false);
  assert.deepEqual(model.items.map((m) => m.name), ['hit GENE01']);
});

test('the chooser is installed in the one place every layer row passes, and the stopgap is gone', () => {
  const update = readFileSync(new URL('../../../static/js/panels/plot-utilities/panel-ui-update.js', import.meta.url), 'utf8');
  assert.match(update, /installChooser\(columnSelect/);
  const sets = readFileSync(new URL('../../../static/js/panels/cell-count/sets.js', import.meta.url), 'utf8');
  assert.doesNotMatch(sets, /set-gene-search|createSetGeneSearch/);
  assert.doesNotMatch(sets, /follow: false/, 'a set condition follows the focus like an axis (0.9.4)');
  for (const gone of ['panels/cell-count/set-gene-search.js', 'utils/vocabulary-set-gene.js']) {
    assert.equal(existsSync(new URL(`../../../static/js/${gone}`, import.meta.url)), false, gone);
  }
});

test('a row that follows the focus takes it as its column; a locked row, and a set condition, keep the column they hold', () => {
  const follower = { type: 'layer', key: 'X', column: 'Old', locked: false };
  assert.equal(heldItem(follower, { asSet: false, follow: true, focused: 'Cd3e' }), '');
  assert.equal(follower.column, 'Cd3e');
  const locked = { type: 'layer', key: 'X', column: 'Gata1', locked: true };
  assert.equal(heldItem(locked, { asSet: false, follow: true, focused: 'Cd3e' }), 'Gata1');
  assert.equal(locked.column, 'Gata1');
  const condition = { type: 'layer', key: 'X', column: 'Gata1' };
  assert.equal(heldItem(condition, { asSet: false, follow: false, focused: 'Cd3e' }), 'Gata1');
  assert.equal(heldItem({ type: 'layer', key: 'X' }, { asSet: true, follow: true, focused: 'Cd3e' }), '', 'a set holds no item');
});

test('what a pick stores: the Count Plot input keeps the lock with the source, and nothing else is added', async () => {
  const { inputFromSource } = await import('../../../static/js/panels/cell-count/input-source.js');
  const source = { type: 'layer', key: 'X', column: 'Gata1' };
  const following = { source: { type: 'layer', key: 'X', column: 'Cd3e' } };
  assert.deepEqual(inputFromSource(following, source, true), { source, locked: true });
  assert.deepEqual(inputFromSource({ source, locked: true }, source, false), { source }, 'the focused entry unlocks and keeps the rest');
  const held = { source, locked: true, binning: { method: 'equal' } };
  assert.equal(inputFromSource(held, source), held, 'no pick: the same input');
  assert.deepEqual(inputFromSource({ ...held, locked: undefined }, source, true).binning, { method: 'equal' }, 'a lock change keeps the levels and binning of the same source');
});

test('the lock belongs to the focused item: a named or no-longer-focused item has no usable lock', () => {
  assert.equal(lockUsable({ locked: false, column: 'A' }, 'A'), true, 'an unlocked row can lock');
  assert.equal(lockUsable({ locked: false, column: 'A' }, ''), true);
  assert.equal(lockUsable({ locked: true, column: 'A' }, 'A'), true, 'locked while still the focus: it can unlock');
  assert.equal(lockUsable({ locked: true, column: 'A' }, 'B'), false, 'the focus moved on: it is just that gene now');
  assert.equal(lockUsable({ locked: true, column: 'A' }, ''), false);
  const history = {};
  markNamed(history, 'A');
  assert.equal(lockUsable({ locked: true, column: 'A', history }, 'A'), false, 'picked by name, even when it is the focus');
  markNamed(history, '');
  assert.equal(lockUsable({ locked: true, column: 'A', history }, 'A'), true);
});
