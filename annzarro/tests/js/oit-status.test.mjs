/**
 * What a 3D plot says when its transparency is blended in draw order (static/js/utils/oit-status.js).
 *
 * Run:  node --test annzarro/tests/js/oit-status.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { oitTag } from '../../../static/js/utils/oit-status.js';

const legacy = (reason) => ({ mode: 'legacy', tier: 4, reason });

test('no tag when nothing is translucent, when depth blending runs, or when there is no status', () => {
  assert.equal(oitTag(null), null);
  assert.equal(oitTag(undefined), null);
  assert.equal(oitTag({ mode: 'none', reason: 'no-transparent' }), null);
  assert.equal(oitTag({ mode: 'oit', tier: 1, reason: null }), null);
  assert.equal(oitTag({ mode: 'oit', tier: 2, reason: 'f16-anchor' }), null);
});

test('legacy because of a choice or a scene without a blendable object is not a browser fallback', () => {
  assert.equal(oitTag(legacy('off')), null);
  assert.equal(oitTag(legacy('no-oit-objects')), null);
});

test('missing float render targets: one short line in US spelling, with the reason', () => {
  const tag = oitTag(legacy('no-float-target'));
  assert.equal(tag.text, 'Transparency in draw order');
  assert.equal(tag.title, 'Transparency drawn in draw order: this browser lacks float render targets');
  assert.ok(tag.pop.text.startsWith(tag.title + '.'));
  assert.equal(tag.severity, 'notice');
});

test('every probe reason of the bundle has its own wording; an unknown one still gets a tag', () => {
  const reasons = ['no-float-target', 'no-float-blend', 'alloc-failed', 'no-highp-fragment', 'few-texture-units', 'webgl2-context', 'probe-failed'];
  const titles = reasons.map(r => oitTag(legacy(r)).title);
  assert.equal(new Set(titles).size, reasons.length);
  const other = oitTag(legacy('something-new'));
  assert.ok(other && other.title.startsWith('Transparency drawn in draw order: '));
  assert.ok(!titles.some(t => /colour|behaviour|grey/.test(t)), 'US spelling');
});
