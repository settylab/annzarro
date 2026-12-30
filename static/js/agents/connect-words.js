/**
 * What the page says about an agent that connects by a request code: every sentence of the contract's table for the page (contract 0.10.0,
 * section 10), in one place. Names are agent text, so a sentence with a name is a list of parts: strings, and the name's frame.
 */
import { commands, limits } from './contract.js';
import { minutes } from './connect-prompt.js';
import { agentName } from './frame.js';

export const STATE_MOVED = 'Something changed before this choice arrived, so nothing more was allowed. This is how it stands now: choose again if you still want it.';
/** A question that was open when what it is about changed. */
export const QUESTION_GONE = 'Something changed while the question was open, so nothing more was allowed. This is how it stands now: choose again if you still want it.';
/** The same where its yes would have taken something from an agent: that did not happen. */
export const STOP_QUESTION_GONE = 'Something changed while the question was open, so nothing was taken away yet. Choose again if you still want it.';

// ---- the first prompt
export const UNENCRYPTED_PAGE = 'This page reached you unencrypted. Somebody on the way could have changed it, and this prompt with it.';
export const WSL = 'An agent inside WSL normally cannot reach this app. Run the agent in Windows.';

/** Advice, no condition: the question that allows an agent takes chosen datasets too. */
export const OPEN_DATASET_FIRST = 'Open a dataset first, or press Choose datasets\u2026 when you allow the agent. It can only read the datasets you name there.';

/** Where an agent of the user's own account finds AnnZarro without the prompt's addresses. */
export const NO_CODE_HERE = 'An agent on AnnZarro\u2019s computer under your account needs no code: its request appears under For you.';

// ---- the paste
export const PASTE_HERE = 'Paste the request code your agent printed. It starts with AZA1-. The agent will belong to this page.';
export const ONLY_YOUR_OWN = 'Allow only a code that your own agent printed. Whoever holds the key behind this code becomes the agent.';

/** Why a paste was not taken, by the server's word for it. */
export const PASTE_REFUSED = Object.freeze({
    not_a_request_code: 'That is not a request code. Paste the code your agent printed: it starts with AZA1-.',
    copied_wrongly: 'This code was copied wrongly: one of its characters is not right. Ask your agent to print it again.',
    several_codes: 'This text holds more than one request code. Paste only the code your agent printed last.',
    no_invitation: 'This prompt is too old. Copy the prompt again, give it to your agent, and paste the new code.',
    too_many_agents: 'Five agents are allowed or waiting, and that is the limit; one of them may be waiting in another page. Remove one, or choose which one this agent replaces.',
    state_moved: STATE_MOVED,
});

/** The question about a request stepped aside for the dataset browser, and what it asked about is gone or answered. */
export const REQUEST_GONE = 'This request no longer waits: it ended, or you answered it in another page. Nothing was allowed here.';
/** Above the question that opens again, where the request is not as the user read it. */
export const ASKS_OTHERWISE = 'This agent now asks under another name, way or address. Look at it before you allow it.';
export const REPLACED_GONE = 'The agent this one was to replace is not connected any more.';

// ---- a pasted request
export const WAITING = `Waiting for the agent with this code. It connects when it asks again, within ${minutes(limits.requestS)}. Tell your agent that you allowed it.`;
export const CAME_ALREADY = 'The agent with this code came already, so nothing more was allowed.';
/** What is said of a request that ended, by its reason; the other reasons are the user's own decisions and need no word. */
export const REQUEST_ENDED = Object.freeze({
    page_closed: 'The page this code was pasted into was closed, and the request ended. Paste the code once more.',
    not_collected: 'No agent came with this code. Ask your agent to run its command again, then paste the code once more.',
    name_refused: 'The agent with this code came with a name that reads as AnnZarro\u2019s or claims an office, so it was refused. Ask it to take another name and to say which code to paste.',
});

