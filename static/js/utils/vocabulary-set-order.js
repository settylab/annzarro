/**
 * The words of moving things by hand and of the order of the sets of a Venn or UpSet (design-sets-order-ux.md 2 and 3.2): the
 * menu entries of a row, their keys, the Order button of the Sets row, its menu, and what a move or a rule says. UI words, US
 * spelling.
 */
export const ROW_MOVES = Object.freeze({
    up: 'Move up', down: 'Move down', top: 'Move to top', bottom: 'Move to bottom',
    keys: Object.freeze({ up: 'Alt+↑', down: 'Alt+↓', top: 'Alt+Home', bottom: 'Alt+End' }),
    grip: 'Drag to move',
    moved: (name, place, count) => `${name} moved to position ${place} of ${count}.`
});

export const SET_ORDER = Object.freeze({
    caret: '▾',
    button: Object.freeze({ manual: 'Order', size: 'Order: by cells', sizeReverse: 'Order: by cells, fewest first', name: 'Order: by name', nameReverse: 'Order: by name, Z to A' }),
    buttonName: (text) => `Order of the sets${text === 'Order' ? '' : `: ${text.replace(/^Order: /, '')}`}`,
    menuTitle: 'Order of the sets',
    manual: 'Manual', manualSub: 'as listed; drag a set or press Alt+↑ / Alt+↓',
    size: 'By cells', sizeSub: 'most first, follows the cells shown', sizeSubReverse: 'fewest first, follows the cells shown',
    name: 'By name', nameSub: 'A to Z, T2 before T10', nameSubReverse: 'Z to A',
    reverse: 'Reverse', reverseTitle: 'Turn the order round',
    undo: Object.freeze({ size: 'order by cells', name: 'order by name', manual: 'manual order', reverse: 'reverse order' }),
    now: Object.freeze({ size: 'Order: by cells.', name: 'Order: by name.', manual: 'Order is now manual.', reverse: 'Order turned round.' }),
    rowMenu: (name) => `More for ${name}`, editDefinition: 'Edit definition…'
});

/** The headers of the CSV of a Venn or UpSet (utils/set-csv.js). */
export const SET_CSV = Object.freeze({
    degree: 'Degree', cells: 'Cells', share: 'Fraction', drawn: 'Drawn', set: 'Set', noValue: 'Without a value',
    inNone: 'In no set', shown: 'Cells shown'
});

/** What a set's row menu and its definition say beyond the order (design-sets-order-ux.md 4: Duplicate, Reset color, the level a set needs). */
export const SET_EDIT = Object.freeze({
    definition: 'Definition', needsLevel: 'A set needs at least one level.',
    duplicate: 'Duplicate', resetColor: 'Reset color',
    undo: Object.freeze({ edit: (name) => `edit set ${name}`, duplicate: (name) => `duplicate set ${name}`, resetColor: (name) => `reset color ${name}` })
});

/** An UpSet's Intersections Reverse check (design-sets-order-ux.md 3.3) and the undo labels of its order. */
export const UPSET_ORDER = Object.freeze({
    reverse: 'Reverse',
    reverseTitle: 'Turn the order of the bars round: fewest cells first, highest degree first, last set first.',
    undo: Object.freeze({ size: 'order intersections by cells', degree: 'order intersections by degree', sets: 'order intersections by sets', reverse: 'reverse intersections' })
});
