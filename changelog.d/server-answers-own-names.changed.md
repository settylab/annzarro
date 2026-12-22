**A server without sign-in answers only to its own names.** Nothing changes with sign-in, in the desktop app, or for a server you open as
`localhost` (also through a tunnel) or by an IP address. A server on the network also answers to the computer's own name. **Before you upgrade
a server without sign-in**, list every other name people open it by in `server.allowed_hosts` (or `ANNZARRO_SERVER_ALLOWED_HOSTS`): that of a
proxy or a JupyterHub, an alias, the computer a container runs on. Other names are refused with a page that says so. A health probe must send
a known `Host`: if you copied the nginx block `location = /healthz`, add `proxy_set_header Host localhost;`. `server.host_check: false` turns
the check off.
