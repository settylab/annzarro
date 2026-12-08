// The F1 help (app/shortcut-help.js): every key has words, and the paste row says what the rules in force accept.
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.fetch = async () => ({ ok: false, statusText: 'offline in test' });
const { Config } = await import('../../../static/js/config.js');
const { shortcutRows, undescribed, pasteLines, copiedText, OTHER_KEYS } = await import('../../../static/js/app/shortcut-help.js');
const { pasteSettings, matchRules, DEFAULT_RULES } = await import('../../../static/js/utils/paste-focus.js');

test('every key of the config has words in the help, so a new shortcut without an entry fails here', () => {
    assert.deepEqual(undescribed(Config.KEYBOARD_SHORTCUTS), []);
    assert.ok(Config.KEYBOARD_SHORTCUTS.COPY_PLOT, 'Ctrl/Cmd+C is listed');
});

test('the rows: the config keys on both platforms, the keys outside the config, and no Refresh in a browser', () => {
    const win = shortcutRows({ shortcuts: Config.KEYBOARD_SHORTCUTS, mac: false, desktop: false });
    const mac = shortcutRows({ shortcuts: Config.KEYBOARD_SHORTCUTS, mac: true, desktop: false });
    const by = (rows, name) => rows.find((r) => r.name === name);
    assert.deepEqual(by(win, 'COPY_PLOT').keys, ['Ctrl+C']);
    assert.deepEqual(by(mac, 'COPY_PLOT').keys, ['\u2318C']);
    assert.deepEqual(by(mac, 'paste').keys, ['\u2318V']);
    assert.ok(by(win, 'UNDO_VIEW') && by(win, 'REDO_VIEW') && by(win, 'COPY_HOVER') && by(win, 'move') && by(win, 'steps'));
    assert.equal(by(win, 'REFRESH_DATASETS'), undefined);
    assert.ok(by(shortcutRows({ shortcuts: Config.KEYBOARD_SHORTCUTS, mac: false, desktop: true }), 'REFRESH_DATASETS'));
    assert.equal(win.length, Object.keys(Config.KEYBOARD_SHORTCUTS).length - 2 + OTHER_KEYS.length, 'one row per key; BROWSER_COMPATIBLE and the desktop-only Refresh left out');
    assert.match(by(win, 'COPY_PLOT').action, /selected text is copied as usual/);
});

const get = (values) => (key, fallback) => (key in values ? values[key] : fallback);

test('with the standard rule the line names it, says it is the standard one, and says what C copies against the same matcher', () => {
    const settings = pasteSettings(get({}));
    const lines = pasteLines(settings);
    assert.match(lines[0].text, /^Currently matches: a cell name, else a gene symbol or Ensembl ID/);
    assert.ok(lines.some((l) => /standard rule/.test(l.text)));
    const compat = lines.find((l) => l.ok !== undefined);
    // C writes the hover label: several lines. The standard rule takes one word, so this says so, and says why pasting from C still works
    assert.equal(matchRules(copiedText('AAAC-1'), settings.rules), null);
    assert.equal(compat.ok, false);
    assert.match(compat.text, /not matched by these rules/);
    assert.match(compat.text, /it carries the cell/);
});

test('a rule that reads the first line of C\'s text says C is accepted', () => {
    const rules = [{ pattern: '^(?<cell>\\S+)\\n', dataset_match: 'prefix', enabled: true }];
    const compat = pasteLines(pasteSettings(get({ 'ui.paste_focus.rules': rules }))).find((l) => l.ok !== undefined);
    assert.equal(compat.ok, true);
    assert.equal(compat.text, 'C copies a text these rules accept.');
    assert.equal(copiedText('c1'), 'c1\nx: 1.234\ny: -0.567');
});

test('custom rules are shown short with the whole pattern on hover; more than two give "and N more"; off and none are said', () => {
    const long = 'A'.repeat(80);
    const rules = [1, 2, 3, 4].map((n) => ({ pattern: `^(?<cell>${long}${n})$`, dataset_match: 'exact', enabled: true }));
    const lines = pasteLines(pasteSettings(get({ 'ui.paste_focus.rules': rules })));
    assert.match(lines[0].text, /pattern \^\(\?<cell>A+\u2026; or pattern/);
    assert.ok(lines[0].title.includes(long + '1') && lines[0].title.includes('exact'), 'the whole pattern is the hover');
    assert.equal(lines[1].text, 'and 2 more');
    assert.ok(lines[1].title.includes(long + '4'));
    assert.ok(lines.some((l) => /Set by this server/.test(l.text)), 'not the standard rule: set by the server');
    assert.match(pasteLines(pasteSettings(get({ 'ui.paste_focus.enabled': false })))[0].text, /switched off/);
    assert.match(pasteLines({ enabled: true, rules: [{ pattern: '(', enabled: true }] })[0].text, /no working rule/);
    assert.deepEqual(DEFAULT_RULES.length, 1);
});
