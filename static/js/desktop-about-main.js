/**
 * The desktop app's About window (GET /desktop/about, templates/desktop_about.html): the About dialog's content,
 * from the same template and the same fill (utils/about-dialog.js fillAbout), shown as a page of its own.
 * The version arrives with the server's config, so the line is filled now and again when it has.
 */
import { Config } from './config.js';
import { fillAbout } from './utils/about-dialog.js';

const siteName = (document.body.dataset.siteName || '').trim();
const fill = () => fillAbout(document, siteName);
fill();
Config.ready.then(fill);
