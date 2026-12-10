/** The words of Choose levels on the Cell-Gene Plot's Groups row (US spelling), apart from vocabulary.js, which is at its length ceiling. */
export const LEVELS_WORDS = Object.freeze({
    link: 'Choose levels ▾',
    title: (name) => `Levels of ${name}`,
    wait: 'Levels follow once the groups are read.',
    left: 'Unticked groups are left out of this plot and of what it computes across groups.',
    stale: (n) => `${n === 1 ? '1 unticked group is' : `${n} unticked groups are`} not in this grouping now. ${n === 1 ? 'It applies' : 'They apply'} again if ${n === 1 ? 'it returns' : 'they return'}.`,
    forget: 'Forget them',
    forgetStep: 'forget unticked groups that are gone',
    tickStep: (on, name) => `${on ? 'tick' : 'untick'} ${name}`,
    said: (on, name) => (on ? `${name} drawn.` : `${name} left out of this plot.`),
    tickAll: 'tick all groups',
    tickNone: 'tick no group'
});
