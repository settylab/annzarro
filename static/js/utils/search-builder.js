/**
 * Table filters (DataTables SearchBuilder) that mean what they say.
 *
 * Two silent wrong results, both reported from the Fig 4/5 walkthrough:
 *
 * 1. A boolean column filtered "Equals Yes" kept 0 rows. Cells showed
 *    Yes/No, but filtering and type detection saw raw booleans: the saved
 *    condition was {type: 'num', value: ['true']}, and a number condition on
 *    'true' matches nothing. Boolean columns now present 'Yes'/'No' to every
 *    consumer except sorting and are declared string columns; conditions
 *    saved the old way are translated when they are restored.
 *
 * 2. A saved filter with a top-level OR came back as AND: only `criteria`
 *    was handed to SearchBuilder's preDefined, not `logic`.
 */
import { CHOOSE_AGAIN, escapeHtml, htmlToText } from './escape-html.js';
import { VOCABULARY } from './vocabulary.js';

/** What a table cell shows where its row has no value: the vocabulary's word, muted. The one place, so every column says it alike. */
export const NO_VALUE_CELL = `<span class="text-muted">${VOCABULARY.word.noValue}</span>`;

/** True if every present value is a boolean (and at least one is). */
export function isBooleanColumn(values) {
    let seen = false;
    for (const v of values) {
        if (v === null || v === undefined) continue;
        if (typeof v !== 'boolean') return false;
        seen = true;
    }
    return seen;
}

/**
 * DataTables render function for a boolean column: 'Yes'/'No' for display,
 * filtering and type detection, 1/0 for sorting.
 */
export function renderBoolean(data, type) {
    if (data === null || data === undefined) {
        return type === 'display' ? NO_VALUE_CELL : '';
    }
    if (type === 'sort') return data ? 1 : 0;
    return data ? 'Yes' : 'No';
}

const TRUTHY = new Set(['true', '1', 'yes']);
const FALSY = new Set(['false', '0', 'no']);

function _translate(node, booleanKeys) {
    if (!node || typeof node !== 'object') return node;
    if (Array.isArray(node.criteria)) {
        return { ...node, criteria: node.criteria.map(c => _translate(c, booleanKeys)) };
    }
    if (!booleanKeys.has(node.origData)) return node;
    const value = (Array.isArray(node.value) ? node.value : []).map(v => {
        const s = String(v).trim().toLowerCase();
        if (TRUTHY.has(s)) return 'Yes';
        if (FALSY.has(s)) return 'No';
        return v;
    });
    // number conditions have string counterparts for equality; others pass
    const condition = { '=': '=', '!=': '!=', 'null': 'null', '!null': '!null' }[node.condition] || node.condition;
    return { ...node, type: 'string', condition, value };
}

/**
 * What "Equals" or "Not" with the N/A entry of a value list asks: "Empty" or "Not Empty". N/A is no value to compare with: it
 * stands for the cells without one. A typed box holds '' while it is not filled in, so its types (typed values, dates) are not meant.
 * @param {{condition?: string, value?: Array, type?: string}} node  a condition (getDetails)
 * @returns {'null'|'!null'|null}  the condition's name in SearchBuilder, or null for any other condition
 */
export function emptyEntryCondition(node) {
    if (!Array.isArray(node?.value) || node.value.length !== 1 || node.value[0] !== '' || /^(az-|date)/.test(node.type || '')) return null;
    return { '=': 'null', '!=': '!null' }[node.condition] || null;
}

/** The builder's conditions, an "Equals" or "Not" with a blank box (typed values, dates) without a value: a list would take the '' for its N/A. */
export function blankAsNone(node) {
    if (Array.isArray(node?.criteria)) return { ...node, criteria: node.criteria.map(blankAsNone) };
    const blank = /^!?=$/.test(node?.condition) && /^(az-|date)/.test(node.type || '') && node.value?.length === 1 && node.value[0] === '';
    return blank ? { ...node, value: [] } : node;
}

/** A saved filter with its N/A conditions as "Empty" and "Not Empty", which need no N/A in the list they open on. */
function _emptyByName(node) {
    if (Array.isArray(node?.criteria)) return { ...node, criteria: node.criteria.map(_emptyByName) };
    const condition = emptyEntryCondition(node);
    return condition ? { ...node, condition, value: [] } : node;
}

