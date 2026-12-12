/** What a panel type registers for the app's cards: its summary (panels/summaries) and its opened form (panels/schema/opened-form.js). Imported once, by the opener. */
import './summaries/index.js';
import { registerOpenedForm } from '../utils/view-diff.js';
import { openedForm, compareOpened, classOf, defaultTitle } from './schema/opened-form.js';

registerOpenedForm({ openedForm, compareOpened, classOf, defaultTitle });
