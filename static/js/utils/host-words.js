/**
 * The words that differ between the web and the desktop app (design-091-desktop-words.md): one table (`host-words.json`, also read by
 * annzarro/server/host_words.py) and one reader of the page's `<html data-desktop>` flag, which the Electron preload sets. The desktop app
 * never says "server", "host", "upload" or "remote" about itself, so nobody concludes that data leaves the computer; the web wording is
 * what it always was. A string that differs by a noun reads `hw.key` here; one that differs by more than a noun is a whole sentence in the
 * table. No file writes `desktop ? ... : ...` for prose any more.
 */
import TABLE from './host-words.json' with { type: 'json' };

/**
 * The one reader of the desktop flag. Pure of everything but the page: false without a document (Node tests), and the real answer
 * wherever there is one.
 * @param {Document|undefined} [doc]
 * @returns {boolean}
 */
export function isDesktop(doc = typeof document === 'undefined' ? undefined : document) {
    const root = doc && doc.documentElement;
    return !!root && typeof root.hasAttribute === 'function' && root.hasAttribute('data-desktop');
}

/**
 * The words of one host, by key. Pure: `placeTexts` and the tests pass the flag they mean.
 * @param {boolean} desktop
 * @returns {Readonly<Record<string, string>>}
 */
export function wordsFor(desktop) {
    return desktop ? TABLE.desktop : TABLE.web;
}

/** The record of this page, taken once when the module loads (the flag is set before any script runs). */
export const hw = wordsFor(isDesktop());

/** Both records, for the tests that hold every key of the two. */
// export-unused-ok: the Node test (host-words.test.mjs) holds the table
export const HOST_WORDS = TABLE;

/**
 * Put the page's words into the static markup the server sends: an element with `data-hw="key"` gets `hw[key]` as its text, so a heading
 * that is in index.html before any script runs reads right as soon as this runs.
 * @param {ParentNode} [root]
 */
export function applyHostWords(root = document) {
    for (const node of root.querySelectorAll('[data-hw]')) {
        const text = hw[node.getAttribute('data-hw')];
        if (typeof text === 'string') node.textContent = text;
    }
    // A tooltip the same way: `data-hw-title="key"` sets the title. The server renders the words of ITS host, the page of the flag it holds.
    for (const node of root.querySelectorAll('[data-hw-title]')) {
        const text = hw[node.getAttribute('data-hw-title')];
        if (typeof text === 'string') node.setAttribute('title', text);
    }
}
