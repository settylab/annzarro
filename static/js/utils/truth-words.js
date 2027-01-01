/**
 * Which words name a value under "is one of" and "is not one of". A stored true is named by true and yes, a stored false by false and no, in any
 * case, as the tables show such a column as Yes and No; every other value, a text "Yes" too, only as it is written. The server's rule is the same
 * (core/subset.py), and what the page writes is true and false. Levels are asked as they came, before they are made text.
 */
const TRUTHS = new Map([['true', true], ['yes', true], ['false', false], ['no', false]]);
const truthOf = (word) => TRUTHS.get(String(word).toLowerCase());

/** Whether one of `words` names a value. */
export function namedBy(words) {
    const written = new Set(words.map(String));
    const truths = new Set(words.map(truthOf));
    return (value) => (typeof value === 'boolean' ? truths.has(value) : written.has(String(value)));
}

/** A level as the tables show it. */
export const levelLabel = (level) => (typeof level === 'boolean' ? (level ? 'Yes' : 'No') : String(level));

/** The words that name one of `levels`: whether a word does (`has`), how the level it names is shown, and whether all are true or false. */
export function wordsOf(levels) {
    const truths = new Set(levels.filter((v) => typeof v === 'boolean'));
    const written = new Set(levels.filter((v) => typeof v !== 'boolean').map(String));
    const isTruth = (word) => !written.has(String(word)) && truths.has(truthOf(word));
    return {
        yesNo: truths.size > 0 && !written.size,
        has: (word) => written.has(String(word)) || isTruth(word),
        label: (word) => (isTruth(word) ? levelLabel(truthOf(word)) : String(word))
    };
}
