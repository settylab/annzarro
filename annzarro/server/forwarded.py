"""Whether a request came through a reverse proxy, known without believing what the proxy's headers say.

With ``server.proxy_count`` of 1 or more the app reads the headers (core.py: ProxyFix). With 0 it believes none, but two answers depend on
there having been one: /metrics and the RAM of "this computer" are for a visitor on this computer, and a proxy on it makes everybody look
like one."""

#: Headers a reverse proxy adds. Without a trusted proxy the address that reached us is the proxy's.
HEADERS = ("X-Forwarded-For", "X-Forwarded-Host", "X-Forwarded-Proto", "X-Real-IP", "Forwarded")
#: What DropHeaders takes away: the headers waitress itself would drop.
_DROPPED = ("HTTP_X_FORWARDED_FOR", "HTTP_X_FORWARDED_HOST", "HTTP_X_FORWARDED_PROTO", "HTTP_X_FORWARDED_PORT", "HTTP_X_FORWARDED_BY",
            "HTTP_FORWARDED")
#: Set in the WSGI environment when DropHeaders took one away (no request header can set it: those begin with HTTP_).
_NOTE = "annzarro.came_through_proxy"


class DropHeaders:
    """WSGI middleware for ``proxy_count`` 0: takes the proxy headers away and notes that there were some."""

    def __init__(self, app):
        self.app = app

    def __call__(self, environ, start_response):
        if [name for name in _DROPPED if environ.pop(name, None) is not None]:
            environ[_NOTE] = True
        return self.app(environ, start_response)


def came_through_proxy(request):
    return bool(request.environ.get(_NOTE)) or any(name in request.headers for name in HEADERS)
