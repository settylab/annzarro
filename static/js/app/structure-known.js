/** The dataset structure the page already holds for `path` (the cache of data-manager.js `getDatasetStructure`), or null: never a request. */
import { Config } from '../config.js';
import { CacheManager } from '../cache-manager.js';

export function structureIfKnown(path) {
    return CacheManager.get(`${Config.API.DATASET_STRUCTURE}?${new URLSearchParams({ dataset_path: path })}`) || null;
}
