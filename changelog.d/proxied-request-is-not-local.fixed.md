**Behind a reverse proxy on the same computer, `annzarro start` treats its visitors as remote, also when `server.proxy_count` is 0.**
Their pages plan plots with the default for a remote browser. A scraper on the same computer that asks the server's own port is
answered as before. If you run `annzarro start` behind a proxy, we recommend this update.
