/** What a panel type registers for the app's cards: its summary (panels/summaries) and its opened form (panels/schema/opened-form.js). Imported once, by the opener. */
import './summaries/index.js';
import { registerOpenedForm } from '../utils/view-diff.js';
import { openedForm, compareOpened, isKnown, classOf, defaultTitle } from './schema/opened-form.js';
import { labelOf, viewKeyLabel, focusKeys, fillKindOf, tableSourceTypes, leavesOut, isKeyName, keyNamesWith, followsOfAll, switchedBy } from './schema/index.js';
import { registerKeyFacts } from '../utils/url-history.js';

registerOpenedForm({ openedForm, compareOpened, isKnown, classOf, defaultTitle, labelOf, viewKeyLabel, focusKeys, fillKindOf, tableSourceTypes, leavesOut, isKeyName, switchedBy });
// the keys a step compares apart (a zoom, a size that follows its switch): the descriptors' attributes, asked at each use
registerKeyFacts({ zoomKeys: () => keyNamesWith('zoom'), follows: followsOfAll });
