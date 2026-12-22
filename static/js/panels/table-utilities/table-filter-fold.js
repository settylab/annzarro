/**
 * The condition builder folds to its title line: "Advanced search (2)" and what the conditions say. Its title is the button;
 * `settings.filterFolded` is kept with the panel (no Undo step).
 */

const SIGNS = { '<=': '\u2264', '>=': '\u2265', '!=': '\u2260' };
const WORDS = { null: 'is empty', '!null': 'is not empty', '!between': 'not between', '!contains': 'does not contain',
    starts: 'starts with', '!starts': 'does not start with', ends: 'ends with', '!ends': 'does not end with' };

/** The conditions in a line: "pct_mito ≤ 5 and (cluster = A or cluster = B)". A condition not yet written is left out. */
function filterSummary(details) {
    if (!details || !Array.isArray(details.criteria)) return '';
    const join = details.logic === 'OR' ? ' or ' : ' and ';
    return details.criteria.map((node) => {
        if (node.criteria) {
            const inner = filterSummary(node);
            return inner && `(${inner})`;
        }
        if (!node.data || !node.condition) return '';
        const value = (node.value || []).join(node.condition.includes('between') ? ' and ' : ', ');
        return [node.data, SIGNS[node.condition] || WORDS[node.condition] || node.condition, value].filter(Boolean).join(' ');
    }).filter(Boolean).join(join);
}

/**
 * @param {HTMLElement} container - the table's DataTable wrapper
 * @param {Object} dataTable
 * @param {Object} settings - the panel's
 * @returns {function(): void} stops it
 */
export function bindFilterFold(container, dataTable, settings) {
    const paint = () => {
        const box = container.querySelector('.dtsb-searchBuilder');
        const title = box && box.querySelector('.dtsb-title');
        if (!title) return;
        const folded = !!settings.filterFolded;
        box.classList.toggle('az-filter-folded', folded);
        if (title.getAttribute('role') !== 'button') Object.assign(title, { role: 'button', tabIndex: 0, title: 'Fold or unfold the conditions' });
        title.setAttribute('aria-expanded', String(!folded));
        let line = title.parentElement.querySelector('.az-filter-summary');
        if (!line) {
            line = document.createElement('span');
            line.className = 'az-filter-summary';
            title.after(line);
        }
        const text = folded && dataTable.searchBuilder ? filterSummary(dataTable.searchBuilder.getDetails()) : '';
        if (line.textContent !== text) line.textContent = line.title = text;
    };
    const press = (e) => {
        if (!e.target.closest?.('.dtsb-title') || (e.type === 'keydown' && e.key !== 'Enter' && e.key !== ' ')) return;
        e.preventDefault();
        settings.filterFolded = !settings.filterFolded;
        paint();
    };
    container.addEventListener('click', press);
    container.addEventListener('keydown', press);
    // the builder redraws its title and conditions on its own
    const observer = new MutationObserver(paint);
    observer.observe(container.querySelector('.dtsb-searchBuilder')?.parentElement || container, { childList: true, subtree: true });
    paint();
    return () => {
        observer.disconnect();
        container.removeEventListener('click', press);
        container.removeEventListener('keydown', press);
    };
}