/**
 * The preDefined object to hand SearchBuilder for a saved configuration.
 * @param {{criteria?: Array, logic?: string}|undefined} saved
 * @param {Set<string>|string[]} [booleanKeys] - data keys of boolean columns
 * @returns {{criteria: Array, logic: string}}
 */
export function searchBuilderPreDefined(saved, booleanKeys = []) {
    const keys = booleanKeys instanceof Set ? booleanKeys : new Set(booleanKeys);
    const criteria = Array.isArray(saved?.criteria) ? saved.criteria : [];
    return {
        criteria: (keys.size ? criteria.map(c => _translate(c, keys)) : criteria).map(_emptyByName),
        logic: saved?.logic === 'OR' ? 'OR' : 'AND'
    };
}

/**
 * SearchBuilder type of a column with too many distinct values to list: its
 * "Equals" and "Not" take typed text instead of a dropdown of every value.
 * The dropdown of a one-per-cell column (a barcode, the Cell ID) held one
 * option per row (utils/categories.js VALUE_LIST_MAX).
 */
export const TEXT_ONLY_TYPE = 'az-text';

/** True when `values` holds more than `max` distinct values (stops counting there). */
export function moreDistinctThan(values, max) {
    const seen = new Set();
    for (let i = 0; i < values.length; i++) {
        seen.add(values[i]);
        if (seen.size > max) return true;
    }
    return false;
}

/**
 * SearchBuilder type of a NUMERIC column with too many distinct values to
 * list: the number conditions (Greater Than, Between, ...), with "Equals" and
 * "Not" on a text box. Numeric columns used to get TEXT_ONLY_TYPE too, which
 * offered only string conditions on a gene table's float columns (v0.4.1
 * report: a focused-cell layer row in the bm_aging gene table, 16,285 rows).
 */
export const TEXT_ONLY_NUM_TYPE = 'az-num';

/** True if every present value is a number (and at least one is). */
export function isNumericColumn(values) {
    let seen = false;
    for (let i = 0; i < values.length; i++) {
        const v = values[i];
        if (v === null || v === undefined) continue;
        if (typeof v !== 'number') return false;
        seen = true;
    }
    return seen;
}

/** `base` with "Equals" and "Not" taking a typed value instead of a list. */
function typedEquals(base, Criteria) {
    const typed = (c) => ({ ...c, init: Criteria.initInput, inputValue: Criteria.inputValueInput,
                            isInputValid: Criteria.isInputValidInput });
    return { ...base, '=': typed(base['=']), '!=': typed(base['!=']) };
}

/**
 * The SearchBuilder conditions of TEXT_ONLY_TYPE: the string conditions, with
 * "Equals" and "Not" on a text box.
 * @param {Object} Criteria  $.fn.dataTable.Criteria (SearchBuilder)
 */
export function textOnlyConditions(Criteria) {
    return typedEquals(Criteria.stringConditions, Criteria);
}

/**
 * The SearchBuilder conditions of TEXT_ONLY_NUM_TYPE: the number conditions,
 * with "Equals" and "Not" on a text box.
 * @param {Object} Criteria  $.fn.dataTable.Criteria (SearchBuilder)
 */
export function textOnlyNumConditions(Criteria) {
    return typedEquals(Criteria.numConditions, Criteria);
}

/**
 * SearchBuilder type for a column with too many distinct values to list, or
 * null when its values fit in the "Equals" dropdown (the detected type then
 * stands). A numeric column keeps the number conditions.
 * @param {Array} values
 * @param {number} max  utils/categories.js VALUE_LIST_MAX
 * @returns {string|null}
 */
export function manyValuesType(values, max) {
    if (!moreDistinctThan(values, max)) return null;
    return isNumericColumn(values) ? TEXT_ONLY_NUM_TYPE : TEXT_ONLY_TYPE;
}

