# Agents

An AI agent, such as Claude Code or Codex, can connect to a running AnnZarro and help you with
the dataset you have open. It can read what the dataset contains, check panel sets, draw plots and
propose a view. It does nothing until you allow it, and it never clicks in your window.

This page is for the person at the screen. The instructions an agent reads are in {doc}`../agents`.

## Switch it on

- **Desktop app**: agents are on unless the configuration switches them off. **File > Agents…** opens the panel.
- **`annzarro start` on your own computer**: agents are off unless you ask for them:

  ```bash
  annzarro start --agents
  ```

  The browser tab this opens can use agents at once.
- **A shared server**: an administrator sets `agent.connections` in the configuration
  ({ref}`admin-agent-connections`).

When agents are on, the header has an **Agents** button with a robot icon. The agent's computer needs
the `annzarro` program, version 0.10 or later ({doc}`../getting-started/installation`). The desktop app
brings its own.

## Open the panel

Click **Agents**. With sign-in, and in the desktop app, the panel opens.

Without sign-in, a small lock on the button says that this page is locked. AnnZarro has to know that you are
the person who started it. On the computer where AnnZarro runs, as the same user, run

```bash
annzarro agent unlock
```

and paste the key it prints into the page. The page stays unlocked for {limit}`setting:agent.owner_max_age_h|/24` days at most, and
{limit}`setting:agent.owner_idle_h` hours unused. **Lock** in the panel ends that at once, for every page.

### The three parts of the panel

- **For you**: what waits for your decision, then what was drawn for you.
- **Agents**: the connected agents and what each may do, then **Connect another agent**. Press that line to unfold it.
- **Activity**: what you and your agents did.

The number at **For you** says how much waits for you. In the other two parts a line says what waits, for example
"1 proposal is waiting for you.", and **Show** takes you there. The panel never changes the part by itself. Above the parts, whichever you are in, stand a drawing at work with
**Cancel**, **Pause all agents** and **Revoke all**.

In a wide window your plots make room for the panel. In a narrow one it covers them. The Agents
button in the header opens and closes it. While it is closed, the button keeps the number, and a small pen on it says that an agent may add
panels or change this view without asking; the button's tooltip says which. **Escape** closes the panel too. With the focus on a
part's name, the arrow keys change the part.

## Connect an agent

Open the dataset the agent may read, then the panel. You can also leave every dataset closed and choose some when
you allow the agent. In the part **Agents**, under **Connect an agent** (**Connect another agent** once you have one):

1. **Copy the prompt.** Press **Copy** and paste the text into your agent's chat. It is the same wherever
   the agent runs: its command tries the addresses in it. Where AnnZarro has no address for other computers,
   the panel says what to do.
2. **Paste the agent's code.** The agent prints a request code that starts with `AZA1-`. Paste it under
   **Allow an agent** and press **Continue…**.
3. **Allow.** Select the datasets the agent may read; **Choose datasets…** adds others to the list. Press **Allow**,
   then tell your agent to go on.

Paste only a code that your own agent printed: whoever holds the key behind it becomes the agent. The
page then waits up to {limit}`key_grants.REQUEST_S|/60|words` minutes. When the agent comes, the panel says its name, where it
connected from and whether the connection is encrypted, and asks whether your agent says so too.
**Remove** ends it if not.

**An agent under your own account on AnnZarro's computer** needs no code, except where AnnZarro has a sign-in. Give
it the same prompt: its request appears under **For you**. The desktop app works the same way.

**A program that speaks MCP itself**, without the `annzarro` program, can connect only to a site with HTTPS. There
the panel has **Other ways to connect**. It makes a pairing code that works once, for
{limit}`pairing.TTL_S|/60|words` minutes. You still have to allow the agent.

If your agent cannot connect, look up the sentence it prints in {doc}`../reference/troubleshooting`.

### The page an agent belongs to

An agent belongs to the browser tab you connected it in: that tab's view is the one it may see, and its
proposals and drawings show there. Reloading the tab or going back keeps it. A duplicated tab is a new page.
To take the agent to another tab, press **Move here** in its row there. If its tab was closed, the row
says so and has **Use here**. A code whose tab is closed before the agent came has to be pasted again.

## Allow

