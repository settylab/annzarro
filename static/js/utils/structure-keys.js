/**
 * Key lists derived from /data/dataset_structure, shared by the plot axis
 * menus and the table column menus so both offer the same sources.
 */

function _asList(keys) {
    if (!keys) return [];
    return Array.isArray(keys) ? keys : Object.keys(keys);
}

/**
 * The matrices offered under "layer": X first (when the dataset has X and no
 * layer is itself named X), then the layers.
 *
 * X used to be missing, so a deep link {type: 'layer', key: 'X'} fell back
 * to the first layer without a word. The server reads layer 'X' as X.
 * @param {Object} structure
 * @returns {string[]}
 */
export function layerKeys(structure) {
    const layers = _asList(structure?.layers?.details?.keys || structure?.layers?.keys);
    const hasX = !!(structure?.X && (structure.X.available || structure.X.shape));
    return hasX && !layers.includes('X') ? ['X', ...layers] : layers;
}

/**
 * Whether `key` names anything in the dataset (any obs/var column, obsm,
 * varm, obsp, varp or layer key, or X). Used to tell a key that is missing
 * from the dataset (worth telling the user) from one that belongs to another
 * source type (the user just switched the type menu).
 * @param {Object} structure
 * @param {string} key
 * @returns {boolean}
 */
export function keyExistsInStructure(structure, key) {
    if (!structure || !key) return false;
    const lists = [
        structure.obs?.columns || Object.keys(structure.obs || {}),
        structure.var?.columns || Object.keys(structure.var || {}),
        _asList(structure.obsm?.keys), Object.keys(structure.obsm?.dataframes || {}),
        _asList(structure.varm?.keys), Object.keys(structure.varm?.dataframes || {}),
        _asList(structure.obsp?.keys), _asList(structure.varp?.keys),
        layerKeys(structure)
    ];
    return lists.some(list => Array.isArray(list) && list.includes(key));
}

/**
 * Whether the dataset's structure says, without doubt, that `key` is not a
 * `type` source in it: an obs or var column, an obsm or varm key. False when
 * the structure is unknown or does not list that kind (the server then
 * decides), and for the other types.
 * @param {Object} structure
 * @param {string} type
 * @param {string} key
 * @returns {boolean}
 */
export function sourceKeyMissing(structure, type, key) {
    if (!structure || !key) return false;
    let list = null;
    if (type === 'obs' || type === 'var') list = structure[type]?.columns;
    else if (type === 'obsm' || type === 'varm') {
        const frames = structure[type]?.dataframes;
        list = frames ? Object.keys(frames) : null;
    }
    return Array.isArray(list) && !list.includes(key);
}

/**
 * Column names of an obsm / varm entry in menu order. Above 10 names they are sorted by `localeCompare` (the rule of every key menu);
 * but a plain array's columns are the integers 0, 1, 2, ..., and as text those sort 0, 1, 10, 11, ..., 2. When every name is a plain
 * non-negative integer they are ordered as numbers; any other set (a dataframe's own names) keeps the text rule, and 10 or fewer stay as stored.
 * @param {string[]} columns
 * @returns {string[]}
 */
export function sortColumnNames(columns) {
    if (columns.length <= 10) return columns;
    if (columns.every((c) => /^(0|[1-9]\d*)$/.test(c))) return [...columns].sort((a, b) => Number(a) - Number(b));
    return [...columns].sort((a, b) => a.localeCompare(b));
}