/**
 * SearchBuilder's value list for "Equals" and "Not" in one pass. Its own
 * (Criteria.initSelect, 1.4.2) made a jQuery <option> per ROW and found
 * repeats by indexOf over the options so far: a 1,000-value column of a 1M
 * row table took 14.8 s. Here the rows' values are collected in a Map and an
 * option is made per distinct value, sorted and preselected as SearchBuilder
 * does. The values are those of the table's rows, not the column's whole
 * category list: under a subset that list holds values no row has.
 * @param {Object} Criteria  $.fn.dataTable.Criteria (SearchBuilder)
 * @param {Function} $  jQuery
 */
export function fastSelectInit(Criteria, $) {
    const strip = (s) => (typeof s === 'string' ? s.replace(/(<([^>]+)>)/gi, '') : s);
    return function (that, fn, preDefined = null) {
        const column = that.dom.data.children('option:selected').val();
        const dt = that.s.dt;
        const settings = dt.settings()[0];
        const orth = that.c.orthogonal;
        const asked = typeof orth === 'string' ? orth : orth.search;
        const search = asked === 'filter' ? 'export' : asked;      // the name as written (table-definitions.js)
        const display = typeof orth === 'string' ? orth : orth.display;
        that.dom.valueTitle.prop('selected', true);
        const select = $('<select/>')
            .addClass(Criteria.classes.value).addClass(Criteria.classes.dropDown)
            .addClass(Criteria.classes.italic).addClass(Criteria.classes.select)
            .append(that.dom.valueTitle)
            .on('change.dtsb', function () {
                $(this).removeClass(Criteria.classes.italic);
                fn(that, this);
            });
        if (that.c.greyscale) select.addClass(Criteria.classes.greyscale);
        // option value (what <option value> makes of it) -> [value, text]
        const seen = new Map();
        for (const row of dt.rows().indexes().toArray()) {
            let v = settings.oApi._fnGetCellData(settings, row, column, search);
            if (typeof v === 'string') v = v.replace(/[\r\n\u2028]/g, ' ');
            const key = v === null || v === undefined ? '' : String(v);
            if (!seen.has(key)) seen.set(key, [v ?? '', settings.oApi._fnGetCellData(settings, row, column, display)]);
        }
        const wanted = preDefined !== null && preDefined !== undefined ? preDefined[0] : undefined;
        // a saved value no row has now stays, chosen: a column whose values come later (a grouping's groups) keeps its
        // condition until they are there, rather than losing its value while the condition is built
        if (wanted !== undefined && wanted !== null && wanted !== '' && !seen.has(String(wanted))) seen.set(String(wanted), [wanted, escapeHtml(wanted)]);
        const type = that.s.type || '';
        const keys = [...seen.keys()];
        if (type.includes('num')) {
            const num = type.includes('fmt') ? (k) => +k.replace(/[^0-9.]/g, '') : (k) => +strip(k);
            keys.sort((a, b) => num(a) - num(b));
        } else {
            keys.sort((a, b) => (a < b ? -1 : a > b ? 1 : 0));
        }
        const options = keys.map((key) => {
            const [v, text] = seen.get(key);
            const option = $('<option>', { type: 'String', value: v }).data('sbv', v)
                .addClass(that.classes.option).addClass(that.classes.notItalic).text(htmlToText(strip(text)));
            if (wanted !== undefined && key === String(wanted)) {
                option.prop('selected', true);
                select.removeClass(Criteria.classes.italic);
                that.dom.valueTitle.removeProp('selected');
            }
            return option;
        });
        select.append(options);
        return select;
    };
}

const NUMBER_COMPARISONS = new Set(['=', '!=', '<', '<=', '>', '>=', 'between', '!between']);

/** A text wholly in <...>, such as "<LOD>" in a column of numbers: it is no number and not empty; it equals itself. */
export const isMark = (text) => typeof text === 'string' && text.includes('<') && text.replace(/<[^>]+>/g, '').trim() === '';

/** A name as the value list has it, on one line. */
export const oneLine = (name) => String(name).replace(/[\r\n\u2028]/g, ' ');

/** True when a cell of a number column holds no number: empty (a missing value), or a text such as "-", which DataTables lets stand among numbers. */
const holdsNoNumber = (cell) => !/\d|Infinity/.test(String(cell ?? ''));