A request without a code appears under **For you**. Press **Review…**, check the name, where it came from
and when, and allow it only after your agent says it is waiting for you. Select the datasets it may
read. **Let this agent see my current view** is off unless you select it. It also shows the agent the text you typed into a
table's search. **Deny** ends the request.

**Choose datasets…** lets the agent have more than the dataset you have open. It shows the dataset browser with a tick at each dataset: a
click, **Space** or **Enter** sets it, and nothing is opened. Datasets of the same name show their whole path. Back in the question,
the ones you ticked stand in the list, and **Allow** is still yours to press. An agent can have {limit}`page_routes.MAX_DATASETS` datasets at most.

**Every dataset I can open here, now and later** lets the agent read all of them without naming any, also those that are added while it holds.
It is off unless you tick it, here or in the agent's row.

- AnnZarro asks at each call whether you may open the dataset. What you can no longer open, the agent cannot read either.
- It reaches the datasets that **Search** in the dataset browser can find. AnnZarro says how many there are, and whether its search stopped at a
  limit. Datasets at web addresses are not included. You can choose any dataset by name as well.
- **Images of all of them** in the agent's row is one choice for all these datasets, also those that are added later: **Off**, **Ask each time** or
  **Always**. It starts at **Ask each time** and ends with the {limit}`every.DAYS` days, unless you renew before. A dataset you gave by name keeps its own choice.
- What you let the agent do without asking counts for the open dataset, whether you gave it by name or not.
- Values are not included. To give them, choose the dataset by name. A dataset you gave by name stays after the {limit}`every.DAYS` days, until you take it away.
- To keep datasets out, allow the agent without this, press **Keep datasets out…** in its row and tick them, then press **Every dataset I can
  open…**. The agent never reads them. The row lists the ones kept out, with a way back for each. They stay kept out when the time runs out, and
  when you end or renew it.
- It ends by itself after {limit}`every.DAYS` days. The row shows the day and has **Renew**. **Only the ones I name** ends it at once.
- The agent can read the names of all your datasets, and a name can say something about a sample. For an administrator these are the datasets of all
  users.
- An agent that connected with a one-time code cannot have it.

An agent stays connected for {limit}`grants.TOKEN_DAYS` days, or {limit}`grants.IDLE_DAYS` days without a call. After that it needs a new prompt.

## What an agent can and cannot see

An allowed agent can:

- read what the datasets you selected contain: the names of columns, genes and embeddings, the
  names of the groups of a column, how many cells each has, and the lowest and highest value of a
  column of numbers. Group names can be sample or patient ids;
- read the panel sets you can see, and check them;
- read how the plots of a set are made: what each plot shows and by which rules;
- see your current view, only with the box above selected;
- ask to draw plots, and propose a view.

It cannot change your view, accept a proposal for you or give itself more access. Without the view
box, AnnZarro never receives your view for it.

The agent's row can give it more or less, dataset by dataset. **Images** decides whether it may have plots drawn.
Images can show numbers and the values of single cells, also while **Values** is off.
Which cells a drawing was asked for, such as "Only cells where age > 41.5", stands on its card, at the finished drawing and in **Activity**,
in AnnZarro's own words.
**Values (exact coordinates and the numbers of plots)** also gives it the numbers behind the plots, such as cell counts and
colour ranges. Without it, an agent is not told how many cells a filter leaves. It is off until you tick it. Where a site does not offer it, a line says so in its place.

**Choose datasets…** in the row gives the agent more datasets, all you ticked in one step. If one of them cannot be opened, none is added:
AnnZarro names it and clears its tick, and one more press adds the others. Each starts with **Images** at **Ask each time** and without
**Values**. **Add this dataset** adds just the one you have open.
An agent reads only datasets in the data folders, also where you are an administrator whose page can open others.

The agent reads what lies at the dataset's place now. If a link in the data folder is pointed at another file, the agent reads that
file from then on, as your own page does. A proposal or a drawing that was still waiting ends.

**Take away** beside a dataset ends the agent's access to it at once: drawings and proposals that wait for it end too. While the agent may read
every dataset, the row names the ones it used, the last one first, each with **Take away**; **Show all** lists the others. A dataset you took away stays out, also when it is renamed
and when you renew. A copy of it is another dataset, so the agent can read the copy. To give it back, choose it
by name, or let it back in where the row lists the ones kept out. What the agent read before stays with it.

