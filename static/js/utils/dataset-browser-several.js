/**
 * The dataset browser's mode `several`: the user ticks datasets and gives all of them at once. Nothing is opened, and the open dataset and
 * view stay as they are. dataset-browser.js draws the rows; what is ticked, what may be, and the bar below the table are here.
 *
 * @typedef {Object} Several - what the caller asks for
 * @property {string} title - the dialog's title
 * @property {string} [note] - what giving them means, said above the table: the dialog is the one question the user is asked
 * @property {string[]} [given] - datasets that are chosen already; ticked, and not to be cleared here
 * @property {string} [givenWords] - what their badge says ("has it already")
 * @property {number} max - how many there may be with the given ones. The server counts again
 * @property {(n: number) => string} action - what the button says for `n` datasets
 * @property {(paths: string[]) => Promise<null|{refused?: string[], message: string}>} accept - takes the choice: null closes the dialog, an
 *     answer keeps it open; `refused` are no longer ticked, so that the next press goes on without them
 */

/** Datasets are told apart by their path; one given by its path below the data directory is the row with that `rel_path`. */
const same = (path, row) => path === row.path || (!!row.rel_path && path.replace(/^\.\//, '') === row.rel_path);

export function createTicks({ given = [], max }) {
    const chosen = new Set();
    const refused = new Set();
    const fixed = (row) => given.some((path) => same(path, row));
    const full = () => given.length + chosen.size >= max;
    return {
        fixed,
        full,
        has: (row) => chosen.has(row.path) || fixed(row),
        refused: (row) => refused.has(row.path),
        /** Whether a click on the row changes something. */
        may: (row) => row.kind !== 'folder' && !row.error && !fixed(row) && (chosen.has(row.path) || !full()),
        toggle(row) {
            if (!this.may(row)) return false;
            if (!chosen.delete(row.path)) { chosen.add(row.path); refused.delete(row.path); }
            return true;
        },
        /** The server refused these: they are kept in the list, and no longer ticked. */
        refuse(paths) {
            for (const path of paths) { chosen.delete(path); refused.add(path); }
        },
        paths: () => [...chosen],
        words: () => {
            const n = chosen.size;
            const count = n === 0 ? 'No dataset chosen' : n === 1 ? '1 dataset chosen' : `${n} datasets chosen`;
            return full() ? `${count}. ${max} is the most there can be.` : count;
        }
    };
}

/** The labels that more than one of the rows bears: those rows show their whole path. */
export function sharedNames(rows, nameOf) {
    const seen = new Map();
    for (const row of rows) if (row.kind !== 'folder') seen.set(nameOf(row), (seen.get(nameOf(row)) || 0) + 1);
    return new Set([...seen].filter(([, n]) => n > 1).map(([name]) => name));
}

function node(tag, className, text) {
    const made = document.createElement(tag);
    made.className = className;
    if (text) made.textContent = text;
    return made;
}

/**
 * The bar below the table: how many are chosen, what the server said, Cancel and the button that gives them.
 * @param {HTMLElement} footer - the dialog's footer; the bar is its last child while the mode lasts
 * @param {Object} o
 * @param {Several} o.several
 * @param {ReturnType<typeof createTicks>} o.ticks
 * @param {() => void} o.close
 * @param {() => void} o.repaint - draw the rows again
 * @returns {{paint: () => void, busy: () => boolean, remove: () => void}}
 */
export function createBar(footer, { several, ticks, close, repaint }) {
    const bar = node('div', 'dsb-several');
    const said = node('span', 'dsb-several-said');
    said.setAttribute('role', 'alert');
    const count = node('span', 'dsb-several-count');
    count.setAttribute('role', 'status');
    const cancel = node('button', 'btn btn-sm btn-outline-secondary', 'Cancel');
    const give = node('button', 'btn btn-sm btn-primary');
    cancel.type = give.type = 'button';
    cancel.id = 'dsb-several-cancel';
    give.id = 'dsb-several-give';
    bar.append(said, count, cancel, give);
    footer.appendChild(bar);
    let sending = false;
    const paint = () => {
        const n = ticks.paths().length;
        count.textContent = ticks.words();
        give.textContent = several.action(n);
        give.disabled = n === 0 || sending;
        give.setAttribute('aria-busy', String(sending));
    };
    cancel.addEventListener('click', close);
    give.addEventListener('click', async () => {
        if (sending) return;          // a second press of the same choice
        sending = true;
        said.textContent = '';
        paint();
        let answer;
        try { answer = await several.accept(ticks.paths()); } catch { answer = { message: 'That did not work. Try again.' }; }
        sending = false;
        if (!bar.isConnected) return;          // the dialog was closed meanwhile
        if (!answer) { close(); return; }
        ticks.refuse(answer.refused || []);
        said.textContent = answer.message;
        repaint();
    });
    paint();
    return { paint, busy: () => sending, remove: () => bar.remove() };
}