/**
 * SearchBuilder's test of one row against one condition (Criteria.search,
 * 1.4.2), with the table's settings read once per condition. Its own asked
 * `dt.settings()` twice per row of a number column, for the decimal and
 * thousands marks, and each call builds a DataTables API object with every
 * API method copied onto it: a filter on a 484,125 row table spent 4.7 s of
 * each pass on that alone. The value tested and the result are SearchBuilder's,
 * but for a cell of a number column that holds no number: SearchBuilder read an
 * empty one as 0, so "less than 5" kept it. "Not" leaves out the value it names and
 * nothing else, so it keeps an empty cell, in every kind of column; no other comparison
 * does, "Not Between" included; "Empty" finds it. A text there
 * ("<LOD>", "-") is a name: it equals itself, is not any other value, and has no order.
 * "Equals" and "Not" in a column of names compare the names as written (the column's `nameAt`), whatever type the condition has: 1.1 is not
 * 1.10. A column that is not read, or could not be, has no answer: no row passes any condition on it. A day is compared as a day.
 * @param {Object} criterion  a SearchBuilder Criteria (`this`)
 * @param {Array} rowData
 * @param {number} rowIdx
 * @returns {boolean|undefined} undefined when the condition is not complete
 */
export function criteriaSearch(criterion, rowData, rowIdx) {
    const s = criterion.s;
    const condition = s.conditions[s.condition];
    if (s.condition === undefined || condition === undefined) return undefined;
    if (String(s.value?.[0]).startsWith(CHOOSE_AGAIN)) return false;       // a refused condition: no cell passes, whatever is asked
    // one table per condition: its settings object does not change
    const settings = criterion._azSettings || (criterion._azSettings = s.dt.settings()[0]);
    const nameAt = settings.aoColumns?.[s.dataIdx]?.nameAt;
    const name = nameAt ? nameAt(rowIdx, settings) : null;
    if (name === undefined) return false;
    if (name !== null && (s.condition === '=' || s.condition === '!=') && s.type !== 'date' && (s.value?.[0] ?? null) !== null) {
        return (oneLine(name) === oneLine(s.value[0])) === (s.condition === '=');
    }
    const lang = settings.oLanguage;
    let value = rowData[s.dataIdx];
    if (s.type.includes('num') && (lang.sDecimal !== '' || lang.sThousands !== '')) {
        let parts = [rowData[s.dataIdx]];
        if (lang.sDecimal !== '') parts = rowData[s.dataIdx].split(lang.sDecimal);
        if (lang.sThousands !== '') parts = parts.map((p) => p.replace(lang.sThousands, ','));
        value = parts.join('.');
    }
    const orth = criterion.c.orthogonal;
    if (orth.search !== 'filter') {
        value = settings.oApi._fnGetCellData(settings, rowIdx, s.dataIdx, typeof orth === 'string' ? orth : orth.search);
    }
    if (s.type === 'array') {
        value = Array.isArray(value) ? value : [value];
        value.sort();
    } else if (value !== null && typeof value === 'string') {
        value = value.replace(/[\r\n\u2028]/g, ' ');
    }
    // a text with < in it is a name (type 'html'), compared as written; only a number is read without its tags
    const mark = s.type.startsWith('html-') && isMark(value);
    if (s.type.startsWith('html-') && typeof value === 'string' && !mark) value = value.replace(/(<([^>]+)>)/gi, '');
    if (s.type.includes('num') && NUMBER_COMPARISONS.has(s.condition)) {
        const entry = emptyEntryCondition(s);          // N/A picked in the list: the cells without a value, or all others
        if (entry) return ((value ?? '') === '') === (entry === 'null');
        if (mark || holdsNoNumber(value)) return s.condition === '!=' ? value !== s.value[0] : !!value && s.condition === '=' && value === s.value[0];
    }
    return condition.search(value === null ? '' : value, s.value, criterion);
}

/**
 * Put {@link criteriaSearch} in place of Criteria.prototype.search, once.
 * @param {Object} Criteria  $.fn.dataTable.Criteria (SearchBuilder)
 */
export function installCriteriaSearch(Criteria) {
    if (!Criteria || !Criteria.prototype || Criteria.prototype.search.azOnePass) return;
    const search = function (rowData, rowIdx) { return criteriaSearch(this, rowData, rowIdx); };
    search.azOnePass = true;
    search.azOriginal = Criteria.prototype.search;   // for the tests that compare the two
    Criteria.prototype.search = search;
}

