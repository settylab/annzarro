"""Emptying the server's caches: the one routine behind ``POST /cache/reset`` and the admin page's "Clear cache"."""

from ..core import zarr_reader, h5ad_reader_obj
from ..core import name_index
from ..core import categories as category_rules
from ..core import freshness
from ..core import moments_cache
from . import listing_probes


def reset_all(dataset_path=None):
    """Clear the caches of ``dataset_path``, or of every dataset when it is None.

    Both readers: the h5ad reader keeps its own result cache (it opens the
    file per read and holds no handle), and resetting the zarr reader alone
    served an .h5ad's old reads until a restart. The name search index is a
    cache too, so a reset must rebuild it. Returns the zarr reader's result
    with ``cache_config`` added.
    """
    result = zarr_reader.clear_cache(dataset_path=dataset_path)
    h5ad_reader_obj.clear_cache(dataset_path=dataset_path)
    name_index.clear(dataset_path)
    from ..agent import names_cache
    names_cache.clear(dataset_path)             # the cell and gene names a check keeps (under the same memory budget)
    category_rules.clear_rankings(dataset_path)
    listing_probes.CACHE.remove(dataset_path)    # the listing's counts of the store, in memory and in the cache folder
    moments_cache.clear(dataset_path)           # the reference files (z-score mean of a group): summed again on the next ask
    # A new generation: the ETags change (an in-place chunk write kept the old
    # ones, so the browser was answered 304 with its old body), and every other
    # process, each gunicorn worker, drops its cached reads of the dataset on
    # its next request.
    freshness.bump(dataset_path, reason="cache_reset")
    if dataset_path is None:
        from flask import current_app, has_app_context
        if has_app_context():
            from . import text_index
            text_index.invalidate(current_app.config)      # the keeper revalidates it; the index stays
    result["cache_config"] = {
        "cache_enabled": zarr_reader.enable_caching,
        "cache_memory_mb": zarr_reader.max_memory_mb,
        "cache_dataset_limit": zarr_reader.cache_limit,
    }
    return result
