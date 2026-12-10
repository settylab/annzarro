/** The words of Choose levels on the Cell-Gene Plot's Groups row (US spelling), apart from vocabulary.js, which is at its length ceiling. */
export const LEVELS_WORDS = Object.freeze({
    link: 'Choose levels ▾',
    linkFixed: 'Choose levels (fixed list) ▾',
    title: (name) => `Levels of ${name}`,
    wait: 'Levels follow once the groups are read.',
    left: 'Unticked groups are left out of this plot and of what it computes across groups.',
    swapFixed: 'new levels start unticked',
    swapDefault: 'new levels start ticked',
    forget: 'Forget them',
    listFailed: 'The levels of this column could not be read.',
    absent: Object.freeze({ heading: 'Not in this grouping', ticked: 'ticked, not in this grouping', unticked: 'unticked, not in this grouping' }),
    forgetStep: 'forget groups that are gone',
    tickStep: (on, name) => `${on ? 'tick' : 'untick'} ${name}`,
    said: (on, name) => (on ? `${name} drawn.` : `${name} left out of this plot.`),
    choose: 'Choose levels',
    fixedNote: 'Fixed list: new levels start unticked.',
    none: 'No group is ticked in this plot.',
    tag: (n) => `${n.drawn} of ${n.total} groups drawn`,
    note: (n) => `${n.drawn} of ${n.total} groups drawn. ${n.left} ${n.left === 1 ? 'is' : 'are'} unticked in this plot (${Number(n.cells).toLocaleString('en-US')} cells).`,
    coverage: (n) => `${n.left === 1 ? '1 group is' : `${n.left} groups are`} unticked in this plot`,
    tickAll: 'tick all groups',
    tickNone: 'tick no group'
});
