/**
 * What the page knows about where it is running, for the words of the panel set dialogs (utils/set-places.js): the desktop
 * app or a server, login or not, a restricted user, session-only storage. One holder, set once the page has asked the
 * server (main.js) and read by every card and heading when it is drawn, so no card has to be handed the facts. Whether it is
 * the desktop app is known from the start (host-words.js): the welcome page's list may be drawn before the server's answer,
 * and stays as drawn. The rest is the plain case until then ("anyone who can open this site").
 */
import { placeTexts, cardTexts } from './set-places.js';
import { isDesktop } from './host-words.js';

let facts = { desktop: isDesktop() };

/** Replace the facts (or add to them): `{desktop, login, restricted, persistent, datasetLabel, username, autosave}`. */
export function setPlaceFacts(next) {
    facts = { ...facts, ...next };
}

/** The facts now. */
export function getPlaceFacts() {
    return { ...facts };
}

/** `placeTexts` for the facts now. */
export function currentPlaceTexts() {
    return placeTexts(facts);
}

/** `cardTexts` for the facts now. */
export function currentCardTexts() {
    return cardTexts(placeTexts(facts));
}
