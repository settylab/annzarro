**`server.proxy_count` works with `annzarro start` too.** Behind a reverse proxy, a server run with `annzarro start` and without TLS of
its own now sees each visitor's own address and `https`, as `annzarro serve` always did, and changes on an `https` page are no longer
refused. If you run it so, we recommend this update. **If you already run
`annzarro start` with `proxy_count` of 1 or more, check before you upgrade** that the number is not higher than your proxies, that
nobody reaches the server's port past the proxy, and that the proxy sets the forwarded headers itself: see the
[hosting checklist](https://annzarro.readthedocs.io/en/latest/deployment/hosting-checklist.html). With `proxy_count: 0`, the default, nothing changes.
