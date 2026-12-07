/**
 * The shared Add menu (ui/add-menu.js) is a pop-over menu (ui/popover.js): the body-level layer, outside press, Escape, flipping and
 * the one-open-page-wide rule are the pop-over's, held by popover.test.mjs, and its behaviour in a panel (opening in front and whole,
 * one document listener while open and none after, the focus after an outside press) by browser/test_count_sets.py and
 * browser/test_add_menu_clipping.py. What is held here is that the menu does not go back to drawing itself inside the panel.
 *
 * Run:  node --test annzarro/tests/js/add-menu.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const source = readFileSync(new URL('../../../static/js/ui/add-menu.js', import.meta.url), 'utf8');
const css = readFileSync(new URL('../../../static/css/cell-grouping.css', import.meta.url), 'utf8');

test('the Add menu opens through the shared pop-over, as a menu, and keeps no document listener of its own', () => {
  assert.match(source, /import \{ createPopover \} from '\.\/popover\.js'/);
  assert.match(source, /menu: true/);
  assert.doesNotMatch(source, /addEventListener\('pointerdown'|document\.addEventListener/, 'the pop-over owns the outside press');
});

test('no style puts the menu back inside the panel: the surface is placed by the pop-over, not absolute', () => {
  assert.doesNotMatch(css, /\.cgrp-add-menu\s*\{[^}]*position:\s*absolute/);
});
