# Agents

An AI agent, such as Claude Code or Codex, can connect to a running AnnZarro and help you with your datasets. It can read
what a dataset contains, check panel sets, draw plots and propose a view. It does nothing until you allow it, and it never
clicks in your window.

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

When agents are on, the header has an **Agents** button, a robot icon. The agent's computer needs
the `annzarro` program, version 0.10 or later ({doc}`../getting-started/installation`), or uv, with which the
agent runs it without installing it: the prompt says how. The desktop app brings its own.

## Open the panel

Click **Agents**. With sign-in, and in the desktop app, the panel opens.

Without sign-in, a small lock on the button says that this page is locked: AnnZarro has to know that you are
the person who started it. On the computer where AnnZarro runs, as the same user, run

```bash
annzarro agent unlock
```

and paste the key it prints into the page. The page stays unlocked for {limit}`setting:agent.owner_max_age_h|/24` days at most, and
{limit}`setting:agent.owner_idle_h` hours unused. **Lock** in the panel ends that at once, for every page of yours, and sets
**Without asking, this agent may…** back to **nothing** for all your agents. Agents you allowed can still read, and images set to **Always** stay so:
**Pause all** or **Revoke** stops them. When AnnZarro was stopped and started again, unlock the page anew; your agents stay connected.

The panel has three parts:

- **For you**: what waits for your decision, and what was drawn for you.
- **Agents**: the connected agents, each in a row with what it may do, and **Connect an agent**.
- **Activity**: what you and your agents did.

The number at **For you**, and on the **Agents** button, says how much waits for you. A small pen on the button says that an agent may act
without asking. The button, or **Escape**, closes the panel.

## Connect an agent

Open the dataset the agent may read, then the panel. (You can also choose datasets when you allow the agent.) In the part
**Agents**, under **Connect an agent**:

1. **Copy the prompt.** Press **Copy** and paste the text into your agent's chat. It is the same wherever
   the agent runs. Where AnnZarro has no address for other computers, the panel says what to do.
2. **Paste the agent's code.** The agent prints a request code that starts with `AZA1-`. Paste it under
   **Allow an agent**: the question opens. Where you typed the code, press **Continue…**.
3. **Allow.** Select the datasets the agent may read, press **Allow**, and tell your agent to go on.
4. **Compare.** When the agent comes, **For you** says where it connected from and whether the connection is encrypted, and asks whether
   your agent says so too. Press **Yes**, or **Remove** if not. Until then it may do what you allowed: images you set to **Always** for it are drawn.

Paste only a code that your own agent printed: whoever holds the key behind it becomes the agent. After **Allow**, AnnZarro waits
{limit}`key_grants.REQUEST_S|/60|words` minutes for it.

**An agent under your own account on AnnZarro's computer** needs no code, except where AnnZarro has a sign-in. Give
it the same prompt: its request appears under **For you**. Press **Review…**, and allow it only if your agent says it is waiting for you. If not, press **Deny**.
The desktop app works the same way.

**A program that speaks MCP itself** (the protocol by which AI programs use tools), without the `annzarro` program, can connect only to a site
with HTTPS. There the panel has **Other ways to connect**. It makes a pairing code that works once, for
{limit}`pairing.TTL_S|/60|words` minutes. You still have to allow the agent.

If your agent cannot connect, look up the sentence it prints in {doc}`../reference/troubleshooting`.

An agent stays connected for {limit}`grants.TOKEN_DAYS` days, or {limit}`grants.IDLE_DAYS` days without a call. After that it needs a new prompt.
You can have {limit}`grants.MAX_AGENTS|words` agents at a time.

### The page an agent belongs to

An agent belongs to the browser tab you connected it in: that tab's view is the one it may see, and its
proposals and drawings show there. Reloading the tab keeps it; a duplicated tab is a new page.
To take the agent to another tab, press **Move here** in its row there, or **Use here** if its tab was closed.

When you closed the browser and come back, **For you** says so and has the same button: what the agent proposed or asked to draw meanwhile
shows there once the agent belongs to the page you are in.