**Your data leaves AnnZarro.** What an agent reads or receives goes wherever that agent runs. For a hosted model, that is the
company that runs the model. Names, labels and pictures can identify a person, so ask yourself whether they may go there.

## Views it proposes

A proposal appears as a card under **For you**. It shows who proposed it, why, and what will change.

- **Preview** opens the view with a bar at hand: **Keep** it or **Discard** it. A reload discards it too.
- **Accept** opens it at once. **Undo** brings your view back.
- **Decline** removes the card.
- Where the proposal is for a dataset you do not have open, see {ref}`agents-another-dataset`.

An agent asks every time. In its row you can choose **Add panels without asking** or **Change this view without asking**, if your
site offers them. That holds only in this tab, while you see it and are not at work in it. Each change can be undone, and closing the tab ends it.
The notice of a change names the filters and searches of tables first, with what was there before and the panels they reach, then the first three other
things AnnZarro found changed; **Review** lists them all. A change of the cells shown always asks, and so does a change of a filter or search that the
agent has not seen as it is now.

## Plots it draws

Each drawing asks you first, unless you chose Always for that dataset or for all of them, because the picture leaves AnnZarro for the agent. Your browser tab
draws it when you pause; **Draw now** skips the wait and **Cancel** stops it. The results are in the part
**For you**, under **Drawn for you**, with **Add to view** and **Download**. **Add to view** opens the plot in your view, beside what is
there, with the panels it reads; **Undo** takes it back. It shows the cells you have in view.

(agents-another-dataset)=
### A proposal or a drawing of another dataset

An agent can work with several datasets, and you have one open. A drawing or a proposal of another one has two buttons:

- **Open** *that dataset* **and add** (for a proposal that replaces your view: **and accept**) opens the dataset as you would, with the questions a
  switch asks, and then adds the plot. One **Undo** takes both back. If the dataset does not open, nothing is added.
- **Add to this dataset** (or **Accept on this dataset**) shows it with the data you have open. It behaves
  as a [panel set of another dataset](panel-sets.md) does: columns, genes, cells and groups are matched by name. AnnZarro says which
  dataset the plot shows now, and names a saved zoom and fixed ranges, which are kept; a zoom that would show nothing is reset.

The agent is not told which of the two you chose beyond what it may read: if you add a proposal to another dataset, it hears the same
as if you had declined it there.

## Pause and Revoke

**Pause** holds one agent, **Pause all agents** every one. **Revoke** asks once and then
disconnects it at once; to use it again you connect and allow it again.

Both also end a drawing or a guide that waits for your answer, and **Revoke** ends the agent's waiting proposals. **For you** then says what ended and why, until you
press **Dismiss**.

## Activity

**Activity** lists what you and your agents did, newest first. **Show all** shows older entries and
which page took each of your decisions.

## Encrypted or not

The agent's row says how it is connected.

| The row says | What it means |
|---|---|
| encrypted | Nobody on the network can read what the agent sends and receives. |
| not encrypted (http) | Others on the network can read it. They cannot change it or act as your agent. |
| through this site’s https | The site's web server can read it, others on the network cannot. |

AnnZarro takes the encrypted way whenever the agent can reach it. If the row says "not encrypted", ask whoever runs
AnnZarro to open the port for agents ({ref}`admin-agent-connections`), or use an SSH tunnel ({doc}`../deployment/personal-server`).

## Without sign-in

This AnnZarro has no sign-in: other users of the same machine can open it and see its data.
Agents work only in a browser tab you unlocked. On a machine you share, run AnnZarro with sign-in
({doc}`../deployment/index`).

### As a visitor

An administrator can allow everybody who opens such an AnnZarro to connect agents
({ref}`agent.visitors <policy-agent-visitors>`, off by default). **Agents** then shows a lock on a page
nobody unlocked. Press it and choose **Go on as a visitor**; from there you connect an agent as
described above.

- Your agents belong to this browser. Another visitor does not see them, and you do not see theirs.
- They end {limit}`visitors.STAY_S|/3600` hours after you close AnnZarro. Open it again before that and they go on.
- If the page says that too many visitors have agents, try again later.
- Over plain HTTP, somebody who can read your network's traffic could act as you here: see your
  agents, remove them and allow others in your name.

If you started this AnnZarro yourself, unlock the page instead: **Unlock** in the same dialog, or
**Unlock…** at the top of the panel.
