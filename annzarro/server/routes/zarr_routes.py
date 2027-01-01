"""
Zarr-specific routes for the Annzarro server.

This module contains routes for zarr-specific operations like dataset metadata,
zarr uploads, and zarr URL validation.
"""

import os
import logging
from pathlib import Path
from flask import jsonify, request, current_app as app

from .. import access, cache_reset, permissions
from ...core import zarr_reader, h5ad_reader_obj
from ...core import name_index
from ...core import categories as category_rules
from ...core import freshness, moments_cache
from ...core import axis_length
from ...core.zarr_reader import consolidated_staleness, consolidated_notice, ZarrFormatError
from ...core.read_guard import ReadTooLargeError, ReadBusyError
from ...core.user_error import client_text

logger = logging.getLogger(__name__)

def _audit_clear(dataset_path):
    """Record an admin's cache reset; a server without login has no audit log."""
    if not app.config.get("auth_enabled"):
        return
    try:
        from ..admin import audit
        audit.record("cache.clear", dataset_path)
    except Exception:
        logger.exception("Could not write the audit record of a cache reset")


def _names_sample(frame, n=10):
    """The first ``n`` names of an obs or var table, as strings.

    The index is the member the table's ``_index`` attribute names (``_index`` when it has none). It is a plain array,
    or a group (a categorical or a nullable string array), which only the reader can decode: indexing a group with a
    slice failed this route with a 500."""
    name = frame.attrs.get('_index', '_index')
    if isinstance(name, bytes):
        name = name.decode('utf-8')
    if name not in frame:
        axis_length.numbered(frame, frame.path.strip('/'))
        return [str(i) for i in range(n)]          # no index: named by position, as everywhere else
    node = frame[name]
    if hasattr(node, 'keys'):
        values = zarr_reader._get_categorical_values(node, list(range(n))) if n else []
    else:
        values = node[:n]
    return [str(x) for x in list(values)[:n]]


def _zarr_only(dataset_path):
    """The reply of an address that reads zarr stores, asked for an .h5ad file; None for anything else."""
    if not (str(dataset_path).lower().endswith(".h5ad") and os.path.isfile(dataset_path)):
        return None
    return jsonify({"error": "This address reads zarr stores only, not .h5ad files.", "reason": "unsupported_type"}), 400


