/**
 * What of an agent's changes without a press still stands, for its notice and for Review: ONE comparison, of the view as it was before the first of them that
 * still stands with the view now (view-without.js). So a large change made in two steps is told whole, one that hides a group is told as long as the
 * group is hidden, whatever came after, and what the user or another agent did in between is not taken for the agent's.
 */
import { viewWithout } from './view-without.js';
import { sameFilter } from '../utils/same-filter.js';
import { TOLD_TOGETHER } from '../utils/panel-summary.js';
import { canon, equal } from '../utils/value-diff.js';
import { linkPanels } from '../utils/portable-link.js';
import { changeTold, linesOf, newLine, titleIn, withOther } from './proposal-check.js';
import { quoted } from './dom.js';

const settingsOf = (view, id) => (linkPanels(view).find((p) => p.id === id) || { config: {} }).config;
/** A search with its options, as the table reads them; without a text they say nothing. */
const searchOf = (c) => (c.searchText ? canon(TOLD_TOGETHER.config.search.map((k) => c[k] ?? k !== 'searchRegex')) : '');
/** The two parts of a table the server words: whether two settings of it say the same, and whether one says nothing. */
const PARTS = {
    filter: { same: (a, b) => sameFilter(a.searchBuilderConfig, b.searchBuilderConfig), none: (c) => sameFilter(c.searchBuilderConfig, null) },
    search: { same: (a, b) => searchOf(a) === searchOf(b), none: (c) => !c.searchText },
};

/** The server's words of the filters that differ between `base` and `now`, taken from the answers to the steps (`said`): it worded every one of them then. */
function saidSince(mine, steps, base, now) {
    const words = (part, id, config) => {
        if (PARTS[part].none(config)) return null;
        for (const { said, before, after } of steps) {
            const row = said.find((one) => one.panel === id && one[part]);
            if (!row) continue;
            if (PARTS[part].same(settingsOf(after, id), config) && row[part][1] !== null) return row[part][1];
            if (PARTS[part].same(settingsOf(before, id), config) && row[part][0] !== null) return row[part][0];
        }
        return undefined;
    };
    const out = [];
    for (const id of new Set(mine.flatMap((c) => c.said.map((one) => one.panel)))) {
        const row = { panel: id, filter: null, search: null };
        for (const part of Object.keys(PARTS)) {
            const [was, is] = [base, now].map((view) => settingsOf(view, id));
            const last = mine.find((c) => c.said.some((one) => one.panel === id && one[part]));
            // the filter of the user's since is told by the comparison, not by the server's words
            if (!last || !PARTS[part].same(settingsOf(last.after, id), is)) continue;
            const said = last.said.find((one) => one.panel === id && one[part])[part];
            if (PARTS[part].same(was, is)) { if (said[0] === said[1]) row[part] = said; continue; }
            const old = words(part, id, was);
            if (old !== undefined) row[part] = [old, words(part, id, is) ?? null];
        }
        if (row.filter || row.search) out.push(row);
    }
    return out;
}

const NOT_TOLD = ' (one step; what you had before could not be told)';
const settings = ({ panel, of }) => (of || []).map((key) => `${panel}|${key}`);

/**
 * @param {object} env
 * @param {Array} env.changes - every change made without a press that is not undone, whoever made it, the newest first: `{grant, name, told, said, before, after}`
 *   (`said`: the server's words of the filters; `before`, `after`: the views, null where not known)
 * @param {Array} env.shown - those the notice is about, the newest first
 * @param {?Object} env.now - the view on screen
 * @param {(from: Object, to: Object) => Promise<Object>} env.compare - the page's comparison of two views
 * @returns {Object|Promise<Object>} `{told, earlier: [{text, whole, first}], step}`, at once where nothing has to be compared. `step`: the steps are told one by one, as
 *   what the user had could not be worked out. `told`: what the newest is about, against what the user had; `earlier`:
 *   what the others are about, `first`: it leaves something out or changes what a panel follows
 */
export function changesSince({ changes, shown, now, compare }) {
    const [newest, ...before] = shown;
    const inFull = (c) => (c.told ? linesOf(c.told) : []);
    // steps told one by one say so: the value before a step may be the agent's own
    const all = () => ({ told: newest.told, earlier: before.flatMap(inFull), step: changes.length > 1 });
    const mine = changes.filter((c) => c.grant === newest.grant);
    if (!newest.told || !now || changes.some((c) => !c.before || !c.after)) return all();
    if (changes.length === 1 && JSON.stringify(now) === JSON.stringify(newest.after)) return all();
    return comparedSince({ changes, mine, shown, now, compare }).catch((error) => {
        console.warn('What the changes of an agent come to could not be compared:', error);
        return all();
    });
}