## Allow

You select the datasets the agent may read. It asks you before every picture and every change; what it may do without asking you choose later, in its row. **It may see my current view** is off unless you
select it; it also shows the agent the text you typed into a table's search.

**Choose datasets…** adds datasets you do not have open. It shows the dataset browser with a tick at each dataset: a
click, **Space** or **Enter** sets it, and nothing is opened. An agent can have {limit}`page_routes.MAX_DATASETS` datasets at most.

You can change all of this later in the agent's row, dataset by dataset. **Choose datasets…** and **Add this dataset** (the one you have open) give
it more, **Take away this dataset** ends its access to one: drawings and proposals of that dataset that wait end too. What the agent read before stays with it.

### Every dataset you can open

Where your site offers it, **Every dataset I can open…** in the agent's row lets the agent read all of them without naming any, also those that
are added while it holds. The question that allows an agent does not offer it.

- It ends by itself after {limit}`every.DAYS` days. The row shows the day and has **Renew**. **Only the ones I name** ends it at once.
- The agent can read the names of all your datasets, and a name can say something about a sample. For an administrator these are the datasets of all
  users.
- It reaches the datasets that **Search** in the dataset browser can find, not those at web addresses. What you can no longer open, the agent cannot read either.
- **Images of all of them** in the row is one choice for all, also for datasets that are added later. It starts at **As above**. Values are not included. A dataset you gave by name
  keeps its own choice, also after the {limit}`every.DAYS` days; where you made none, it asks after **Ask each time** or **Off** for all, also once the rule has ended, and after **Always** or **As above** it follows the agent's row.
  **As above** in that dataset's own line lets it follow the agent's row again.
- To keep datasets out from the start, press **Keep datasets out…** in its row and tick them, then press **Every dataset I can
  open…**. Later, **Take away this dataset** keeps one out. It stays out, also when you renew, until you let it back in where the row lists it, or
  choose it by name. A copy of it is another dataset, which the agent can read.
- An agent that connected with a pairing code cannot have it.

## What an agent can and cannot see

An allowed agent can:

- read what the datasets you selected contain: the names of columns, genes and embeddings, the
  names of the groups of a column, how many cells each has, and the lowest and highest value of a
  column of numbers. Group names can be sample or patient ids;
- read the panel sets you can see, and check them;
- read how the plots of a set are made: what each plot shows and by which rules;
- see your current view, only if you selected that; the names of groups you chose or hid there are part of it;
- ask to draw plots, and propose a view.

It cannot accept a proposal for you or give itself more access, and it changes your view only if you let it
({ref}`below <agents-views-it-proposes>`).

Two choices for each dataset, in the agent's row, decide what more it gets:

- **Images**: whether it may have plots drawn. Press the dataset's line to see it. **As above** follows [the one choice in the agent's row](agents-without-asking). **Off** and **Ask each time** set this
  dataset apart: that choice does not reach it. **Always** asks you once and goes on after the tab is closed, until you take it back. A picture can show the names of groups, numbers and the values of single
  cells, also while **Values** is off.
- **Values (exact coordinates and the numbers of plots)**: the numbers behind the plots, such as cell counts and
  colour ranges. It is off until you tick it. Without it, the agent is not told how many cells a filter leaves, nor the name of a single cell.
  Where a site does not offer it, a line says so in its place.

An agent reads only datasets in the data folders, also where you are an administrator whose page can open others. It reads
what lies at the dataset's place now: if a link there is pointed at another file, the agent reads that file from then on, as your own page does.

**Your data leaves AnnZarro.** What an agent reads or receives goes wherever that agent runs. For a hosted model, that is the
company that runs the model. Names, labels and pictures can identify a person, so ask yourself whether they may go there.

(agents-views-it-proposes)=
## Views it proposes