/**
 * Make a saved condition find its column by the column's key. SearchBuilder's own (Criteria.rebuild, 1.4.2) takes the first
 * column with the saved title OR the saved key, and then the last one with that title: of two columns with one title (an obs
 * column "Cell ID" beside the cells' own) a reopened filter, or any change of a filter, tested the wrong one. The title is
 * still what finds a column whose saved key this table does not have (the keys of older releases).
 * @param {Object} Criteria  $.fn.dataTable.Criteria (SearchBuilder)
 */
export function installRebuildByKey(Criteria) {
    if (!Criteria || !Criteria.prototype || Criteria.prototype.rebuild.azByKey) return;
    const theirs = Criteria.prototype.rebuild;
    const rebuild = function (saved) {
        const known = typeof saved.data === 'string' && saved.origData !== undefined
            && this.s.dt.settings()[0].aoColumns.some((c) => c.data === saved.origData);
        if (!known) return theirs.call(this, saved);
        // a String object reads and is saved as the title, but is === to no column's title, so only the key can match
        theirs.call(this, { ...saved, data: new String(saved.data) });
        if (this.s.data instanceof String) this.s.data = saved.data;
        this.s.dataIdx = Number(this.s.dataIdx);       // it is the option's text here, and moving a condition compares it with ===
    };
    rebuild.azByKey = true;
    Criteria.prototype.rebuild = rebuild;
}

const SHOWN_DATE = /^(\d{4})[./-](\d{1,2})[./-](\d{1,2})(?:[T ]\d{1,2}[:.]\d{2}(?:[.:]\d{2})?)?$/;
const TYPED_DATE = /^(\d{4})-(\d{2})-(\d{2})$/;
/** A text DataTables takes for a date (its own rule), whatever digits its year has. */
const LOOKS_DATED = /^\d{2,4}[./-]\d{1,2}[./-]\d{1,2}(?:[T ]\d{1,2}[:.]\d{2}(?:[.:]\d{2})?)?$/;

function dayOf(y, m, d) {
    const t = new Date(Date.UTC(y, m - 1, d));
    if (t.getUTCFullYear() !== y || t.getUTCMonth() !== m - 1 || t.getUTCDate() !== d) return null;
    return `${String(y).padStart(4, '0')}-${String(m).padStart(2, '0')}-${String(d).padStart(2, '0')}`;
}

/**
 * The day a table cell shows, as YYYY-MM-DD, or null (empty, not a date, no
 * such day). A time part is dropped as written: no time zone is applied, so
 * "2024-02-10T08:00" is the day 2024-02-10. Years are four digits; the
 * separators are those DataTables types as dates (- / .).
 * @param {*} text
 * @returns {string|null}
 */
export function dayKey(text) {
    const m = typeof text === 'string' ? SHOWN_DATE.exec(text.trim()) : null;
    return m ? dayOf(+m[1], +m[2], +m[3]) : null;
}

/** The day typed in a date condition ("YYYY-MM-DD", a real day), or null. */
export function typedDay(text) {
    const m = typeof text === 'string' ? TYPED_DATE.exec(text.trim()) : null;
    return m ? dayOf(+m[1], +m[2], +m[3]) : null;
}

/**
 * SearchBuilder type 'date' for a column of dates that holds a day no calendar has (2024-02-30), else null. DataTables asks the
 * browser whether each value is a date: Chrome reads that day as 1 March, so the column is one of dates; Safari
 * refuses it, the column was text there, and a saved date condition, which text does not have, let every row pass. The answer is
 * Chrome's in every browser. Any other column is left as DataTables types it, and so is one with a condition saved on it as text.
 * 'string' where every text has the shape of a date and one has no year of four digits: 10.1.1 is a name, and no date condition finds it.
 * Only the filter's type: the rows are sorted as before.
 * @param {Array} values
 * @param {Object} [config]  the table's saved filter
 * @param {string} [key]  the column's data key
 * @returns {string|null}
 */
