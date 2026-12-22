/**
 * The words of the Load and Save dialogs for where a panel set lives (utils/set-places.js).
 *
 * Run:  node --test annzarro/tests/js/set-places.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

const P = await import('../../../static/js/utils/set-places.js');

const MODES = {
    desktop: { desktop: true, login: false },
    start: { desktop: false, login: false },
    login: { desktop: false, login: true },
    restricted: { desktop: false, login: true, restricted: true }
};

test('the server place is named and described by mode', () => {
    const rows = Object.fromEntries(Object.entries(MODES).map(([k, f]) => [k, P.placeTexts(f).server]));
    assert.deepEqual([rows.desktop.heading, rows.desktop.audience], ['On this computer', 'Only you']);
    assert.deepEqual([rows.start.heading, rows.start.audience], ['On this server', 'Anyone who can open this site']);
    assert.deepEqual([rows.login.heading, rows.login.audience], ['On this server', 'All users of this site']);
    assert.deepEqual([rows.restricted.heading, rows.restricted.audience], ['On this server', 'All users of this site who can open its dataset']);
    assert.equal(rows.desktop.icon, 'fa-desktop');
    assert.equal(rows.login.icon, 'fa-server');
});

test('annzarro start is never assumed single-user: it says "anyone who can open this site"', () => {
    assert.equal(P.placeTexts({}).server.audience, 'Anyone who can open this site');
});

test('the browser place says tab or browser by the storage setting', () => {
    const persistent = P.placeTexts({ persistent: true }).browser;
    const tab = P.placeTexts({ persistent: false }).browser;
    assert.deepEqual([persistent.heading, persistent.audience], ['In this browser only', 'Not shared; kept by this browser on this computer']);
    assert.deepEqual([tab.heading, tab.audience], ['In this tab only', 'Not shared; gone when this tab closes']);
});

test('dataset and file places', () => {
    const t = P.placeTexts({ datasetLabel: 'pbmc.zarr' });
    assert.deepEqual([t.dataset.heading, t.dataset.label, t.dataset.audience], ['In this dataset', 'pbmc.zarr', 'Everyone who opens this dataset']);
    assert.deepEqual([t.file.heading, t.file.audience], ['From a file or a link', 'Opens here; nothing is stored until you save it']);
});

test('counts and empty states', () => {
    assert.equal(P.countText(12), '(12)');
    assert.equal(P.countText(12, 3, true), '(3 of 12)');
    assert.equal(P.countText(12, 3, false), '(12)');
    assert.equal(P.countText(undefined), '');
    assert.equal(P.emptyText('dataset', { datasetOpen: false }), 'Open a dataset to see the panel sets stored in it.');
    assert.equal(P.emptyText('dataset', { canSaveHere: true }), 'No panel sets are stored in this dataset. Save panel set can store one here.');
    assert.equal(P.emptyText('dataset', { canSaveHere: false }), 'No panel sets are stored in this dataset.');
    assert.equal(P.emptyText('server'), 'No panel sets are saved here yet. Save panel set stores one here.');
    assert.equal(P.emptyText('browser'), 'No earlier session is kept in this browser.');
    assert.equal(P.emptyText('server', { searching: true }), 'No match here.');
    assert.equal(P.noMatchText('umap'), 'No panel set matches "umap".');
});

test('the Save sentences and primary labels by mode', () => {
    const by = (f, name = 'pbmc.zarr') => Object.fromEntries(P.saveDestinations(P.placeTexts(f), name).map(d => [d.key, d]));
    const desktop = by(MODES.desktop), start = by(MODES.start), login = by(MODES.login);
    assert.deepEqual(P.saveDestinations(P.placeTexts(MODES.login)).map(d => d.key), ['server', 'dataset', 'file']);
    assert.equal(desktop.server.label, 'On this computer');
    assert.equal(desktop.server.sentence, 'Kept on this computer. Only you see it.');
    assert.equal(desktop.server.primary, 'Save on this computer');
    assert.equal(start.server.sentence, 'Anyone who can open this site can load, change or delete it.');
    assert.equal(login.server.label, 'On this server');
    assert.equal(login.server.sentence, 'All users of this site can load it. Only you or an admin can change it.');
    assert.equal(login.server.primary, 'Save on this server');
    assert.equal(login.dataset.sentence, 'Everyone who opens pbmc.zarr sees it, here and wherever the file goes. This writes into the dataset file.');
    assert.equal(login.dataset.primary, 'Save in dataset');
    assert.equal(login.file.label, 'A file on this computer');
    assert.equal(login.file.sentence, 'A personal copy in your Downloads folder. Nobody else sees it unless you send it.');
    assert.equal(login.file.primary, 'Download file');
});

test('the chip row follows the destination', () => {
    const t = P.placeTexts(MODES.login), d = P.placeTexts(MODES.desktop);
    assert.equal(P.chipsHeading(t, 'server'), 'On this server:');
    assert.equal(P.chipsHeading(d, 'server'), 'On this computer:');
    assert.equal(P.chipsHeading(t, 'dataset'), 'In this dataset:');
    assert.equal(P.chipsHeading(t, 'file'), '');
});

test('the disabled dataset row says why', () => {
    assert.equal(P.datasetRowReason('policy_off'), 'Saving into datasets is turned off on this server.');
    assert.equal(P.datasetRowReason('style_only'), 'No panels are open, so there is nothing to store in the dataset.');
    assert.equal(P.datasetRowReason('read_only', 'This dataset is read-only for AnnZarro.'), 'This dataset is read-only for AnnZarro.');
    assert.equal(P.datasetRowReason('in_use'), null);
    assert.equal(P.datasetRowReason(null), null);
});

test('the notices after a save name place and audience once', () => {
    const login = P.placeTexts(MODES.login), start = P.placeTexts(MODES.start), desktop = P.placeTexts(MODES.desktop);
    assert.equal(P.savedNoticeFor('server', 'Overview', login), 'Saved "Overview" on this server. All users of this site can load it.');
    assert.equal(P.savedNoticeFor('server', 'Overview', start), 'Saved "Overview" on this server. Anyone who can open this site can load it.');
    assert.equal(P.savedNoticeFor('server', 'Overview', desktop), 'Saved "Overview" on this computer. Only you see it.');
    assert.equal(P.savedNoticeFor('dataset', 'Overview', login, 'pbmc.zarr'), 'Saved "Overview" in pbmc.zarr. Everyone who opens the dataset sees it.');
    assert.equal(P.savedNoticeFor('file', 'Overview.panelset.json', login), 'Downloaded "Overview.panelset.json". It is a personal copy.');
});

test('the autosave line is shown only with autosave on', () => {
    assert.equal(P.autosaveLine(true), 'Your current view is also kept automatically in this browser (Last session).');
    assert.equal(P.autosaveLine(false), '');
});

test('card texts name the place where an action stores or removes something', () => {
    const c = P.cardTexts(P.placeTexts(MODES.login));
    assert.equal(c.copyLabel, 'Copy to this server');
    assert.equal(c.copyTooltip, 'Copy to this server: save a copy here, where all users of this site can load it. The set in the dataset stays.');
    assert.equal(c.deleteServer, 'Delete from this server, for all users of this site.');
    assert.equal(c.deleteDataset, 'Delete from the dataset file, for everyone who opens it.');
    assert.equal(c.forget, 'Forget: remove it from this browser.');
    assert.equal(c.saveUpload, 'Save on this server: keep it here, where all users of this site can load it.');
    assert.equal(c.notStored, 'Not stored yet. Load opens it; Save on this server keeps it for all users of this site.');
    assert.equal(c.downloadTooltip, 'Download: a personal copy as a file.');
    const d = P.cardTexts(P.placeTexts(MODES.desktop));
    assert.equal(d.copyLabel, 'Copy to this computer');
    assert.equal(d.deleteServer, 'Delete from this computer.');
});

// ---- the card slots (utils/panelset-load.js slotsFor) ---------------------------------------------------------------

const { slotsFor, CARD_KINDS } = await import('../../../static/js/utils/panelset-load.js');

test('every card kind has the same five slots, in the same order', () => {
    const texts = P.cardTexts(P.placeTexts(MODES.login));
    for (const kind of CARD_KINDS) {
        const slots = slotsFor(kind, texts);
        assert.deepEqual(slots.map(s => s.slot), [1, 2, 3, 4, 5], kind);
        assert.equal(slots[0].action, 'load', kind);
        assert.equal(slots[2].action, 'add', kind);
        assert.equal(slots[2].icon, 'fa-folder-plus', kind);
    }
});

test('slot 2 is the pin, except on a set in the dataset, where Copy takes its place', () => {
    const login = P.cardTexts(P.placeTexts(MODES.login)), desktop = P.cardTexts(P.placeTexts(MODES.desktop));
    for (const kind of ['server', 'browser', 'upload']) {
        const s = slotsFor(kind, login)[1];
        assert.deepEqual([s.action, s.icon], ['current', 'fa-thumbtack'], kind);
    }
    const copy = slotsFor('dataset', login)[1];
    assert.deepEqual([copy.action, copy.icon, copy.label], ['copy', 'fa-copy', 'Copy to this server']);
    assert.equal(copy.tooltip, 'Copy to this server: save a copy here, where all users of this site can load it. The set in the dataset stays.');
    assert.equal(slotsFor('dataset', desktop)[1].label, 'Copy to this computer');
});

test('slot 4 is Download, and Save on an uploaded set that is not stored anywhere yet', () => {
    const t = P.cardTexts(P.placeTexts(MODES.login));
    for (const kind of ['server', 'dataset', 'browser']) {
        const s = slotsFor(kind, t)[3];
        assert.deepEqual([s.action, s.icon, s.tooltip], ['download', 'fa-download', 'Download: a personal copy as a file.'], kind);
    }
    const save = slotsFor('upload', t)[3];
    assert.deepEqual([save.action, save.icon], ['save', 'fa-floppy-disk']);
    assert.equal(save.tooltip, 'Save on this server: keep it here, where all users of this site can load it.');
});

test('slot 5 removes the set from its place, with a tooltip naming the place; an uploaded set has none', () => {
    const login = P.cardTexts(P.placeTexts(MODES.login)), desktop = P.cardTexts(P.placeTexts(MODES.desktop));
    const by = (kind, t = login) => slotsFor(kind, t)[4];
    assert.deepEqual([by('server').action, by('server').tooltip], ['delete', 'Delete from this server, for all users of this site.']);
    assert.equal(by('server', desktop).tooltip, 'Delete from this computer.');
    assert.deepEqual([by('dataset').action, by('dataset').tooltip], ['delete', 'Delete from the dataset file, for everyone who opens it.']);
    assert.deepEqual([by('browser').action, by('browser').tooltip], ['forget', 'Forget: remove it from this browser.']);
    assert.deepEqual([by('upload').action, by('upload').icon], [null, null]);
});