A proposal appears as a card under **For you**. It shows who proposed it, why, and what will change.
A card takes a press only after it has stood still for a moment, so that a press never meets a card that came under your finger just then. If
one does, AnnZarro says so: press again. **Decline** and **Deny** count at once.
A card that goes without a press of yours, because its agent took it back or its time ran out, leaves its place empty, so that no other card slides
under your finger; **Put away** closes the gap. An agent that does this again and again gets one line, with **Show**.
One line says why it waits for you. Where only your choice holds it, a link leads to
[what the agent may do without asking](agents-without-asking); the link changes nothing by itself.

While the Agents panel is closed, a notice at the bottom left says what waits for you. **Show** opens the panel there. **Later** keeps the notices of those agents
away for {limit}`quiet.FOR_S|/60` minutes, or until you open the panel; what they asked for still waits. What you have seen in the open panel is not told of again on that page, answered or not: the number at **Agents** goes on counting it. If an agent connects to your page, AnnZarro always says so first: check that it is yours.

- **Preview** opens the view with a bar at hand: **Keep** it or **Discard** it. A reload discards it too.
  Until you press **Keep**, nothing is saved, and no panel set, file or share link can be made of the view.
- **Accept** opens it at once. **Undo** brings your view back.
- **Add**, in place of these two, puts new panels, closed, into **Current panels**.
- **Decline** removes the card.

Up to {limit}`proposals.MAX_WAITING|words` proposals of one agent can wait, each on its own card.

(agents-without-asking)=
### What it may do without asking

The first lines of an agent's row hold one choice, **Without asking, this agent may…**:

| Choice | Pictures | Your view |
|---|---|---|
| **nothing** | each drawing asks | each proposal asks |
| **draw images and add panels** | drawn without asking | new panels arrive, closed, in **Current panels** |
| **draw images and change my view** | drawn without asking | the agent may also replace what you see |

- Below it stands what follows from it: which datasets the images reach, or how many, what is **Always** allowed, what still **Asks**, what is **Off** and what your administrator has **Limited**. A press on
  something that is off shows you its setting and changes nothing.
- A wider choice asks you once. The question says of which datasets images are drawn, or of how many: every one the agent may read, but those you set apart by **Ask each time** or **Off**.
- It holds for this tab alone and ends when you close or reload the tab, lock AnnZarro, pause or revoke the agent, or undo {limit}`levels.UNDOS_MAX|words` of its changes within an hour. If the browser
  ends without a word, it lapses within {limit}`levels.LEASE_S` seconds.
- What the agent has received stays with it. A picture it has not fetched when the choice ends is not given any more.
- Pictures you allowed with **Always** go on after the tab is closed, until you press **Take back** in that line. After it they may still be drawn by the choice above.
- Where your administrator limits pictures or changes to your view, the choices offer only what is left, and a line says so.

Your view changes only while you see the tab and are not at work in it. Each change
is one step of **Undo**. If you changed the view yourself after the proposal came, or another view is still opening, it waits as a card.
The notice of a change names the filters and searches of tables first, with what was there before and the panels they reach, then the first three other
things AnnZarro found changed, each with its old and its new value. The old value is the one you had: two steps of an agent on one setting are told as one change, and what another
agent set in between is named as that agent's. An axis title the agent wrote is marked as its own words. Each agent has one notice: its newest
change, and below it up to three things its earlier ones did that leave cells or groups out, with the number of the others. **Review** lists all that still stands.
**Undo** in the notice takes back that one change. Once the view was changed again, use **Undo** at the top, step by step. A change of the cells shown always asks, and so does a change of a filter or search that the
agent has not seen as it is now. A name always asks too: one given to a group, a set or a column by hand, changed, taken away, or left on other cells than before. The card says it first,
for example “x” is called “z” here. A color of a group asks where another group of that grouping has it or had it, and so do
another palette of groups, another title of a signature, a grouping, a table or a section, and other genes under it. A filter or search of a table asks where a name you gave stands on
the table's rows, and so does a new signature, grouping or table whose title reads like one you have. What a name, a title or a color stands for never changes without a press.

## Plots it draws