export function impossibleDayType(values, config = null, key = '') {
    const texts = new Set(values);
    for (const empty of [null, undefined, '', '-']) texts.delete(empty);
    if (texts.size && [...texts].every((text) => LOOKS_DATED.test(text)) && ![...texts].every((text) => SHOWN_DATE.test(text))) return 'string';
    let impossible = false;
    for (const text of texts) {
        if (typeof text !== 'string' || text !== text.trim() || !SHOWN_DATE.test(text)) return null;
        impossible = impossible || dayKey(text) === null;
    }
    if (!impossible) return null;
    for (const text of texts) {
        // a day up to 31 that its month does not have: the rest of the text must still be a date
        const [, , month, day] = SHOWN_DATE.exec(text).map(Number);
        const asked = dayKey(text) === null && month >= 1 && month <= 12 && day >= 1 && day <= 31
            ? text.replace(/^(\d+[./-]\d+[./-])\d+/, (_, start) => `${start}01`) : text;
        if (Number.isNaN(Date.parse(asked))) return null;
    }
    const types = [];
    const walk = (node) => {
        if (Array.isArray(node?.criteria)) node.criteria.forEach(walk);
        else if (node?.origData === key) types.push(node.type);
    };
    walk(config);
    return types.length && !types.includes('date') ? null : 'date';
}

/** Show or clear "Use YYYY-MM-DD" beside a date box, by what it holds. */
function dateHint(input) {
    const bad = input.val().length > 0 && typedDay(input.val()) === null;
    input.toggleClass('is-invalid', bad).attr('title', bad ? 'Use YYYY-MM-DD' : '');
    const box = input.parent()[0];
    if (!box) return;
    let note = box.querySelector(':scope > .az-date-hint');
    if (bad && !note) {
        note = document.createElement('div');
        note.className = 'az-date-hint text-danger small';
        note.textContent = 'Use YYYY-MM-DD';
        box.appendChild(note);
    } else if (!bad && note && ![...box.querySelectorAll('input')].some(i => i.value && typedDay(i.value) === null)) {
        note.remove();
    }
}

/** `build` (a SearchBuilder box maker) with date hints on the inputs it makes. */
function hinted(build) {
    return function (...args) {
        const out = build.apply(this, args);
        const inputs = (Array.isArray(out) ? out : [out]).filter(el => el && el.is && el.is('input'));
        for (const el of inputs) {
            el.attr('placeholder', 'YYYY-MM-DD').on('input.azdate change.azdate', () => dateHint(el));
            setTimeout(() => dateHint(el), 0);
        }
        return out;
    };
}

/**
 * The date conditions of SearchBuilder, with the date typed as text
 * (2024-02-10). Its own boxes are pickers from the DataTables DateTime
 * extension, which no release ships: asked for one, SearchBuilder throws and
 * the table falls back to every row.
 *
 * The rule: a cell and a typed date are compared as DAYS. A cell's time is
 * dropped as written (no time zone), so Equals means the same day and Before
 * means an earlier day: "2024-02-10T08:00" is not before 2024-02-10. Between
 * includes both days. A cell that is empty or not a date matches none of them
 * but Not, for it is not the day named (Empty finds an empty one). A typed value that is not a real YYYY-MM-DD day leaves the
 * condition unfilled, with a hint, so it filters nothing.
 * @param {Object} Criteria  $.fn.dataTable.Criteria (SearchBuilder)
 */
export function plainDateConditions(Criteria) {
    const tests = {
        '=': (k, [a]) => k === a, '!=': (k, [a]) => k !== a, '<': (k, [a]) => k < a, '>': (k, [a]) => k > a,
        'between': (k, [a, b]) => (a < b ? a <= k && k <= b : b <= k && k <= a),
        '!between': (k, [a, b]) => !(a < b ? a <= k && k <= b : b <= k && k <= a)
    };
    const valid = (els) => els.filter(el => el.is('input')).every(el => typedDay(el.val()) !== null);
    const out = {};
    for (const [key, c] of Object.entries(Criteria.dateConditions || {})) {
        const test = tests[key];
        if (!test) { out[key] = c; continue; }
        const two = key.endsWith('between');
        out[key] = { ...c, init: hinted(two ? Criteria.init2Input : Criteria.initInput), isInputValid: valid,
                     search: (cell, v) => {
                         const k = dayKey(cell), typed = (v || []).map(typedDay);
                         return typed.length === (two ? 2 : 1) && !typed.includes(null) && (k === null ? key === '!=' : test(k, typed));
                     } };
    }
    return out;
}

