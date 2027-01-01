/**
 * Save panel set > "Save to": where the set goes, and who sees it there (design-091-panel-set-places.md section 4).
 *
 * One radio group, three destinations (this server or computer, this dataset, a file on this computer), each with the sentence
 * that says who can load the set there, and the primary button of the dialog named after the choice. The group is chosen
 * first and always visible. The dialog remembers nothing between openings: it opens on the server place. "In this dataset" is
 * shown only with a dataset open; where it cannot be used (saving into datasets off, a read-only file, a style alone) the row
 * is disabled and says why. What a choice then does (the file's lock, the question before a write, the download) belongs to
 * the code that owns it: this module only holds the choice and tells it changed.
 */
import { currentPlaceTexts } from './utils/place-facts.js';
import { saveDestinations, chipsHeading, autosaveLine } from './utils/set-places.js';
import { answerButton } from './ui/card-dialog.js';

const el = (id) => document.getElementById(id);
const KEYS = ['server', 'dataset', 'file'];

/** @returns {{open: function, current: function(): string, select: function(string), onChange: function(function): function,
 *             note: function(string, string), askOverwrite: function(Object|null, string), asked: function(): Object|null, setDatasetRow: function(Object), words: function(): Object}} */
export function createSaveDestination() {
    const listeners = new Set();
    let chosen = 'server';
    let datasetName = '';
    let question = null;            // {version}: the button says Overwrite, for that very set as it stood
    const answer = answerButton(el('btn-confirm-session'));
    let datasetShown = { visible: false, disabled: false, reason: '' };

    const row = (key) => document.querySelector(`#save-destinations [data-dest="${key}"]`);
    const radio = (key) => el(`save-dest-${key}`);
    const words = () => Object.fromEntries(saveDestinations(currentPlaceTexts(), datasetName).map(d => [d.key, d]));

    function draw() {
        const w = words();
        for (const key of KEYS) {
            row(key).querySelector('.save-dest-label').textContent = w[key].label;
            const sentence = row(key).querySelector('.save-dest-sentence');
            // a row that cannot be used says why in the place of its sentence
            const why = key === 'dataset' && datasetShown.disabled ? datasetShown.reason : '';
            sentence.textContent = why || w[key].sentence;
            sentence.classList.toggle('text-warning-emphasis', !!why && !datasetShown.plain);      // plain: nothing is wrong
        }
        row('dataset').hidden = !datasetShown.visible;
        radio('dataset').disabled = datasetShown.disabled;
        radio('dataset').title = datasetShown.disabled ? datasetShown.reason : '';
        const heading = el('server-chips-heading');
        if (heading) heading.textContent = chipsHeading(currentPlaceTexts(), 'server');
        el('btn-confirm-session').textContent = question ? 'Overwrite' : w[chosen].primary;
    }

    /** The line under the name box; empty hides it. */
    function note(text, tone = '') {
        const line = el('session-save-note');
        line.hidden = !text;
        line.className = `small mt-2 text-${tone}`;
        line.textContent = text;
    }

    /** The server found a set of that name (`taken`): the button becomes Overwrite. Null takes the question back, as do another name and another place. */
    function askOverwrite(taken, text = '') {
        question = taken ? { version: taken.version } : null;
        answer.ask(!!taken);
        note(text, 'warning-emphasis');
        draw();
    }
    const takeBack = () => { if (question) askOverwrite(null); };
    el('session-name').addEventListener('input', takeBack);

    function select(key, { silent = false } = {}) {
        if (!KEYS.includes(key) || (key === 'dataset' && (!datasetShown.visible || datasetShown.disabled))) key = 'server';
        chosen = key;
        radio(key).checked = true;
        takeBack();
        draw();
        // one chip row: the sets of the chosen place; a file has none
        el('existing-sessions').dataset.hiddenByDestination = String(key !== 'server');
        el('dataset-existing-sessions').dataset.hiddenByDestination = String(key !== 'dataset');
        if (!silent) for (const fn of [...listeners]) fn(key);
    }

    for (const key of KEYS) radio(key).addEventListener('change', () => { if (radio(key).checked) select(key); });

    return {
        /** Start a dialog: the server place chosen, the line about the autosave, no dataset row until `setDatasetRow`. */
        open({ datasetLabel = '', autosaveOn = false } = {}) {
            datasetName = datasetLabel;
            datasetShown = { visible: false, disabled: false, reason: '' };
            const line = el('save-autosave-line');
            line.textContent = autosaveLine(autosaveOn);
            line.hidden = !autosaveOn;
            askOverwrite(null);
            select('server', { silent: true });
        },
        current: () => chosen,
        select,
        /** `fn(key)` after the choice changed; returns the function that stops it. */
        onChange(fn) { listeners.add(fn); return () => listeners.delete(fn); },
        note,
        askOverwrite,
        /** The question that stands: `{version, counts}` or null. */
        asked: () => question && { ...question, counts: answer.counts() },
        /** The "In this dataset" row: `{visible, disabled, reason}`. A chosen row that turns unusable falls back to the server. */
        setDatasetRow(next) {
            datasetShown = { visible: false, disabled: false, reason: '', ...next };
            if (chosen === 'dataset' && (!datasetShown.visible || datasetShown.disabled)) select('server');
            else draw();
        },
        words
    };
}
