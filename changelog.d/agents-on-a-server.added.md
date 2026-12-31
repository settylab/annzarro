**Agents on a server you run.** They are off until you set `agent.connections: true` and restart; then each signed-in user allows their
own agents. **No agents** in **Admin ▸ Settings** turns them off for everybody at once, without a restart. AnnZarro opens a second, encrypted port for agents: set `agent.port` and open
that port in the firewall. An agent that cannot reach it uses the page's port, and over plain HTTP others on the network can then read what it sends and receives.
With sign-in, Values and "every dataset" are offered only where one person alone uses AnnZarro, unless you set `agent.values` and `agent.every_dataset`. Make a private backup of
`agent-identity/` in the state directory, because agents recognise your server by it. A server without sign-in lets only the person who started
it have agents, unless `agent.visitors` is on; **Revoke visitors’ agents** then ends all of theirs. The hosting checklist lists what to decide first.