/**
 * Mark the AND / OR buttons of a table's filter so the stylesheet can colour them apart.
 * @param {Function} $  jQuery
 * @param {HTMLElement} container  the table's box
 */
export function markLogicButtons($, container) {
    $(container).find('.dtsb-logicButton').each(function () {
        const $button = $(this);
        if ($button.text().trim() === 'AND') {
            $button.addClass('dtsb-logic-and');
        } else if ($button.text().trim() === 'OR') {
            $button.addClass('dtsb-logic-or');
        }
    });
}

/**
 * Say on the table that its filter could not be built, so every row shown is
 * not mistaken for the filter's answer; one notice, whatever the number of tries.
 * @param {HTMLElement} container  the table's box
 * @param {Error} [error]
 */
export function failedFilterNotice(container, error) {
    if (!container || container.querySelector('.az-filter-failed')) return;
    const note = document.createElement('div');
    note.className = 'az-filter-failed alert alert-warning py-1 px-2 mb-1';
    note.setAttribute('role', 'alert');
    note.textContent = 'The filter could not be applied, so the table shows every row.' + (error && error.message ? ` (${error.message})` : '');
    container.prepend(note);
}

/**
 * The string and number conditions with "Equals" and "Not" on
 * fastSelectInit, for SearchBuilder's `conditions` option.
 * @param {Object} Criteria  $.fn.dataTable.Criteria
 * @param {Function} $  jQuery
 */
export function fastSelectConditions(Criteria, $) {
    const init = fastSelectInit(Criteria, $);
    const withInit = (base) => (base ? { ...base, '=': { ...base['='], init }, '!=': { ...base['!='], init } } : undefined);
    const out = { date: plainDateConditions(Criteria) };   // typed, not the DateTime picker no release ships
    for (const [type, base] of [['string', Criteria.stringConditions], ['html', Criteria.stringConditions],
        ['num', Criteria.numConditions], ['html-num', Criteria.numConditions],
        ['num-fmt', Criteria.numFmtConditions], ['html-num-fmt', Criteria.numFmtConditions]]) {
        const c = withInit(base);
        if (c) out[type] = c;
    }
    return out;
}

/**
 * Both changes of SearchBuilder's conditions that a table needs: the search in one pass, and columns found by their key.
 * @param {Object} Criteria  $.fn.dataTable.Criteria (SearchBuilder)
 * @param {Object} [Group]  $.fn.dataTable.Group (SearchBuilder)
 */
export function installCriteriaChanges(Criteria, Group) {
    installCriteriaSearch(Criteria);
    installRebuildByKey(Criteria);
    installHeldSearch(Group);
    if (Criteria) Criteria._escapeHTML = String;       // a picked or typed value is kept as written; its own turned "&amp;" into "&"
}

/**
 * While a table holds its rows back for a column its filter names (`_azHeld`, set at each draw), the filter is not run over them: they are not
 * shown, and the table is built again with the values.
 * @param {Object} Group  $.fn.dataTable.Group (SearchBuilder)
 */
export function installHeldSearch(Group) {
    if (!Group || !Group.prototype || Group.prototype.search.azHeld) return;
    const theirs = Group.prototype.search;
    const search = function (rowData, rowIdx) {
        const st = this._azSettings || (this._azSettings = this.s.dt.settings()[0]);
        return st._azHeld === true || theirs.call(this, rowData, rowIdx);
    };
    search.azHeld = true;
    Group.prototype.search = search;
}

/**
 * Another filter for a table that stands, in one step. SearchBuilder's own rebuild (1.4.2) empties itself and draws the table before it
 * takes the conditions: whoever reads the table at that draw sees one without a filter, and a column still being read, which is offered
 * only while a condition names it, was gone when its condition was set. The table is drawn once, with the filter.
 * @param {Object} dt - DataTables API instance
 * @param {Object} details - what the builder's getDetails() gives, changed
 */
export function exchangeFilter(dt, details) {
    const wait = () => false;
    dt.on('preDraw.azExchange', wait);
    try { dt.searchBuilder.rebuild(details); } finally { dt.off('preDraw.azExchange', wait); }
    dt.draw(false);
}
