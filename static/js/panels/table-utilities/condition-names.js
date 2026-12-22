/**
 * The condition builder's operators as they are shown, in sentence case (DataTables' own are in title case). Only the words:
 * a saved condition holds the sign ('<=', 'starts'), never its name.
 */
const COMPARE = { equals: 'Equals', not: 'Not', between: 'Between', notBetween: 'Not between', empty: 'Empty', notEmpty: 'Not empty' };

export const CONDITION_NAMES = Object.freeze({
    number: { ...COMPARE, lt: 'Less than', lte: 'Less than or equal to', gt: 'Greater than', gte: 'Greater than or equal to' },
    string: { ...COMPARE, contains: 'Contains', notContains: 'Does not contain', startsWith: 'Starts with', notStartsWith: 'Does not start with',
        endsWith: 'Ends with', notEndsWith: 'Does not end with' },
    date: { ...COMPARE, after: 'After', before: 'Before' }
});
