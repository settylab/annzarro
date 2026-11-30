/**
 * Plot Options fields that more than one kind offers, declared once (plot unification M2; design 3.1, P-B). A kind registers
 * a group's fields in the section of its own pop-over (`registerPanelFields`), so the user sees one control in either panel.
 */
import { VOCABULARY } from '../../utils/vocabulary.js';
import { drawnIn3d } from './options-schema.js';

const W = VOCABULARY.view3d.labels;
const in3d = (config, kind, env) => drawnIn3d(config, env);

/**
 * The 3D labels' five fields: Label side, justification, rotation, angle and padding (stored under `labels3d`, each absent at its
 * default; read by utils/scene-3d.js `labelOptions3d`, cleaned by `cleanLabels3d`). Shown in 3D only.
 * @param {string} section - the section of the pop-over they stand in ('axes' in the Cell-Gene Plot, 'panel:view3d' in the Count Plot)
 */
export function labels3dFields(section) {
    return [
        { id: 'labels3dSide', section, type: 'select', path: 'labels3d.side', label: W.side, dflt: 'auto', when: in3d,
            choices: [['auto', W.sides.auto], ['fixed', W.sides.fixed]], help: W.sideHelp },
        { id: 'labels3dJustify', section, type: 'select', path: 'labels3d.justify', label: W.justify, dflt: 'auto', when: in3d,
            choices: ['auto', 'left', 'right', 'center'].map((v) => [v, W.justifies[v]]) },
        { id: 'labels3dRotation', section, type: 'select', path: 'labels3d.rotation', label: W.rotation, dflt: 'horizontal', when: in3d,
            choices: ['horizontal', 'along', 'across', 'xvertical', 'angle'].map((v) => [v, W.rotations[v]]) },
        { id: 'labels3dAngle', section, type: 'number', path: 'labels3d.angle', label: W.angle, dflt: 0, min: -90, max: 90, step: 5,
            when: (c, kind, env) => in3d(c, kind, env) && !!c.labels3d && c.labels3d.rotation === 'angle' },
        { id: 'labels3dPadding', section, type: 'number', path: 'labels3d.padding', label: W.padding, dflt: 4, min: 0, max: 40, step: 1, when: in3d }
    ];
}
