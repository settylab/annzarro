"""Whether a request came through a reverse proxy, known without believing what the proxy's headers say.

With ``server.proxy_count`` of 1 or more the app reads the headers (core.py: ProxyFix). With 0 it believes none, but two answers depend on
there having been one: /metrics and the RAM of "this computer" are for a visitor on this computer, and a proxy on it makes everybody look
like one."""

#: Headers a reverse proxy adds. Without a trusted proxy the address that reached us is the proxy's.
HEADERS = ("X-Forwarded-For", "X-Forwarded-Host", "X-Forwarded-Proto", "X-Real-IP", "Forwarded")


def came_through_proxy(request):
    return any(name in request.headers for name in HEADERS)