// ---- an agent
/** The way of an agent's most recent request, as its line says it. */
export const WAY = Object.freeze({ encrypted: 'encrypted', http: 'not encrypted (http)', https: 'through this site\u2019s https' });
const READ = 'can read what it sends and receives';
const WAY_AT_LENGTH = Object.freeze({ encrypted: WAY.encrypted, http: `${WAY.http}: others on the network ${READ}`, https: `${WAY.https}: the site ${READ}` });

export const connectedWords = (name, from, way) => [agentName(name), ` connected from ${from}, ${WAY_AT_LENGTH[way]}. Does your agent say so?`];
/** Behind the name of an agent that connected, in the notice and at the foot of the panel. */
export const CONNECTED_HERE = ' has connected to this page. Check that it is yours.';
/** The line of an agent that the user has just allowed, in place of a question. */
export const allowedWords = (name) => [agentName(name), ' may use this page, as you allowed it.'];
export const changedWayWords = (name, way) => [agentName(name), ` now connects ${WAY_AT_LENGTH[way]}.`];
export const closedPageWords = (name) => [agentName(name), ': its page is closed.'];
export const otherPageWords = (name) => [agentName(name), ' is in another page of yours.'];
/** Under "For you": what an agent asks shows in its own page alone. */
const PLACE = { open: 'another page of yours. What it proposes waits there.', closed: 'a page that was closed. What it proposes waits there.', none: 'no page yet. What it proposes waits until it does.' };
export const waitsElsewhereWords = (name, page) => [agentName(name), ` belongs to ${PLACE[page]}`];
export const moveQuestion = (name) => ['Move ', agentName(name), ' to this page?'];
export const THIS_PAGE = 'The agent will belong to this page.';

// ---- visitors, where AnnZarro has no sign-in (`agent.visitors`)
export const AS_VISITOR = 'Go on as a visitor';
/** On a locked page where visitors may have none. */
export const OWNER_ONLY = 'Agents are for the person who started this AnnZarro.';
export const VISITORS_AGENTS = `Your agents here belong to this browser. They end ${Math.round(limits.visitorStayS / 60 / 60)} hours after you close AnnZarro.`;
export const TOO_MANY_VISITORS = 'Too many visitors have agents here just now. Try again later, or ask the administrator of this AnnZarro.';
/** In place of the key's field, where the connection is open to everyone on the way. */
export const UNLOCK_ELSEWHERE = 'To unlock it, open AnnZarro on the computer it runs on, through an SSH tunnel, or over HTTPS.';
/** In place of the key's field, where no command gives a key: the setting closes the address the command goes to. */
export const UNLOCK_OFF = `“${commands.unlock}” does not work while the setting agent.entrance is off: only the browser tab that “annzarro start” opens is unlocked. To unlock other pages, turn agent.entrance on and start AnnZarro again.`;
/** To the owner. */
export const VISITORS_MAY = 'Every visitor of this AnnZarro can connect agents (agent.visitors).';

/** To the owner, over the stops: what each reaches is tried in test_agent_level_images.py and test_agent_visitors.py. */
export const NOT_VISITORS = 'Lock, Pause all and Revoke all reach your own agents, not those of visitors.';
export const revokeVisitors = (n) => `Revoke visitors’ agents (${n})`;
export const REVOKE_VISITORS = 'Revoke the agents that visitors have connected here? They are disconnected at once. Yours stay. While agent.visitors is on, visitors can connect new ones at any time.';

// ---- New key
export const NEW_KEY = 'Every agent is disconnected and must be connected again, and this page locks. Do this if somebody may have copied AnnZarro\u2019s files.';

/** What Lock leaves: it ends the pages' access and the levels, not the agents (test_what_lock_ends_and_what_it_leaves_as_the_page_says). */
export const LOCK_LEAVES = 'Agents you allowed can still read, and images set to Always stay so: Pause all or Revoke stops them.';