Each drawing asks you first, because the picture leaves AnnZarro for the agent, unless you [let the agent draw without asking](agents-without-asking). **Draw** on the card is for that drawing alone.
The card says which cells it was asked for, such as "Only cells where age > 41.5", in AnnZarro's own words. Your browser tab
draws it as soon as you press **Draw**; data that is loading comes first. Where you let it draw without asking, it waits for a moment in which you do nothing, half a minute at
most while you work. A drawing goes on in a tab in the background; it may start a minute later. **Cancel** stops it. In a very small window
with very large letters a waiting drawing's **Cancel** can lie out of sight:
press **Pause all agents**, which ends it. It pauses the other agents too.

The results are in the part **For you**, under **Drawn for you**. **Download** saves the picture. **Add to view** opens the plot beside what is
there, with the panels it reads, and shows the cells you have in view; **Undo** takes it back.

Pictures an agent draws to check its own work are not listed there. They have a line under **Activity**, such as "claude-code checked 3 plots";
**Show pictures** beside it shows every picture that was sent. They ask you and are limited like any other drawing.

(agents-another-dataset)=
### A proposal or a drawing of another dataset

A drawing or a proposal of a dataset you do not have open has two buttons:

- **Open** *that dataset* **and add** (for a proposal that replaces your view: **and accept**) opens the dataset as you would, with the questions a
  switch asks, and then adds the plot. One **Undo** takes both back. If the dataset does not open, nothing is added.
- **Add to this dataset** (or **Accept on this dataset**) shows it with the data you have open. It behaves
  as a [panel set of another dataset](panel-sets.md) does: columns, genes, cells and groups are matched by name. AnnZarro says which
  dataset the plot shows now, and names a saved zoom and fixed ranges, which are kept; a zoom that would show nothing is reset.

The agent is not told that you added its proposal to another dataset: it hears the same as if you had declined it there. If
it may see your current view and has that dataset too, it can see the new panels.

## Guides

Where an administrator switched guides on, an agent can offer to show you where to press. **Start guide** rings one control after the
other; you press everything yourself, and **End guide** stops it. AnnZarro says what each step points at. The agent's own words stand below, in a frame.

## Pause and Revoke

**Pause** in the agent's row holds it until you press **Resume**, and sets what it may do without asking back to **nothing**; what you chose for the images of a dataset stays. **Revoke** asks once and then
disconnects it; to use it again you connect and allow it again. **Pause all agents**, at the top of the panel in every part, and **Revoke all**, above the three parts, do the same for every agent. Pressing **Pause** twice in a hurry does not resume: **Resume** takes a press a moment after it appears. Another open tab
of yours can take 20 seconds or more to show it. A change that waits since a stop you pressed had no answer says so on its card: press the
stop again.

Quitting AnnZarro stops every agent within some seconds, but it is no **Revoke**: an agent that is allowed reads on as soon as AnnZarro runs
again, and it may do so also where a **Pause** or **Revoke** you pressed before had no answer. A **Pause** that was answered still holds then.

If the page does not answer, run `annzarro agent new-key --now` in a terminal, as whoever runs AnnZarro: it ends every agent of everybody and
says how many it ended. If AnnZarro was started with `--state-dir` or `--config`, give the command the same: else it means another folder, and the
agent reads on. If it says that another program holds AnnZarro's files, nothing has ended: stop AnnZarro, then give this
command again; start AnnZarro only after it has said how many it ended.

Both also end a drawing or a guide that waits for your answer, and **Revoke** ends the agent's waiting proposals. **For you** then says what ended and why, until you
press **Dismiss**.

Without sign-in there is also **New key…**, for when somebody may have copied AnnZarro's files: every agent is disconnected and has to be connected again,
and the page locks.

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

If the row says "not encrypted", ask whoever runs AnnZarro to open the port for agents ({ref}`admin-agent-connections`), or use an SSH
tunnel ({doc}`../deployment/personal-server`). The agent then changes to the encrypted way by itself, within about a day.

## Without sign-in

Other users of the same machine can open an AnnZarro without sign-in and see its data. Agents work only in a browser tab you unlocked.
On a machine you share, run AnnZarro with sign-in ({doc}`../deployment/index`).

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
