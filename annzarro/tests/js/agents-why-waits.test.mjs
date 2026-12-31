// Why a card waits (static/js/agents/why-waits.js): one sentence, the first that holds, and a link only where the user's one choice alone holds the card.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { proposalWaits, drawingWaits, CAME } from '../../../static/js/agents/why-waits.js';
import { limits } from '../../../static/js/agents/contract.js';

const PAGE = 'p1';
const said = (proposal = {}, grant = {}, at = {}) => {
    const got = proposalWaits({ mode: 'replace', always_asks: null, ...proposal }, { grant: { level: 'change', level_page: PAGE, max_level: 'change', paused: false, ...grant }, paused: false, accounts: false, pageId: PAGE,
        names: false, came: CAME.before, said: false, ...at });
    return got && [got.text, got.link].filter(Boolean).join(' | ');
};

test('a proposal says the first reason that holds, in the words agreed', () => {
    assert.equal(said({}, { level: 'add' }), 'This agent may add panels without asking, but not change your view. | Change what it may do');
    assert.equal(said({}, { level: 'ask', level_page: null }), 'This agent asks before each change. | Choose what it may do');
    assert.equal(said({ mode: 'add' }, { level: 'ask', level_page: null }), 'This agent asks before each change. | Choose what it may do');
    assert.equal(said({}, { level: 'add', max_level: 'add' }), 'The settings of this AnnZarro let no agent change your view without asking (agent.max_level).');
    assert.equal(said({ mode: 'add' }, { level: 'ask', max_level: 'ask' }), 'The settings of this AnnZarro let no agent act without asking (agent.max_level).');
    assert.match(said({}, { level: 'ask', max_level: 'ask' }, { accounts: true }), /\(agent\.max_level\)\. Its administrator can change that\.$/);
    assert.equal(said({}, { level_page: 'p2' }), 'What this agent may do without asking is set in another tab.');
    assert.equal(said({}, { paused: true, level: 'ask' }), 'This agent is paused.');
    assert.equal(said({}, {}, { paused: true }), 'This agent is paused.');
    assert.equal(said({ always_asks: 'subset' }), 'It changes which cells are shown. That always waits for you.');
    assert.equal(said({}, {}, { names: true }), 'It changes names or colors in use. That always waits for you.');
    assert.equal(said({ always_asks: 'too_many_panels' }), `It has more than ${limits.unaskedPanels} panels. That always waits for you.`);
});

test('a stop without an answer is the reason where the agent may do something without asking, and the pause where that is known', () => {
    const gone = 'A stop you pressed had no answer, so this waits for you. Press the stop again.';
    for (const level of ['add', 'change']) for (const came of Object.values(CAME)) assert.equal(said({}, { level }, { unanswered: true, came }), gone);
    assert.equal(said({}, { paused: true }, { unanswered: true }), 'This agent is paused.');
    assert.equal(said({}, { level: 'ask', level_page: null }, { unanswered: true }), 'This agent asks before each change. | Choose what it may do');
});

test('what came at the wrong moment says which, and nothing while the page still tries or where the card has said it', () => {
    const words = Object.fromEntries(Object.values(CAME).map((came) => [came, said({}, {}, { came })]));
    assert.deepEqual(words, { trying: null, before: 'It came before you allowed this, so it waits for you.', guide: 'It came while a guide ran, so it waits for you.',
        background: 'It came while this tab was in the background, so it waits for you.', asked: 'It came while a dialog, a filter or a question was open, so it waits for you.', other: 'It waits for you.' });
    assert.equal(said({}, {}, { said: true }), null);
    assert.equal(said({}, { level: 'add' }, { said: true }), 'This agent may add panels without asking, but not change your view. | Change what it may do', 'a view changed since is no reason of the level');
    assert.equal(proposalWaits({ mode: 'add' }, {}), null, 'an agent this page does not know');
});

test('the link stands only where a wider choice of the user would have let the proposal through', () => {
    const covers = (level, mode) => level === 'change' || (level === 'add' && mode === 'add');
    let links = 0;
    for (const mode of ['add', 'replace']) for (const level of ['ask', 'add', 'change']) for (const max of ['ask', 'add', 'change']) for (const always of [null, 'subset', 'too_many_panels', 'level_ask'])
        for (const names of [false, true]) for (const paused of [false, true]) for (const level_page of [PAGE, 'p2']) {
            const got = proposalWaits({ mode, always_asks: always }, { grant: { level, max_level: max, level_page: level === 'ask' ? null : level_page, paused }, paused: false, accounts: false, pageId: PAGE, names, came: CAME.before });
            const elsewhere = level !== 'ask' && level_page !== PAGE;
            assert.equal(!!got.link, !paused && !always && !names && !elsewhere && covers(max, mode) && !covers(level, mode), JSON.stringify([mode, level, max, always, names, paused, level_page, got]));
            links += got.link ? 1 : 0;
        }
    assert.ok(links > 5);
});

test('a drawing says what holds its images: the settings, the user\'s own word for the dataset, or that the agent asks', () => {
    const draw = (now, by_level, at = {}, others = null) => {
        const datasets = (word) => ({ datasets: word ? { a: word } : {}, others });
        const got = drawingWaits({ dataset: 'a' }, { grant: { paused: false, max_level: at.max_level || 'change', images: { now: datasets(now), by_level: datasets(by_level) } }, paused: false, accounts: false, images: 'on', ...at });
        return [got.text, got.link].filter(Boolean).join(' | ');
    };
    assert.equal(draw('ask', 'level'), 'This agent asks before it draws images of this dataset. | Choose what it may do');
    assert.equal(draw('ask', 'level', { max_level: 'ask' }), 'This agent asks before it draws images of this dataset.', 'no choice of the row lifts it, but Always for the dataset may: neither a link nor a word that nothing can');
    assert.match(draw('ask', 'level', { max_level: 'add' }), / \| Choose what it may do$/);
    assert.equal(draw('ask', 'ask'), 'You chose to be asked for each image of this dataset.');
    assert.equal(draw(null, null, {}, 'ask'), 'You chose to be asked for each image of this dataset.', 'one the agent has under the rule');
    for (const now of ['level', 'always']) assert.equal(draw(now, now), 'It came before you allowed this, so it waits for you.');
    assert.equal(draw('ask', 'ask', { images: 'ask' }), 'The settings of this AnnZarro let no agent receive images without asking (agent.images).');
    assert.match(draw('ask', 'ask', { images: 'ask', accounts: true }), / Its administrator can change that\.$/);
    assert.equal(draw('ask', 'level', { paused: true }), 'This agent is paused.');
});