def register_zarr_routes(app, api_version):
    """
    Register zarr-specific routes with the Flask app.
    
    Args:
        app: Flask application instance
        api_version: API version string
    """
    
    @app.route(f"/api/{api_version}/cache/info", methods=["GET"])
    @access.gate("admin")
    def get_cache_info():
        """
        Get information about the current cache state.
        
        Returns:
            JSON response with cache information
        """
        if not permissions.may_see_server_details(app.config):
            return jsonify({
                "status": "error",
                "reason": "admin_only",
                "message": "Only an admin can see the cache of this server.",
            }), 403
        try:
            # Get cache info
            result = zarr_reader.get_cache_info()
            return jsonify(result)
        except Exception as e:
            logger.error(f"Error getting cache info: {str(e)}")
            return jsonify({
                "status": "error", 
                "message": "Failed to get cache info"
            }), 500
            
    @app.route(f"/api/{api_version}/cache/reset", methods=["POST"])
    @access.gate("admin")
    def reset_cache():
        """
        Reset the zarr reader cache.
        
        Query parameters:
            dataset_path: Optional dataset path to clear from cache.
                       If not provided, clears the entire cache.
        
        Returns:
            JSON response with cache reset result

        On a hosted server only an admin may do this: the cache is shared by
        every user, and emptying it on demand makes every open session re-read
        its data from disk. A hosted server with login disabled has no admins,
        so nobody may (restart it to empty the cache). The frontend's refresh
        button tolerates the 403.
        """
        from ..confinement import is_hosted
        from .. import permissions
        if is_hosted(app.config):
            _, is_admin = permissions.current_user()
            if not is_admin:
                return jsonify({
                    "status": "error",
                    "reason": "admin_only",
                    "message": "Only an admin can reset the shared cache on this server.",
                }), 403
        try:
            # Get optional dataset_path query parameter
            dataset_path = request.args.get('dataset_path', None)
            
            result = cache_reset.reset_all(dataset_path)
            _audit_clear(dataset_path)

            # Return result as JSON
            return jsonify(result)
        except Exception as e:
            logger.error(f"Error clearing cache: {str(e)}")
            return jsonify({
                "status": "error", 
                "message": "Failed to clear cache"
            }), 500
    
    def _refresh_interval(dataset_path):
        """``(seconds, large)``: the interval between two walks of the dataset for this requester, and
        ``(limit, cells)`` when the large-dataset interval applies (a non-admin on a shared server, a dataset over
        ``limits.refresh_large_cells``), else None. An admin, and any user of a local server, keep
        ``server.refresh_min_interval_s``."""
        from ... import core
        from ...core import cost_limits
        from ..confinement import is_hosted
        from .. import permissions
        base = float(app.config.get("refresh_min_interval_s", 10))
        if not is_hosted(app.config) or permissions.current_user()[1]:
            return base, None
        try:
            cells = int((core.get_reader(dataset_path).get_metadata(dataset_path) or {}).get("shape", (0,))[0])
        except Exception as exc:                     # an unreadable store: the plain interval, the walk reports it
            logger.debug(f"Refresh: cell count of {dataset_path} unknown: {exc}")
            return base, None
        most = cost_limits.get("refresh_large_cells")
        if cells <= most:
            return base, None
        return max(base, float(cost_limits.get("refresh_min_interval_large_s"))), (most, cells)

    @app.route(f"/api/{api_version}/data/refresh", methods=["POST"])
    @access.gate("dataset")
    def refresh_dataset():
        """Check a dataset against the disk and serve its changes from now on.

        Query parameters:
            dataset_path: the dataset to check (required).
            after: from an earlier ``scheduled`` answer: return the result of
                the first walk that started at or after it.

        Never waits for the rate limit (issue #83): inside
        ``server.refresh_min_interval_s`` it schedules one walk at the
        interval's end and answers at once ``status: "scheduled"`` with
        ``after`` and ``retry_after_s``; the client asks again with ``after``.

        Open to every user who may read the dataset, unless ``dataset.refresh`` says otherwise (server/refresh_policy.py:
        ``off`` refuses everyone, ``admins`` refuses the rest; a refused request walks nothing and schedules nothing),
        unlike cache/reset: it
        walks the store's files (core/freshness.py ``revalidate``) and always
        starts a new generation, whether or not the walk saw a change, so
        every server process then reads the store afresh (a store whose
        chunks were overwritten in place looks unchanged to the walk). The
        interval limit is what keeps one user from making every other user
        read again at will. A hosted server's non-admins could not
        see a change until a restart, and an admin's reset reached one
        gunicorn worker.
        """
        dataset_path = request.args.get("dataset_path")
        if not dataset_path:
            return jsonify({"error": "dataset_path parameter is required"}), 400
        from ...core import get_reader
        try:
            get_reader(dataset_path)
        except FileNotFoundError:
            return access.not_found(dataset_path)
        except (ValueError, PermissionError, ImportError) as exc:
            return jsonify({"error": client_text(exc, "The dataset cannot be opened")}), 400
        from .. import refresh_policy
        refused = refresh_policy.refusal_for_request(app.config)
        if refused:
            return jsonify({"error": refused[1], "message": refused[1], "reason": refused[0],
                            "key": refresh_policy.KEY}), 403
        after = request.args.get("after")
        try:
            after = float(after) if after not in (None, "") else None
        except ValueError:
            return jsonify({"error": f"after must be a number, got {after!r}", "reason": "bad_after"}), 400
        interval, large = _refresh_interval(dataset_path)
        result = freshness.revalidate(
            dataset_path, min_interval_s=interval,
            inspect=lambda: {"consolidated_stale": consolidated_staleness(dataset_path),
                             **moments_cache.inspect(dataset_path)}, after=after)
        if result.get("status") == "scheduled":
            result["message"] = f"This dataset was refreshed a moment ago. It is read again in {result['retry_after_s']:g} s."
        if large and result.get("status") == "scheduled":
            result["message"] = (f"This dataset has more than {large[0]:,} cells, so a Refresh of it is limited to "
                                 f"once every {interval:g} s for each dataset. It runs in "
                                 f"{result['retry_after_s']:g} s.")
        stale = result.pop("consolidated_stale", None)
        moved = result.pop("moments_stale", None)
        if moved:
            result["reference_stale"] = moved           # layers whose reference file no longer matches the chunks on disk
        if stale and result.get("changed"):
            logger.warning(f"Refresh of {dataset_path}: the consolidated metadata (.zmetadata / zarr.json listing) "
                           f"is out of date ({stale}); reading the store from its own metadata files instead.")
        return jsonify({**result, "result": "success", "dataset_path": dataset_path,
                        "consolidated_metadata": consolidated_notice(stale)})

    @app.route(f"/api/{api_version}/datasets/<path:dataset_path>/info", methods=["GET"])
    @access.gate("dataset")
    def get_dataset_metadata(dataset_path: str):
        """
        Get metadata for a dataset by path without loading it into memory.
        This is the stateless way to get dataset information.
        
        Args:
            dataset_path: Path to the dataset
            
        Returns:
            JSON response with dataset metadata
        """
        try:
            # Use the stateless approach to get dataset info
            # Use direct file access without maintaining state
            root, metadata = zarr_reader.open_dataset_by_path(dataset_path, use_cache=True)
            
            # Format response with basic info
            shape = metadata.get('shape', (0, 0))
            info = {
                "path": dataset_path,
                "name": Path(dataset_path).stem.replace("_", " ").title(),
                "shape": shape,
                "n_obs": shape[0] if len(shape) > 0 else 0,
                "n_vars": shape[1] if len(shape) > 1 else 0,
                "has_obs": metadata.get("has_obs", False),
                "has_var": metadata.get("has_var", False),
                "has_obsm": metadata.get("has_obsm", False),
                "has_varm": metadata.get("has_varm", False),
                "has_layers": metadata.get("has_layers", False),
                "has_uns": metadata.get("has_uns", False),
                "obs_columns": metadata.get("obs_columns", []),
                "var_columns": metadata.get("var_columns", []),
                "layers": metadata.get("layers", {})
            }
            
            # Add embeddings (obsm) information
            embeddings = metadata.get("embeddings", [])
            info["embeddings"] = embeddings
            
            # Add detailed obsm information
            if metadata.get("has_obsm", False) and "obsm" in root:
                obsm_info = {}
                for key in root["obsm"].keys():
                    try:
                        shape = root["obsm"][key].shape
                        dtype = str(root["obsm"][key].dtype)
                        obsm_info[key] = {"shape": shape, "dtype": dtype}
                    except Exception as e:
                        logger.warning(f"Error getting shape for obsm/{key}: {e}")
                info["obsm_details"] = obsm_info
                
            # Add obsm_dataframes information
            if "obsm_dataframes" in metadata:
                info["obsm_dataframes"] = metadata.get("obsm_dataframes", {})
            
            # Add detailed varm information
            if metadata.get("has_varm", False) and "varm" in root:
                varm_info = {}
                for key in root["varm"].keys():
                    try:
                        shape = root["varm"][key].shape
                        dtype = str(root["varm"][key].dtype)
                        varm_info[key] = {"shape": shape, "dtype": dtype}
                    except Exception as e:
                        logger.warning(f"Error getting shape for varm/{key}: {e}")
                info["varm_details"] = varm_info
                
            # Add varm_dataframes information
            if "varm_dataframes" in metadata:
                info["varm_dataframes"] = metadata.get("varm_dataframes", {})
            
            # Add detailed layers information
            if metadata.get("has_layers", False) and "layers" in root:
                layers_info = {}
                for key in root["layers"].keys():
                    try:
                        shape = root["layers"][key].shape
                        dtype = str(root["layers"][key].dtype)
                        layers_info[key] = {"shape": shape, "dtype": dtype}
                    except Exception as e:
                        logger.warning(f"Error getting shape for layers/{key}: {e}")
                info["layers_details"] = layers_info
                
            # Add detailed obsp information
            if metadata.get("has_obsp", False) and "obsp" in root:
                obsp_info = {}
                for key in root["obsp"].keys():
                    try:
                        shape = root["obsp"][key].shape
                        dtype = str(root["obsp"][key].dtype)
                        obsp_info[key] = {"shape": shape, "dtype": dtype}
                    except Exception as e:
                        logger.warning(f"Error getting shape for obsp/{key}: {e}")
                info["obsp_details"] = obsp_info
                
            # Add detailed varp information
            if metadata.get("has_varp", False) and "varp" in root:
                varp_info = {}
                for key in root["varp"].keys():
                    try:
                        shape = root["varp"][key].shape
                        dtype = str(root["varp"][key].dtype)
                        varp_info[key] = {"shape": shape, "dtype": dtype}
                    except Exception as e:
                        logger.warning(f"Error getting shape for varp/{key}: {e}")
                info["varp_details"] = varp_info
                
            # Get sample obs and var names if available
            n_obs, n_vars = info["n_obs"], info["n_vars"]       # (the loops above reuse the name ``shape``)
            if metadata.get("has_obs", False) and 'obs' in root:
                names = _names_sample(root['obs'], min(10, int(n_obs)))
                if names is not None:
                    info["obs_names_sample"] = names

            if metadata.get("has_var", False) and 'var' in root:
                names = _names_sample(root['var'], min(10, int(n_vars)))
                if names is not None:
                    info["var_names_sample"] = names
            
            return jsonify(info)
        except ValueError as e:
            # Handle validation errors with a 400 Bad Request
            error_message = client_text(e, "The dataset cannot be opened")
            logger.warning(f"Invalid dataset path: {dataset_path}: {error_message}")
            return jsonify({
                "error": "Invalid dataset path", 
                "message": error_message, 
                "path": dataset_path,
                "status": "error"
            }), 400
        except RuntimeError as e:
            # Handle operational errors with a 500 Internal Server Error
            error_message = "Failed to process dataset"
            logger.error(f"Error processing dataset: {dataset_path}: {e}")
            return jsonify({
                "error": "Failed to process dataset",
                "message": error_message,
                "path": dataset_path,
                "status": "error"
            }), 500
        except Exception as e:
            # Handle unexpected errors
            error_message = "Failed to get dataset metadata"
            logger.error(f"Unexpected error getting dataset metadata for {dataset_path}: {e}")
            return jsonify({
                "error": "Failed to get dataset metadata",
                "message": error_message,
                "path": dataset_path,
                "status": "error"
            }), 500
    
    @app.route(f"/api/{api_version}/zarr/to_anndata", methods=["GET"])
    @access.gate("dataset")
    def get_anndata_structure():
        """
        Convert a zarr dataset to an AnnData-like structure.
        
        Query parameters:
            dataset_path: Path to the dataset.
            
        Returns:
            JSON response with AnnData-like structure
        """
        dataset_path = request.args.get("dataset_path")
        
        if not dataset_path:
            return jsonify({"error": "dataset_path parameter is required"}), 400
            
        if _zarr_only(dataset_path):
            return _zarr_only(dataset_path)

        try:
            # Use direct zarr access for stateless operation
            root, metadata = zarr_reader.open_dataset_by_path(dataset_path, use_cache=True)
            
            # Extract data based on AnnData structure
            result = zarr_reader.get_anndata_structure(root, metadata)
            
            # Add dataset path to response
            result["dataset_path"] = dataset_path
            
            return jsonify(result)
        except Exception as e:
            if isinstance(e, ZarrFormatError):
                return jsonify({"error": str(e), "reason": "unsupported_type"}), 400
            if access.missing_store(dataset_path):
                return access.not_found(dataset_path)
            logger.error(f"Error getting AnnData structure for {dataset_path}: {e}")
            return jsonify({"error": "Failed to get AnnData structure"}), 500
    
    @app.route(f"/api/{api_version}/zarr/url", methods=["GET"])
    @access.gate("remote")
    def validate_zarr_url():
        """
        Validate a remote zarr URL.
        
        Query parameters:
            url: URL to validate.
            
        Returns:
            JSON response with validation result
        """
        url = request.args.get("url")
        
        if not url:
            return jsonify({"error": "url parameter is required"}), 400
            
        try:
            # Check if URL is a valid zarr archive
            valid, message = zarr_reader.validate_zarr_url(url)
            
            return jsonify({
                "valid": valid,
                "message": message,
                "url": url
            })
        except Exception as e:
            logger.error(f"Error validating zarr URL {url}: {e}")
            return jsonify({
                "valid": False,
                "message": "Error validating URL",
                "url": url
            }), 500
            
    @app.route(f"/api/{api_version}/datasets/<path:dataset_path>/uns/structure", methods=["GET"])
    @access.gate("dataset")
    def get_uns_structure(dataset_path: str):
        """
        Get the structure of the uns section including keys and encoding types.
        
        Args:
            dataset_path: Path to the dataset
            
        Returns:
            JSON response with uns structure
        """
        try:
            # Use the stateless approach to get dataset info
            root, metadata = zarr_reader.open_dataset_by_path(dataset_path, use_cache=True)
            
            # Check if dataset has uns
            if not metadata.get("has_uns", False):
                return jsonify({
                    "error": "Dataset does not have uns data"
                }), 404
                
            # Get uns structure with encoding types
            uns_structure = zarr_reader.get_uns_structure(dataset_path=dataset_path)
            
            return jsonify({
                "dataset_path": dataset_path,
                "uns_structure": uns_structure
            })
        except ValueError as e:
            logger.error(f"Cannot open dataset {dataset_path}: {e}")
            return jsonify({"error": "Cannot open dataset", "reason": "unsupported_type"}), 400
        except Exception as e:
            logger.error(f"Error getting uns structure for {dataset_path}: {e}")
            return jsonify({"error": "Failed to get uns structure"}), 500
            
    @app.route(f"/api/{api_version}/datasets/uns/<path:uns_key>", methods=["GET"])
    @access.gate("dataset")
    def get_uns_data(uns_key: str):
        """
        Get data from the uns section.
        
        Path parameters:
            uns_key: Key in uns to get
            
        Query parameters:
            dataset_path: Path to the dataset
            
        Returns:
            JSON response with uns data
        """
        # Get dataset_path from query parameters
        dataset_path = request.args.get("dataset_path")
        
        if not dataset_path:
            return jsonify({"error": "dataset_path parameter is required"}), 400
            
        if _zarr_only(dataset_path):
            return _zarr_only(dataset_path)

        try:
            # Use the stateless approach to get dataset info
            root, metadata = zarr_reader.open_dataset_by_path(dataset_path, use_cache=True)
            
            # Check if dataset has uns
            if not metadata.get("has_uns", False):
                return jsonify({
                    "error": "Dataset does not have uns data"
                }), 404
                
            # Skip the key existence check and let get_uns handle missing keys
                
            # Get the uns data
            data = zarr_reader.get_uns(uns_key, dataset_path=dataset_path)
            
            return jsonify({
                "dataset_path": dataset_path,
                "uns_key": uns_key,
                "data": data
            })
        except KeyError as e:
            return jsonify({"error": client_text(e, "Key not found"), "reason": "key_not_found"}), 404
        except (ReadTooLargeError, ReadBusyError):
            raise        # the app's handlers answer 413 read_too_large / 503 read_busy
        except Exception as e:
            if isinstance(e, ZarrFormatError):
                return jsonify({"error": str(e), "reason": "unsupported_type"}), 400
            if access.missing_store(dataset_path):
                return access.not_found(dataset_path)
            logger.error(f"Error getting uns data for {dataset_path}/{uns_key}: {e}")
            return jsonify({"error": "Failed to get uns data"}), 500
        
    @app.route(f"/api/{api_version}/datasets/<path:dataset_path>/uns/<path:uns_key>", methods=["GET"])
    @access.gate("dataset")
    def get_uns_data_alt(dataset_path: str, uns_key: str):
        """
        Alternative route for getting data from the uns section.
        This maintains backward compatibility with the path-based approach.
        
        Args:
            dataset_path: Path to the dataset
            uns_key: Key in uns to get
            
        Returns:
            JSON response with uns data
        """
        if _zarr_only(dataset_path):
            return _zarr_only(dataset_path)

        try:
            # Use the stateless approach to get dataset info
            root, metadata = zarr_reader.open_dataset_by_path(dataset_path, use_cache=True)
            
            # Check if dataset has uns
            if not metadata.get("has_uns", False):
                return jsonify({
                    "error": "Dataset does not have uns data"
                }), 404
                
            # Skip the key existence check and let get_uns handle missing keys
                
            # Get the uns data
            data = zarr_reader.get_uns(uns_key, dataset_path=dataset_path)
            
            return jsonify({
                "dataset_path": dataset_path,
                "uns_key": uns_key,
                "data": data
            })
        except KeyError as e:
            return jsonify({"error": client_text(e, "Key not found"), "reason": "key_not_found"}), 404
        except (ReadTooLargeError, ReadBusyError):
            raise        # the app's handlers answer 413 read_too_large / 503 read_busy
        except Exception as e:
            if isinstance(e, ZarrFormatError):
                return jsonify({"error": str(e), "reason": "unsupported_type"}), 400
            logger.error(f"Error getting uns data for {dataset_path}/{uns_key}: {e}")
            return jsonify({"error": "Failed to get uns data"}), 500