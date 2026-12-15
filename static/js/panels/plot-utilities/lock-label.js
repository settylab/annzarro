import { focusedOptionLabel } from './panel-ui-update.js';

/**
 * The column-menu label right after the padlock is clicked: 'Locked cell X'
 * for the cell the axis is now locked to, 'Focused cell Y' for the current
 * focus once unlocked. It used to keep the old wording until the panel was
 * rebuilt from a link.
 * @param {string} dataType - 'obsp' | 'varp' | 'layer'
 * @param {string} plotType - 'cells' | 'genes'
 * @param {Object} axisSettings - {column, locked}
 * @param {string|null} currentFocus
 * @returns {string|null}
 */
export function lockOptionLabel(dataType, plotType, axisSettings, currentFocus) {
  const entity = ((dataType === 'layer' && plotType === 'cells') || dataType === 'varp') ? 'genes' : 'cells';
  const shown = axisSettings.locked ? axisSettings.column : currentFocus;
  return shown ? focusedOptionLabel(entity, shown, !!axisSettings.locked) : null;
}
