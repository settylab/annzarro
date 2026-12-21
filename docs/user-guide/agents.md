# Agents

An AI agent, such as Claude Code or Codex, can connect to a running AnnZarro and help you with
the dataset you have open: read what it contains, check panel sets, propose a view and draw plots.
It does nothing until you allow it, and it never clicks in your window.

This page is for the person at the screen. The instructions an agent reads are in {doc}`../agents`.

## Switch it on

On a server, agent connections are off unless AnnZarro was started with them:

```bash
annzarro start --agents
```

A shared server's administrator can set `agent.connections` in its configuration instead
({doc}`../reference/configuration`). In the desktop app they are on unless the configuration switches
them off. When agents are on, the header has an **Agents** button with a robot icon.

## Open the panel

Click **Agents**. Where AnnZarro has no sign-in, a browser page starts locked (a small lock sits on
the icon). On the computer where AnnZarro runs, as the same user, run

```bash
annzarro agent unlock
```

and paste the key into the page. **Lock** in the panel ends that again. **Escape** closes the panel.

## Connect an agent

Open the dataset the agent may read, then the panel. Under **Connect an agent**:

1. **Give your agent a prompt.** Press **Copy** and paste the text into your agent's chat. If your page
   is at an address that works only on one computer (localhost), the panel first asks where the agent
   runs, because that decides the address in the prompt.
2. **Allow an agent.** The agent prints a request code that starts with `AZA1-`. Paste it into the
   field, press **Continue…**, select the datasets the agent may read and press **Allow**.

Paste only a code that your own agent printed: whoever holds the key behind it becomes the agent. The
page then waits up to {limit}`key_grants.REQUEST_S|/60|words` minutes for the agent. When it comes, the panel says its name, where it
connected from and whether the connection is encrypted, and asks whether your agent says so too.
**Remove** ends it if not.

An agent under your own account on AnnZarro's computer needs no code: its request appears under
**Waiting for you**.

On a hosted site with HTTPS the panel also has **Other ways to connect**, for a program that speaks MCP
itself, where the `annzarro` program is not installed. A pairing code made there works once, for
{limit}`pairing.TTL_S|/60|words` minutes, and you still have to allow the agent.

### The page an agent belongs to

An agent belongs to the browser tab you connected it in: that tab's view is the one it may see, and its
proposals and drawings show there. Reloading the tab or going back keeps it. A duplicated tab is a new page.
To take the agent to another tab, press **Move here** in its row there. If its tab was closed, the row
says so and has **Use here**. A code whose tab is closed before the agent came has to be pasted again.

## Allow

A request without a code appears under **Waiting for you**. Press **Review…**, check the name, where it came from
and when, and allow it only after your agent says it is waiting for you. Select the datasets it may
read. **Let this agent see my current view** is off unless you select it. **Deny** ends the request.
If the same agent asks again from the same place, the newer request replaces the older one.

## What an agent can and cannot see

An allowed agent can:

- read what the datasets you selected contain: the names of columns, genes and embeddings, how
  many groups each column has and its range, never the values of single cells;
- read the panel sets you can see, and check them;
- read how the plots of a set are made, as rules (what each plot shows and how it is computed). The numbers that the data decides, such as a colour range, only with the values permission below;
- see your current view, only with the box above selected;
- ask to draw plots.

It cannot change your view, accept a proposal for you or give itself more access. Without the view
box, AnnZarro never receives your view for it. A site may let you give an agent more (values) or
less (no plots); the panel offers only what is allowed.

Names, labels and pictures from a dataset can carry identifying information. What an agent reads or
receives goes wherever that agent runs, which for a hosted model is the model provider.

## When an agent cannot connect

The panel says so instead of giving you a text to copy. Without sign-in, the usual reason is plain
HTTP across a network: an agent's token would travel unprotected. Run the agent on the computer
AnnZarro runs on (open your page through an SSH tunnel to unlock it and allow the agent), or ask
whoever runs it to serve it over HTTPS. With sign-in, agents can connect over
plain HTTP; a page that you reach through a tunnel offers no code, so open AnnZarro at its network
address or over HTTPS to make one.

## Over plain HTTP

Where AnnZarro has sign-in and is reached over plain HTTP, an agent can connect, but its token does
not last as long: by default a day, and two hours without a request, instead of thirty days and seven.
The Allow dialog and the agent's row say **over plain HTTP**. Someone who can read your network's
traffic could read that token, as they could already read your password and your sign-in cookie. For
the longer lifetimes, ask whoever runs AnnZarro to serve it over HTTPS (their own certificate is
enough). An SSH tunnel keeps them too, for an agent that connects with an MCP client rather than with
`annzarro agent connect`.

## Plots it draws

Each drawing asks you first, unless you chose Always for that dataset, because the picture leaves AnnZarro for the agent. Your browser tab
draws it when you pause; **Draw now** skips the wait and **Cancel** stops it. The results are under
**Drawn for you**, with **Add to view**, **Download** and **Copy Python**.

## Pause and Revoke

**Pause** holds one agent, **Pause all agents** every one. **Revoke** disconnects it at once; to use
it again it has to connect and you have to allow it again.

## Activity

**Activity** lists what you and your agents did, newest first. **Show all** shows older entries and
which page took each of your decisions.

## Without sign-in

This AnnZarro has no sign-in: other users of the same machine can open it and see its data.
Agents work only in a browser tab you unlocked. On a machine you share, run AnnZarro with sign-in
({doc}`../deployment/index`).

### As a visitor

An administrator can allow everybody who opens such an AnnZarro to connect agents
({ref}`agent.visitors <policy-agent-visitors>`, off by default). **Agents** then shows a lock on a page
nobody unlocked. Press it and choose **Go on as a visitor**; from there you connect an agent as
described above.

- Your agents belong to this browser. Another visitor, or the person who started AnnZarro, does not
  see them in their own Agents panel, and you do not see theirs.
- They end {limit}`visitors.STAY_S|/3600` hours after you close AnnZarro. Open it again before that and they go on.
- If the page says that too many visitors have agents, try again later.
- Over plain HTTP, somebody who can read your network's traffic could act as you here: see your
  agents, remove them and allow others in your name.

If you started this AnnZarro yourself, unlock the page instead: **Unlock** in the same dialog, or
**Unlock…** at the top of the panel.
