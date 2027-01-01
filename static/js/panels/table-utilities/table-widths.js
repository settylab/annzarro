/**
 * One width per column of a table, set once when its values are in and kept over paging, sorting and filtering.
 *
 * DataTables' own widths (autoWidth) are off: they render every row of every column to find the longest. Here the longest is read
 * from the values (a category's labels, a number column's ends, a sample of names) and measured on a canvas, once per column.
 * The header's `.az-strut` gives the column that width, a rule on the cells of a text column caps them there (the rest is cut with
 * an ellipsis, whole in the title). A column with no values yet has its header's width. The header and the rows stay in step because DataTables
 * sets the header cells to the body's at every draw and `columns.adjust()`.
 */
import { RemoteNames } from '../../utils/remote-names.js';
import { displayNumber } from './table-columns.js';

/** The widest a column is made for its values, in px. */
const CEILING = 480;
/** How many rows, spread over the table, stand for those that are not read one by one. */
const SAMPLE = 200;

const spread = (length) => Array.from({ length: Math.min(length, SAMPLE) }, (_, i) => Math.floor(i * length / Math.min(length, SAMPLE)));

/** The texts that can be a column's widest, from a table-columns.js reader. */
export function widestTexts(reader) {
    if (reader.codes) {
        const labels = [...reader.categories].map(String).sort((a, b) => b.length - a.length).slice(0, 5);
        return [...labels, reader.missing || 'no value'];
    }
    const values = reader.vec;
    let low = 0, high = 0, whole = true, small = false;
    for (let i = 0; i < values.length; i++) {
        const v = values[i];
        if (v < low) low = v; else if (v > high) high = v;
        if (v !== 0 && Math.abs(v) < 5e-5) small = true;
    }
    const some = spread(values.length).map((i) => values[i]).filter((v) => v === v);
    for (const v of some) if (!Number.isInteger(v)) whole = false;
    // any row may have all four decimals: the ends with them
    const ends = [low, high].map((v) => (whole ? String(Math.trunc(v)) : `${v < 0 ? '-' : ''}${Math.trunc(Math.abs(v))}.0000`));
    return [...ends, ...(small ? ['-0.0000012'] : []), ...some.map(displayNumber), 'no value'];      // the longest a small one is
}

/**
 * @param {Object} dataTable - DataTables API instance
 * @param {HTMLElement} container - the table's box; emptied when the table is built again, which takes the rules with it
 */
export function createWidths(dataTable, container) {
    const style = container.appendChild(document.createElement('style'));
    const pen = document.createElement('canvas').getContext('2d');
    const done = new Set();
    const measure = (texts, font) => {
        pen.font = font;
        return Math.ceil(texts.reduce((most, text) => Math.max(most, pen.measureText(text).width), 0)) + 1;
    };
    const fontOf = (el) => { const s = getComputedStyle(el); return `${s.fontWeight} ${s.fontSize} ${s.fontFamily}`; };

    // a text that is cut is whole in the title: looked at when the pointer comes, so no row is measured for it
    const title = (e) => {
        const td = e.target.closest && e.target.closest('.dataTables_scrollBody td');
        if (!td) return;
        if (td.scrollWidth > td.clientWidth) td.title = td.textContent;
        else td.removeAttribute('title');
    };
    container.addEventListener('mouseover', title);
    dataTable.one('destroy.dt', () => container.removeEventListener('mouseover', title));

    /**
     * Column `index`, whose widest text is one of `texts()`: asked once.
     * `kind` 'text': cut at the width. 'number': never cut. 'name': `texts()` is a sample of `{list, longest}`, the longest by
     * length over the rows; the width is stretched to that length with a wide letter to spare (letters differ), and only a
     * name past the ceiling is cut.
     */
    return function setWidth(index, texts, kind) {
        if (index < 0 || done.has(index)) return false;
        const th = dataTable.column(index).header();
        const td = container.querySelector(`.dataTables_scrollBody tbody td:nth-child(${index + 1})`);
        if (!th || !td) return false;
        const { list, longest } = kind === 'name' ? texts() : { list: texts() };
        if (!list.length) return false;
        done.add(index);
        // the cells are capped at exactly what the column takes anyway, so no row on a page can widen it: the values' width,
        // or the header's where that is more
        const range = document.createRange();
        range.selectNodeContents(th);
        // a name is a span with a weight and a padding of its own
        const inner = td.querySelector('.entity-index-value');
        const own = inner ? getComputedStyle(inner) : null;
        const around = own ? parseFloat(own.paddingLeft) + parseFloat(own.paddingRight) : 0;
        let wide = measure(list, fontOf(inner || td));
        if (longest) {
            const widest = list.reduce((a, b) => (pen.measureText(b).width > pen.measureText(a).width ? b : a));
            wide = Math.ceil(wide * Math.max(1, longest / widest.length) + pen.measureText('W').width);
        }
        const width = Math.max(Math.min(CEILING, wide + Math.ceil(around)), Math.ceil(range.getBoundingClientRect().width));
        const strut = th.appendChild(document.createElement('i'));
        strut.className = 'az-strut';
        strut.style.width = `${width}px`;
        if (kind !== 'number') style.textContent += `#${CSS.escape(container.id)} .dataTables_scrollBody tbody td:nth-child(${index + 1}):not(.dataTables_empty) { max-width: ${kind === 'name' ? Math.max(width, CEILING) : width}px; }\n`;
        return true;
    };
}

/** The first column's names: a sample of the rows' own and their longest when they are here, else those on the page. */
export function nameTexts(dataTable) {
    const rows = dataTable.settings()[0].aoData;
    const own = spread(rows.length).map((i) => rows[i]._aData._index).filter((name) => typeof name === 'string' && !RemoteNames.isToken(name));
    const list = own.length ? own
        : [...dataTable.table().body().querySelectorAll('.entity-index-value[data-entity]')].map((el) => el.dataset.entity).filter(Boolean);
    let longest = 0;
    if (own.length) {
        for (const row of rows) if (row._aData._index.length > longest) longest = row._aData._index.length;
    } else for (const name of list) if (name.length > longest) longest = name.length;
    return { list, longest };
}
