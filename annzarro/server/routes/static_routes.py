"""
Static file routes for the Annzarro server.

This module contains routes for serving static files for the web UI.
"""

import os
import logging
from pathlib import Path
from .. import access
from flask import send_file, send_from_directory, current_app as app, make_response, render_template

logger = logging.getLogger(__name__)

def register_static_routes(app, api_version):
    """
    Register static file routes with the Flask app.
    
    Args:
        app: Flask application instance
        api_version: API version string
    """
    
    def render_index(stage=False):
        """index.html with the Content-Security-Policy this requester's policy allows (policy/csp.py),
        carrying the requester's CSRF token when login is on (csrf.py). The CSP makes the page
        no-store and Vary: Cookie, as it must be for a page that is the requester's own."""
        from ..policy import csp
        from .. import csrf, permissions, share_links
        from ..core import is_logged_in
        from ..policy import agents
        from .. import static_versions
        guest = access.guest() is not None
        token = share_links.csrf_token() if guest else csrf.csrf_token() if app.config.get("auth_enabled", False) and is_logged_in() else ""
        import_map = static_versions.import_map_text()   # None with static_cache: revalidate
        map_hash = static_versions.csp_hash(import_map) if import_map else None
        page = render_template(
            "index.html",
            app_name=app.config.get("app_name", "AnnZarro"),
            project_description=app.config.get("project_description", "Zarr-based AnnData Visualization"),
            csrf_token=token,
            stage=stage,
            stage_csp=csp.stage_policy(map_hash),
            guest=guest,
            agents_on=not guest and "annzarro_agent" in app.extensions and not agents.turned_off(app.config),      # not merely configured: they can be off at start
            agents_blocked=not guest and "annzarro_agent_problem" in app.extensions and not agents.turned_off(app.config),
            import_map=import_map,
        )
        user = permissions.current_user()[0]
        return csp.apply(app.make_response(page), app.extensions.get("annzarro_policy"), user, app_page=True, framed_by_self=stage,
                         inline_script_hash=map_hash)

    # the agent blueprint's stage document is this page with the stage flag (server/agent/stage.py)
    app.extensions["annzarro_render_index"] = render_index

    @app.route("/", defaults={"path": ""})
    @app.route("/<path:path>")
    @access.gate("public", guest=True)
    def serve_static(path: str):
        """
        Serve static files for the web UI.
        
        This function handles all non-API routes and serves static files from the configured
        static directory or the repository root by default. It makes the Flask server act 
        as both an API server and a static file server, eliminating the need for a separate
        frontend server.
        
        Args:
            path: Path to the requested file
            
        Returns:
            Flask response
        """
        from annzarro.server.core import require_auth
        
        # Skip API routes - they will be handled by the API endpoints
        if path.startswith(f"api/{api_version}") or path.startswith(f"api"):
            return {"error": "Not found"}, 404
            
        # Authentication check for static files except login page
        if path != "login" and app.config.get("auth_enabled", False):
            # Import functions rather than decorating to avoid circular import
            from annzarro.server.core import is_logged_in, login_required_response
            if not is_logged_in() and access.guest() is None:
                if path in ("", "index.html"):
                    from ..share_routes import over
                    page = over()
                    if page:
                        return page
                logger.warning(f"Unauthenticated access attempt to /{path}")
                return login_required_response()
        
        # Get static directory from config
        static_dir = app.config.get("static_dir")
        
        if not static_dir:
            # The frontend's own static directory. NOT the directory above the
            # package: in a checkout that is the repository (configs, source),
            # in a pip install it is site-packages (every installed package).
            from annzarro.utils.paths import frontend_dir
            static_dir = frontend_dir("static")
        
        # Normalize the path
        static_dir = os.path.abspath(static_dir)
        logger.debug(f"Serving static content from: {static_dir}")
        
        # Security check - reject paths trying to access hidden files or directories
        if path.startswith('.') or '/..' in path or '/.' in path:
            logger.warning(f"Blocked access attempt to hidden path: {path}")
            return {"error": "Access denied"}, 403
            
        # If path is empty or a directory, render index template
        full_path = os.path.join(static_dir, path)
        if not path or (os.path.exists(full_path) and os.path.isdir(full_path)):
            logger.debug(f"Rendering index.html template")
            return render_index()
        
        # Check if the file exists and isn't in a protected location
        if os.path.exists(full_path) and os.path.isfile(full_path):
            # Additional security check - prevent access to sensitive files
            relative_path = os.path.relpath(full_path, static_dir)
            if (relative_path.startswith('.') or
                '/..' in relative_path or 
                '/.' in relative_path or
                'users.json' in relative_path.lower() or
                'config/auth/' in relative_path or
                '/auth/' in relative_path):
                logger.warning(f"Blocked access attempt to restricted file: {relative_path}")
                return {"error": "Access denied"}, 403
                
            logger.debug(f"Serving file: {full_path}")
            try:
                return send_from_directory(static_dir, path)
            except Exception as e:
                logger.error(f"Error serving file {path}: {e}")
                return {"error": "Error serving file"}, 500
        else:
            # Special case for source maps - just return 204 No Content to prevent console errors
            if path.endswith('.map'):
                logger.debug(f"Source map requested but not found: {path}, returning empty response")
                return '', 204
                
            # File not found - for single page apps, render the index template for client-side routing
            logger.debug(f"File not found: {full_path}, rendering index.html template for client-side routing")
            return render_index()