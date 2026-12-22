/**
 * The name in a table row sets the focused cell or gene: on a click, and on Enter or Space, since Tab stops on it
 * (role="button", tabindex="0"). It stays a span and is not a button, so its text can still be selected and copied.
 */
import { DataManager } from '../../data-manager.js';

/**
 * @param {object} api the DataTable's API
 * @param {string} entityType 'cells' or 'genes'
 */
export function bindNameFocus(api, entityType) {
    api.on('keydown', '.entity-index-value', function(e) {
        if (e.key !== 'Enter' && e.key !== ' ') return;
        e.preventDefault();
        this.click();
    });
    api.on('click', '.entity-index-value', function() {
        // attr, not .data(): the name is filled in after the row is drawn
        const entity = this.getAttribute('data-entity');
        const token = this.getAttribute('data-token');
        if (entityType === 'cells') {
            if (token && !entity) {
                DataManager.nameOfCell(token).then(name => { if (name) DataManager.setFocusedCell(name); }).catch(() => {});
            } else {
                DataManager.setFocusedCell(entity);
            }
        } else {
            DataManager.setFocusedGene(entity);
        }
    });
}