async function comparedSince({ changes, mine, shown, now, compare }) {
    const [newest, ...before] = shown;
    const [own, had] = [viewWithout(now, mine), viewWithout(now, changes)];
    const others = [...new Set(changes.filter((c) => c.grant !== newest.grant).map((c) => c.name))];
    const between = others.length > 0 && JSON.stringify(own.view) !== JSON.stringify(had.view);
    const compared = async ({ view }) => changeTold(await compare(view, now), saidSince(mine, changes, view, now), { view }, { view: now }, newest.told.losses);
    const [told0, yours] = await Promise.all([compared(own), between ? compared(had) : null]);
    const whole = !yours ? told0 : withOther(told0, yours, others.length === 1 ? `by ${quoted(others[0])}` : 'by another agent');
    const closed = new Set(linkPanels(now).filter((p) => p.config._closed).map((p) => p.id));
    whole.others.push(...[...own.added].map((id) => newLine(id, titleIn(now, id), closed.has(id))));
    // a value of which an agent's part still stands beside somebody else's: neither what it was before nor whose it is can be said in one line
    const inPart = (line, clashes) => clashes.filter(({ panel, key, part }) => part && settings(line).includes(`${panel}|${key}`) && (!line.part || (line.part === 'search') === TOLD_TOGETHER.config.search.includes(key)));
    const noted = (line) => ({ ...line, text: line.text + NOT_TOLD, whole: line.whole + NOT_TOLD });
    for (const lines of ['filters', 'others']) whole[lines] = whole[lines].map((line, i) => (inPart(line, [...own.clashes, ...had.clashes]).length ? noted(told0[lines][i]) : line));
    const about = (c) => new Set([...c.told.filters, ...c.told.others].flatMap(settings));
    // what a step was made of is not the user's where an agent had changed the same thing before it
    const asItWas = (step, line) => (changes.slice(changes.indexOf(step) + 1).some((c) => c.told && settings(line).some((s) => about(c).has(s))) ? noted(line) : line);
    const [last, first] = [about(newest), new Set(before.filter((c) => c.told).flatMap((c) => [...about(c)]))];
    // where somebody else changed the same thing since, the step is said as it was
    const steps = own.clashes.filter(({ step, part }) => !part && shown.includes(step) && step.told)
        .flatMap(({ step, panel, key }) => [...step.told.filters, ...step.told.others].filter((line) => line.hides && settings(line).includes(`${panel}|${key}`)).map((line) => [step, line]));
    const isLast = (line) => !settings(line).length || settings(line).some((s) => last.has(s)) || !settings(line).some((s) => first.has(s) || !before.length);
    const isOld = (line) => !isLast(line) && settings(line).some((s) => first.has(s));
    const there = [...whole.filters, ...whole.others], lines = new Set(there.flatMap(settings)), said = new Set(steps.flatMap(([, line]) => settings(line)));
    // a step that brought back what was there: said, or the newest would seem to have done nothing
    // and one that somebody changed again since is not on screen any more
    const is = (view, id, key) => (id ? settingsOf(view, id) : view)[key];
    const stands = ({ panel, of }) => of.every((key) => (key === 'searchBuilderConfig' ? sameFilter(is(newest.after, panel, key), is(now, panel, key)) : equal(is(newest.after, panel, key), is(now, panel, key))));
    const gone = (list, again, before0) => list.filter((line) => line.old !== undefined && (line.panel || TOLD_TOGETHER.view.cells.includes(line.of[0])) && settings(line).length && !settings(line).some((s) => lines.has(s) || said.has(s)) && !inPart(line, own.clashes.filter(({ step }) => step === newest)).length)
        .map((line) => { const back = stands(line), more = back ? before0 : again, one = { ...line, text: line.text + more, whole: line.whole + more }; return back ? one : asItWas(newest, one); });
    const told = { ...whole, filters: [...whole.filters.filter((l) => !isOld(l)), ...gone(newest.told.filters, ' Changed again since.', ' As it was before.')],
        others: [...whole.others.filter((l) => !isOld(l)), ...gone(newest.told.others, ', changed again since', ', as it was before')] };
    const reaches = told.filters.length > 0 || !whole.filters.some(isOld);
    const old = { filters: whole.filters.filter(isOld), others: whole.others.filter(isOld), losses: [], reach: reaches ? [] : whole.reach };
    const texts = new Map([told.others, old.others].map((lines) => [lines, new Set(lines.map((l) => l.text))]));
    for (const [step, line] of new Set(steps)) {
        const into = step === newest ? told.others : old.others;
        if (!texts.get(into).has(line.text)) into.push(noted(line));
    }
    // a step of which a part still stands is said for as long as it does, whatever the agent did next
    for (const step of new Set(own.clashes.filter(({ step: one, part }) => part && shown.includes(one) && one.told).map((c) => c.step))) {
        const of = own.clashes.filter((c) => c.step === step);
        for (const [list, more] of [['filters', ' Changed again since.'], ['others', ', changed again since']]) {
            for (const line of step.told[list].filter((one) => inPart(one, of).length)) {
                // `hides`: named in the notice itself, never only counted there
                (step === newest ? told : old)[list].push(asItWas(step, { ...line, text: line.text + more, whole: line.whole + more, hides: true }));
            }
        }
    }
    return { told: { ...told, reach: reaches ? whole.reach : [] }, earlier: linesOf(old) };
}
