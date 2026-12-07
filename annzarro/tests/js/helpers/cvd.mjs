/**
 * The colour-blind check the palette tests share (Machado, Oliveira, Fernandes 2009, severity 1.0, in linear light; distance
 * is OKLab times 100, the bar of utils/palettes.js CHECKED_MIN_DISTANCE). Used by palettes.test.mjs and colour-info.test.mjs.
 */
const P = await import('../../../../static/js/utils/palettes.js');

export const SIM = {
    protan: [[0.152286, 1.052583, -0.204868], [0.114503, 0.786281, 0.099216], [-0.003882, -0.048116, 1.051998]],
    deutan: [[0.367322, 0.860646, -0.227968], [0.280085, 0.672501, 0.047413], [-0.01182, 0.04294, 0.968881]],
    tritan: [[1.255528, -0.076749, -0.178779], [-0.078411, 0.930809, 0.147602], [0.004733, 0.691367, 0.3039]],
};
const lin = (v) => { const c = v / 255; return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; };
const rgb = (hex) => [1, 3, 5].map((i) => lin(parseInt(hex.slice(i, i + 2), 16)));
export const lab = (hex, kind) => {
    let c = rgb(hex);
    if (kind) c = SIM[kind].map((row) => Math.min(1, Math.max(0, row[0] * c[0] + row[1] * c[1] + row[2] * c[2])));
    return P.oklabOfLinear(c);
};
export const dist = (a, b, kind) => P.deltaE(lab(a, kind), lab(b, kind));
export function minimum(colours, kind) {
    let m = Infinity;
    for (let i = 0; i < colours.length; i++) for (let j = i + 1; j < colours.length; j++) m = Math.min(m, dist(colours[i], colours[j], kind));
    return m;
}
export const adjacent = (colours, kind) => colours.slice(1).reduce((m, c, i) => Math.min(m, dist(colours[i], c, kind)), Infinity);
