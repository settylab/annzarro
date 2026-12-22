**Agents on a server you run.** They are off until you set `agent.connections: true` and restart; then each signed-in user allows their
own agents. AnnZarro opens a second, encrypted port for them. Set `agent.port` and open that port in the firewall. An agent that cannot
reach it uses the page's port, and over plain HTTP others on the network can then read what it sends and receives. Make a private backup of
`agent-identity/` in the state directory, because agents recognise your server by it. A server without sign-in lets only the person who started
it have agents, unless `agent.visitors` is on. The hosting checklist lists what to decide first.
