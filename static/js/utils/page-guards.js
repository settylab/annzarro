/**
 * What the app page installs once, before it starts: the answers to the server changing under an open tab.
 *
 * - the login expiring (utils/session-expiry.js): back to the login page, and back to this view afterwards; a guest's link ending (utils/guest.js);
 * - the server being updated (utils/build-watch.js): a notice with a Reload button.
 *
 * @param {Object} options
 * @param {string} options.root - the mount point ("" or "/explore")
 * @param {function(): (string|Promise<string>)} options.currentViewUrl - the share link of the view
 */
import { installSessionExpiryHandler } from './session-expiry.js';
import { installBuildWatch } from './build-watch.js';
import { installGuestPage, isGuest } from './guest.js';

export function installPageGuards({ root, currentViewUrl }) {
    if (isGuest()) installGuestPage();
    else installSessionExpiryHandler({ root, currentViewUrl });
    installBuildWatch({ root });
}
