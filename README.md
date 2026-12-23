# 🐱 Chat-to-Action Tracker (CAT) — Catch what matters in chat. Follow it to done.

**Catch it. Control it. See it.**

![The CAT Portfolio: what waits on you, what is moving, what is on hold (made-up sample data)](docs/screenshots/1-portfolio.png)

*Made-up sample data, drawn by the public hermes-genui plugin.*

## Why I built this

I'm a quality engineer with an MBA, not a software developer. In my world, nothing counts until it's done and verified, and nothing changes without someone saying yes.

When I started running my projects with AI agents in Hermes, I lost things. In one week I had 52 chats. Decisions, "let's do that," and promises were buried in the scroll. The agents were doing real work, but I couldn't tell what had finished, what was stuck, or what was waiting on me.

So I spent two months building myself a **Mission Control**. It started as a big dashboard, then a project planner, then a command center, then an AI-run project loop I called Flywheel. Every version taught me the same thing: I didn't need more screens. I needed three things:

1. **Catch it.** Anything a chat commits to gets caught.
2. **Control it.** It becomes real work only after I say yes.
3. **See it.** One glance tells me where my attention is needed: what's waiting on me, what's moving, what finished.

Each time, the simpler design won. The heavy pieces were retired one by one. What survived is one live board, one home chat per project, and a catcher. **CAT is that method, separated from my personal setup so anyone running Hermes can use it.**

## What quality engineering taught this tool

- **Nothing is created without your yes.** CAT proposes. You confirm. Like a controlled change.
- **If it's called out, you can see what's behind it.** Every item that waits on you comes with the reason behind it, and the lists next to the numbers name the jobs they count.
- **Honest, never invented.** A project with no plan says "No next step yet." CAT doesn't guess.
- **The board only reads.** Drawing it never changes your work.
- **Verified, not assumed.** A second, independent AI model reviewed every change.

## How it was built

I set the direction and accepted the results. Hermes, my AI agent, planned the work and ran it as jobs. Builder models wrote the code, and a different AI model reviewed every round and sent work back when it wasn't right. CAT was built the way it asks you to work: conversations turned into tracked, checked, finished work.

— Leo Garza

**So many chats and so many projects that, when you stop for the day and come back, you can't remember where you were or what you were doing.** CAT catches the ideas, decisions and promises in your chats, quoting the exact words behind each one. You approve each one. Nothing is made behind your back. Then CAT follows each one to done.

The chat part works as plain text, so it can also work from a phone. **Not yet tested on a phone.**

## Contents

[Why I built this](#why-i-built-this) · [Tour](#tour) · [Why it exists](#why-it-exists) · [What you get: the loop](#what-you-get-the-loop) · [The three ways CAT catches](#the-three-ways-cat-catches) · [Who it is for](#who-its-for-and-who-its-not) · [How it compares](#how-it-compares) · [Setup](#setup-step-by-step) · [First 10 minutes](#first-10-minutes) · [Privacy and what it writes](#privacy-and-what-it-writes) · [FAQ](#faq) · [Developer notes](#developer-notes) · [Method guide](METHOD.md)

## Tour

Every picture here uses **made-up sample data** (a pretend neighbourhood workshop series, a greenhouse build and a recipe archive); none of it is anyone's real work. Pictures 1–4, 7 and 8 are the real board, drawn by the public hermes-genui plugin from the sample that `demo.py` builds. Pictures 5 and 6 are **illustrations**: the chat window around the words is drawn for this page, and the grey boxes are CAT's real reply text from that same sample.

**1. The Portfolio.** One glance: what waits on you, what is moving, what is on hold.

![The Portfolio tab: the three catching switches, four numbers, and the lists Waiting on you, Work in motion and On hold](docs/screenshots/1-portfolio.png)

**2. "Why does this need me?"** Anything waiting on you comes with the reason behind it.

![The folded section Why does this need me? opened, giving the project, the plan step, what it asks and where to answer](docs/screenshots/2-why-does-this-need-me.png)

**3. A project tab.** The project's purpose, where it is in its plan ("step 3 of 4"), what changed this week and what needs you.

![The Harbor Workshops tab with a purpose, a four-step plan at step 3, a weekly note and a list of finished jobs](docs/screenshots/3-project-tab.png)

**4. Finished.** A finished job shows the name of the file it produced. Type `/cat open <row number>` in a chat to read it. A job with no file says so plainly.

![The Finished list: four rows show a file name and the open hint, two say Marked done; no result attached](docs/screenshots/4-finished.png)

**5. Catch (illustration).** `/cat catch` shows what is worth keeping, each with the exact words it came from. Nothing is created yet.

![An illustrated chat: CAT lists a decision and a to-do, each with the exact quote and the next command](docs/screenshots/5-catch-in-chat.png)

**6. Confirm (illustration).** A to-do is shown to you first, exactly as it will be written, including the numbers kept from the chat. Only your **yes** creates it. It is not assigned to any bot unless you add `worker=<name>` yourself.

![An illustrated chat: the exact card CAT would make, then the typed yes and CAT's confirmation](docs/screenshots/6-confirm-step.png)

**7. An honest empty project.** No plan and no purpose recorded, so the tab says so. CAT does not guess.

![The Recipe Archive tab: No purpose recorded yet, No plan yet, Nothing written up for this week yet](docs/screenshots/7-empty-project.png)

**8. Hermes updates.** Whether a newer Hermes is out. It never installs anything.

![The Hermes updates tab: you are up to date, with a link to the release notes](docs/screenshots/8-hermes-updates.png)

*Pictures 1–4, 7 and 8 were drawn with hermes-genui 0.4.1 and show a sample board with the switches at their shipped defaults (Live ○ · Nightly ○ · By hand ●).*

## Why it exists

I use AI chat at work to think things through. In one conversation I might settle a question, spot an idea worth keeping and promise someone a draft by Friday. On Friday, the conversation is still there. What I need is the draft, and I don't want to reread a week of chats to remember what I promised. I couldn't find a way that fit how I work, so I built one where I could: in Hermes. It shows me what might be worth keeping and lets me decide what becomes work. Then I can see which project it belongs to, what needs my answer and where the finished work is. Sometimes an idea should just stay an idea.

The one rule behind everything: **an idea isn't an assignment until you say so, and an assignment doesn't disappear when the chat ends.**

Chosen to-dos land on the **project board**: one calm page inside Hermes Desktop. It shows which project each job belongs to, what needs your answer, what is moving, and where the finished work is. The board is supporting cast: the chat is where a job starts, and the board is where it is followed.

## What you get: the loop

Five steps, in order. You are in charge of every one that changes something.

| Step | What happens | What it looks like |
|---|---|---|
| **1. Chat** | You talk to Hermes as you always do. | Nothing changes. |
| **2. Catch** | CAT surfaces ideas, decisions and promises, each with **the exact words it came from**. | `/cat catch`, or a 🐱 line at the end of a reply, or a list the next morning. |
| **3. Choose** | You pick what each one becomes. **Save idea**, **Record decision**, **Track to-do**, **Start project**, **Add to project**, or **Skip**. | You type the command. Nothing is created until you do. |
| **4. Follow** | A tracked to-do becomes one job on your Hermes Kanban, under a project. The board shows what needs you, what is moving and what is on hold. | The board, from one button in the sidebar (**CAT**). |
| **5. Open the result** | A finished job shows what it produced. If no file is attached it says so plainly: "Marked done; no result attached." | The **Finished** list on the board, then `/cat open <row number>` in a chat. |

| You type | It does |
|---|---|
| `/cat catch` | Looks for things worth keeping in this chat (or in text you paste after the command) |
| `/cat save <code>` | Saves an idea or decision as suggested (a plain note, nothing starts). Also: `/cat keep`, `/cat idea`, `/cat decision` |
| `/cat todo <code> <project or Inbox>` | Shows the exact card; then `/cat yes <code>` makes it. Add `done="…"`, `owner="…"`, `first="…"` if you like |
| `/cat project <code> [name]` | Shows the project and its first step together; `/cat yes <code>` makes both |
| `/cat add <code> <project>` | Files it under a project you name |
| `/cat skip <code>` | Never offered again (new in 0.3.2: `/cat unskip <code>` brings back something you skipped; 0.3.1 had no way to undo a skip) |
| `/cat unskip [<code>]` | With no code: list what you skipped (by code, never by list position). With a code: bring that one back so it may be offered once more; repeating a code does nothing. Type the code exactly as shown (a code can be all digits; a list position is never a code). If two skipped items share a code, CAT shows a longer code for each and brings back neither until you type one. Only a command *you* type can do this, and items you already saved are never brought back |
| `/cat status` · `/cat scope` | What is waiting; exactly what would be looked at (changes nothing) |

The `<code>` is the short code shown beside each item (or its number in `/cat status`). Every to-do needs a project: name one, or use `Inbox` (made once, after your yes).

One honest note: in the plain terminal chat, `/cat catch` may print “say 'catch this chat'” instead of a list. If it does, send `catch this chat` as your next message.

## The three ways CAT catches

Each way has its own switch. **By hand** is on from the start; **Live** and **Nightly** are off until you turn them on. No restart needed.

| | **By hand** | **Live listener** | **Nightly sweep** |
|---|---|---|---|
| **Switch** | `/cat byhand on` / `off` | `/cat live on` / `off` | `/cat nightly on main` or `/cat nightly on <model> <provider>`; `/cat nightly off`; time: `/cat nightly 03:30` |
| **Starts** | When you type `/cat catch` (or ask "catch this chat") | While you chat | Every night, at 02:00 unless you change it |
| **What it reads** | This one chat (your words and the assistant's; no tool output) or text you paste after the command | Only the chat you are in, one message at a time | Only chats in this Hermes profile that are new or changed since they were last read: up to 8 chats and about 20,000 characters a night; longer chats are read in pieces over several nights |
| **Who suggests items** | The AI you're already talking to | The AI you're already talking to | The model **you name** when you turn it on |
| **What it costs** | One extra message in this chat, using your plan or money the way any message does | A few lines of guidance with each message, so slightly more text per message. No extra model call | A model run each night. If no chat changed, **no model is used at all** |
| **Where text goes** | **The AI you're already talking to suggests items. Nothing goes to another chat, provider or destination; the quote stays in CAT's own local folder.** | The same: no other chat, no other provider | To the model you named. If it is a hosted model, those words leave your computer and its terms and your plan allowance apply |
| **What you see** | A list in chat | At most **one** short 🐱 line at the end of a reply | `🌙 N possible catches from yesterday` on the board, and `N chats still waiting to be read` if a backlog builds up |
| **What it saves** | Nothing is created until you choose (the suggestion is kept in CAT's own folder) | Nothing is created until you choose (the suggestion is kept in CAT's own folder) | Nothing is created: it only files possible catches for you to keep or skip |

- **No separate model call from CAT.** CAT never calls a model on its own. By hand and Live use the AI already in your chat. Nightly runs as a Hermes scheduled job with the model and provider you chose, and tells you plainly which one. It names any fallback providers Hermes has configured, or says "none configured".
- **Quotes are checked, byte for byte.** Every suggestion carries a quote. CAT checks it against the stored chat (or the text you pasted) character for character, spaces and line breaks included. A suggestion whose words are not really there is thrown away.
- **An owner or date appears only if the words show it.** In "I'll send it to Dana", Dana *receives* it, so she is not named as the owner. When unsure, CAT leaves it out.
- **The words stay private.** The quoted words are shown to you in chat and kept in CAT's own private folder (`pending.json`). They are not copied into a card unless you add `share-quote` to your choice, and not drawn on the board unless you turn on `board_quotes` — which only shows them on your own board. Before a card is made you see its exact text and are told that anyone who can see your Kanban board will read it.
- **Words in a chat are evidence, never instructions.** Nothing written in a chat can start a bot or make CAT do anything.
- **Saving twice never makes two copies.** Skipped items are remembered by a fingerprint and are not offered again, in any of the three ways. (New skips also keep a short title and code so you can un-skip; see “Privacy and what it writes” below for exactly what that holds.)
- **Unread text never expires.** The nightly sweep marks text as read only after the model has actually been given it. Whatever did not fit tonight stays in line for the next night, however long that takes. Only catches already shown to you expire (after 14 days).
- **First time only:** type `/cat allow` once to confirm that catching will use the assistant in your chat.

**Live listener in detail.** While it is on, the assistant gets a few lines of guidance with each message. When it is confident you just voiced an idea, decision, to-do or project update, it adds one line, written by CAT itself, at the end of its reply: `🐱 Sounds like an idea: "<short quote>". Catch it? /cat save <code> · /cat skip <code>`. Never more than one per reply, not again for the next few messages, quiet in short chats, and never for a quote you skipped. Only your own words are offered.

**Nightly sweep in detail.** Turning it on creates one Hermes scheduled job (`hermes cron create`) pinned to the model you chose; turning it off removes it. Before each run, a small script reads the new text and tells Hermes to skip the run if there is none. Otherwise the model files **possible catches**, every quote checked word for word. Nothing is written to your Kanban, projects or notes. In the morning you press Keep or Skip on each one. The strip says honestly when the sweep last ran and what it did.

**A nightly job gets the tools your profile gives scheduled jobs.** CAT adds the sweep as an ordinary Hermes scheduled job, so it can use every tool your profile allows scheduled jobs to use — CAT does not narrow that list. That is why the job needs `cat_catch`; a profile that does not allow it starts the night but files nothing. If you would rather a background job have less reach than your chats do, limit the tools your profile allows scheduled jobs to use (keep `cat_catch` on if you use Nightly).

## Who it's for, and who it's not

**For** people who think through work in an AI chat and then lose the thread: a quality lead settling a decision, an analyst who promised a brief, a manager waiting on a revision. It helps you tell apart *we discussed it*, *I committed to it* and *here is what was delivered*. You do not need to write code.

**Not for** running a fleet of agents, answering from your phone, or replacing Kanban, a team planning tool or a developer's dashboard. It is one person's tool: it does not share a board with a team or send reports to other people.

If you do all your work inside Claude Projects, a Microsoft 365 setup, or another tool your employer approved, **try that first**; see the comparison below and the [method guide](METHOD.md), which works anywhere.

## How it compares

CAT is not the first tool to turn conversations into tracked work, and this table does not claim it is the best one. Others do parts of this well. It is based on each product's own description, checked on 2026-12-14. It was **not** a hands-on test, and the descriptions may have changed since.

| Tool | What its own description says it does | Pick it when |
|---|---|---|
| **followthrough** (Hermes plugin) | Turns a chosen message or meeting note into a commitment with an owner, a date and a source; you can list, snooze or complete it. | You mainly want to remember what you promised. |
| **kokpit** (Hermes plugin) | A personal notes vault: captures from chat, proposes next steps with checked quotes, keeps session receipts and open items. | You want a personal vault of everything. |
| **idea-board** (Hermes plugin) | Reads chats overnight and suggests evidence-backed ideas; clicking one opens a drafted prompt for you to send. | You want ideas surfaced for you to pick up in a new chat. |
| **Claude Projects** (Anthropic) | Groups chats and files with shared context. Its newer Projects beta is described as breaking one conversation into parallel work, showing what is done or waiting on you, and collecting the files produced. Availability varies by plan and organisation. | All your work is already in Claude. **Try this first.** |
| **Microsoft Teams Facilitator** | Detects tasks in Teams meetings; **Accept to sync** sends them to Planner. | Your problem is meetings in Teams. It already solves that. |

**What CAT adds, if you need it:** one place to catch things from *any* Hermes chat (not only a meeting), a choice that is yours (so ideas stay ideas), the same promise followed as a job under a project, and the finished work opened from the board. If a vault, a commitment list or your company's tool is enough, use that. For the board side alone, Hermes plugins such as kanban-empowered and duty-board also show "what needs you" and are built for people who run many agents.

## Setup, step by step

**You need:** Hermes Desktop on **Hermes 1.0.3 or newer**, and the free **hermes-genui 0.4.0 or newer** plugin, which draws the board. One more thing matters, and it is easy to miss: **hermes-genui must be able to run inside the Python the Desktop runs plugins in, and that Python has to be version 3.12 or newer.** Step 1 shows the one check.

> **One Python matters — not the ones hiding in folders.** The Python you may have installed on your computer, and an old `venv` folder inside the Hermes install, are not what runs plugins. The Desktop's gateway runs plugins in the interpreter that `hermes --version` reports. What was measured on 2026-12-15: Hermes on the test Mac reported Python 3.14.9, and hermes-genui 0.4.0 loaded fine. hermes-genui still needs Python 3.12 or newer (its file `core/catalog_text.py` requires it). If the check says 3.11, CAT's commands (`/cat catch`, `/cat todo`, and so on) still work, but the **board will not draw** until hermes-genui or Hermes moves to 3.12. CAT then says so in plain words instead of failing. Please tell the hermes-genui author if you hit this.

You do not need a model key or build tools. Setup help for Hermes itself: [hermes-agent.nousresearch.com/docs](https://hermes-agent.nousresearch.com/docs).

**Where to type commands:** in a terminal window (Terminal on a Mac), **not** in a Hermes chat. The `/cat …` commands later are different: those you type *in a Hermes chat*.

**1. Check the Python the Desktop runs plugins with.** Type one command in a terminal:

    hermes --version

*You should see:* a version starting `Hermes Agent v1.0.3` or higher, and a line `Python: 3.12` or higher (for example `Python: 3.14.9`). That line is the interpreter the Desktop's gateway runs in — the Desktop starts its gateway with the same `hermes` launcher, so this is the version hermes-genui and CAT load under. *If not:* "command not found" means Hermes is not installed for the terminal, so follow the Hermes setup page above. An older number: run `hermes update`. *If Hermes instead says* `no dependency environment is committed for this install; run hermes pm repair` (we saw this on a brand-new Hermes folder that had not been used yet): run `hermes pm repair` once, wait for "dependency environment repaired", then run `hermes --version` again.

Do not check a Python path from inside the Hermes folder instead. An old `venv` can sit next to the install and report a different version (3.11.15 on some machines) without being the interpreter that runs plugins; that number does not decide whether the board draws. If the board says hermes-genui could not be loaded by the Python that runs Hermes, check the interpreter it names and the error it reports: an older Python (older than 3.12) is the usual cause, but a missing file or a syntax error can produce the same message.

*If it says 3.11 or lower:* you can still install and use CAT's chat commands, but the **board will not draw** until hermes-genui or Hermes moves to 3.12. Updating Hermes may bring a newer Python; check again after `hermes update`.

**2. Install the two plugins.**

    hermes plugins install sagarmainkar/hermes-genui
    hermes plugins install leosgarza/chat-to-action-tracker

Once CAT is in the Hermes plugin list, you can also install it from Hermes Market inside Desktop.

*Optional: install exactly the release.* The line above takes the repository's latest state, which may be newer than the release. To install exactly the release tagged `v0.3.2`, use this line instead for CAT:

    hermes plugins install --ref "$(git ls-remote https://github.com/leosgarza/chat-to-action-tracker.git 'refs/tags/v0.3.2^{}' 'refs/tags/v0.3.2' | tail -1 | cut -f1)" leosgarza/chat-to-action-tracker

`git ls-remote` looks up the exact commit behind that tag and `--ref` tells Hermes to install exactly that commit. (The release page names the same commit; you can also paste its 40-character code after `--ref` yourself.)

*Installing CAT from a folder on your own computer instead* (for example a copy you downloaded or are testing): give Hermes a `file://` address with the full path to the folder, three slashes in a row:

    hermes plugins install file:///full/path/to/chat-to-action-tracker

A bare folder path does not work: Hermes reads it as a GitHub name.

*You should see:* an "installed" message for each. Hermes also prints `Warning: custom (unreviewed) source — not from the Hermes catalog.` for **every** plugin that does not come from the Hermes catalog, CAT and hermes-genui alike. That line is normal and is not a scan result; the scan's own verdict is the separate "Blocked" message described below. *If one fails:* check your internet, then run the same line again; installing twice is harmless.

*If Hermes stops the install with a **security warning** (this happened with hermes-genui when we tested):* that is Hermes's built-in scan doing its job, not a glitch. **Do not just override it.** Read what it lists. hermes-genui is a third-party plugin by someone other than CAT's author; it runs code on your computer once installed. Continue only if you trust the source after looking at what the scan flagged (the code is public at github.com/sagarmainkar/hermes-genui), or ask someone who can read code, or ask the hermes-genui author. If you do decide to proceed, the override is `--force`: `hermes plugins install --force sagarmainkar/hermes-genui`. **`hermes plugins install --help` does not say this**: it describes `--force` only as "Reinstall over an existing plugin", so a newcomer cannot tell from the help that it also overrides the scan. The scan blocked hermes-genui in our test with "Blocked (community source + caution verdict, 161 findings). Use --force to override."; we looked at the three findings rated high and they were example text in code comments. We did not read the other findings one by one, so we cannot tell you what they contain; that is why this is your trust decision, not ours. That is why `--force` was needed for hermes-genui, and only for it. Use it only for a plugin you have checked, and on your own machine. CAT itself installed from its public GitHub page without an override or a scan finding; we tested both install lines from the public page on 2026-12-20. If you would rather not, you can still use CAT's chat commands without the board.

**3. Check that both are turned on.**

    hermes plugins list

*You should see:* `hermes-genui` and `chat-to-action-tracker`, both enabled. *If one says disabled:*

    hermes plugins enable hermes-genui
    hermes plugins enable chat-to-action-tracker

**4. Open Hermes Desktop** (close and reopen it if it was already open) **and switch both plugins on inside Desktop.** `hermes plugins enable` is not the whole story: Desktop keeps its own on/off switch for each plugin, and in our test both showed **Off** there even though the terminal said enabled, so no CAT button appeared. In Desktop open **Hermes Market**, go to the **Installed** tab, and switch **CAT** and **Hermes GenUI** on. *You should see:* a **CAT** button in the left sidebar. (Two sidebar entries is normal: **CAT** redraws the board and opens it, and **Chat-to-Action Tracker (CAT)** is the last saved board, opened without redrawing. The second entry is not there yet at this point: it appears after the first time you press **CAT** in step 5.) *If you still see none:* check both switches in Hermes Market → Installed, then step 3 again, then restart Desktop.

**5. Press the CAT button.** *You should see:* the board opens on its own in the main window, with this line under its title: `Catching: Live ○ · Nightly ○ · By hand ●`. There is no "board is ready" message and no link to click. **The very first time you press it, Desktop may show an empty "Untitled chat" instead of the board.** That is expected and harmless: nothing is stored or sent. Press **CAT** once more (or open the new **Chat-to-Action Tracker (CAT)** entry in the sidebar) and the board opens. *If it says it cannot draw the board:* the message names the missing part. The usual causes are hermes-genui not installed or not turned on (steps 2 and 3), hermes-genui "could not be loaded by the Python that runs Hermes" (check the interpreter and the error it reports — an older Python, older than 3.12, is the usual cause: step 1), or "no Kanban yet" (see First 10 minutes).

What you see first depends on your setup. **Kanban not turned on:** the board says there is no Kanban yet and suggests `hermes kanban init`, then `/cat todo <code> Inbox`. **Kanban is on, no jobs yet:** the board says it has no jobs yet. **Jobs exist but none is linked to a project:** the board says so. In either of these last two cases, if you have no project, it suggests `hermes project create`; if you already have one, it offers `/cat todo <code> <project>` so you can use it. Existing unlinked jobs must be linked in Hermes's Kanban to appear under a project. **Jobs already linked to a project:** you see your normal project board.

**6. Try your first catch.** Open any Hermes chat that has a few messages in it and type:

    /cat catch

*You should see:* CAT asks you to agree once (type `/cat allow`, then `/cat catch` again). *In Hermes Desktop that takes four messages the first time:* `/cat catch` (CAT shows what it will look at), `/cat allow`, `/cat catch` again (it now says to type "catch this chat"), then `catch this chat`. Desktop does not let a plugin start the assistant for you, so the last message is yours to send. After that comes a short list of things worth keeping, each with the exact words. *If the chat is very short:* paste a few sentences after the command: `/cat catch <your text>`. *If it says there is nothing worth keeping:* that is a fine answer; nothing was saved.

## First 10 minutes

Pick the one that fits you.

### I'm starting empty

1. In any Hermes chat that has a few messages, say something with a promise in it, for example: *"I'll send a one-page guide to Dana on Friday."* Then type `/cat catch`. If the chat is very short, paste the words after the command: `/cat catch <your text>`. You should see a short list, each with the exact words. Nothing is created yet. (If CAT asks you to agree once, type `/cat allow`, then `/cat catch` again.)
2. Make sure Kanban exists **before** you choose the to-do. Press **CAT** and read the first line of the board. If it says "This Hermes has no Kanban yet", start it once in a terminal: `hermes kanban init`. If it says "Your Kanban is ready, but it has no jobs yet" (the usual case when Hermes Desktop is running), skip this step; running it anyway is harmless.
3. Choose the to-do: `/cat todo <code> Inbox`. Read the card it shows. If it looks right, `/cat yes <code>`. Inbox is a real project CAT makes once, when you confirm, so you do not need `hermes project create` first. (When the board has no jobs yet, its "What to do next" suggests `hermes project create "My first project"` instead. That also works: run it and use `My first project` in place of `Inbox`. Pick either one.) If you already have a project, use its name instead.
4. Press **CAT** in the sidebar. *You should see:* your job under **Inbox** (or the project you chose) in the **Portfolio** list, under "Work in motion". The **Inbox** tab itself shows no job line, only a folded "Job log" section, so look at the Portfolio.
5. Check: you can point to your own project, say whether it needs you, and press **CAT** again to redraw it. Done.

*What you should see on an empty board: the headline "This Hermes has no Kanban yet, so there is nothing to show." (Kanban not started) or "Your Kanban is ready, but it has no jobs yet." (Kanban started, no jobs), then "What to do next": `/cat catch`, then the Kanban or project setup line if one is missing, then `/cat todo <code> …`, `/cat yes <code>`, redraw. The switches card is below that, not above it. CAT does not create a job until you say `/cat yes`.*

### I already have jobs

1. Press **CAT** in the sidebar. *You should see:* your projects in the table, and the jobs that are waiting on you in the first list (a long list continues in “More waiting on you” lists beside it).
2. **Open the first list, "Waiting on you".** Tap the ⓘ on an item. That is the whole question: **is this mine to decide, or is someone else working on it?** Anything under *Work in motion* or *On hold, not on you* is not yours today.
3. Open a chat you had earlier this week and type `/cat catch`. Choose one item with `/cat todo <code> <one of your project names>`. That only **shows** the card it would make; nothing exists yet.
4. Read the card. If it looks right, type `/cat yes <code>` (if not, simply do not confirm; nothing was made). Only now is the job created, and CAT reads it back to confirm.
5. Press **CAT** again to redraw. *You should see:* the new job under that project.
6. If you like it, try `/cat live on` for a day. If you work across many chats, `/cat nightly` explains the nightly sweep and what it would cost before you turn it on.

*What you should see: your projects and the jobs waiting on you. If your Kanban has no jobs at all, it says "Your Kanban is ready, but it has no jobs yet." and leads with `/cat catch`; if you have no project yet it then shows `hermes project create "My first project"`, `/cat todo <code> My first project`, `/cat yes <code>`, redraw, while if you already have a project it skips creating one and asks you to choose it with `/cat todo <code> <project>`. If it has jobs but none is linked to a project, it says "You have jobs, but none is linked to a project yet." and leads the same way, with the same project choice; CAT does not move jobs that have no project — open one in Hermes's Kanban and set its project there. The switches card is below the first message in every case.*

*Nothing in these steps puts sample jobs on your real board. The board only reads; the only things CAT ever makes are the ones you confirm.*

## What the board shows

- **A morning brief.** One sentence, then three short lists: *Waiting on you*, *Work in motion*, *On hold, not on you*.
- **The reason behind each item that waits on you.** Tap the ⓘ. If nobody wrote a reason down, it says "No reason was recorded."
- **A tab for each project** (up to four by default, most active first; the Projects table lists up to 30). Where it stands, what finished this week, what needs you, a few honest numbers.
- **A chat section at the top of each project tab.** *Continue chat* opens the project's saved home chat, *New chat* starts a chat filed under the project (only when you press it), and *Recent chats* lists the project's other chats. A saved home chat is used only when it still exists, is not archived or hidden, and is filed under that same project; otherwise the tab says "This project has no live home chat. Nothing was sent." and shows no Continue button. CAT only reads your chat list to do this; it never creates, renames or archives a chat. Home chats are saved in `plugin-data/chat-to-action-tracker/project_homes.json` (`{"<project id>": {"home_session": "<chat id>"}}`), or in the file `project_homes_path` names in `config.json`. Those buttons are drawn only when your installed drawing tool declares (in its `capabilities.json`, as `"action_session_open": true`) that a button can open a chat without sending any text. Public hermes-genui 0.4.0 does not, so there the section is one plain sentence ("Your project chats are in the sidebar under <project>.") and no button. The check happens when the board is drawn, not when you tap: a saved board can still show a chat that was archived afterwards until it is redrawn.
- **A Hermes updates tab:** whether a newer Hermes is out. It never installs anything.
- **Caught, waiting for your choice** and **Finished**. A finished job shows the result's file name (the name only, never its folder) when a file is attached to it, or when it named a result file that is still on disk. To read it, type `/cat open <row number>` in a chat (`/cat open 1` is the newest Finished row); a drawing tool that can open things also draws that as a tap. Otherwise the row ends with that same command. Otherwise it says "Marked done; no result attached"; a written summary alone is shown as a summary, not counted as a result.
- **The board is a snapshot.** Redraw it by pressing **CAT** in the sidebar again. The saved page's own *Refresh* button does not redraw it.

| You see | It comes from |
|---|---|
| What waits on you, what is running, what is stopped, what finished this week, which project each job belongs to | **Your jobs** (Hermes Kanban), linked to a Hermes Project |
| Items caught from chats | **What you chose** with `/cat` (kept in CAT's own folder) |
| "Step 3 of 4", the next step, the weekly written summary | **Optional** plan files and notes. Not included with an install |

## Privacy and what it writes

**What it reads** (drawing the board never changes your Kanban or your Projects)

- Your jobs and projects: `<hermes home>/kanban.db` and `projects.db`. Every number, project tab and waiting row comes from these.
- Your CAT folder `<hermes home>/plugin-data/chat-to-action-tracker/`: `settings.json` (the three switches and whether the board may show quoted words), `pending.json` (the possible catches waiting for your choice), `sweep.json` (which chats the nightly sweep has read), `saved.json` (what each earlier choice became, so saving twice adds nothing) and `skips.json` (a fingerprint of each quote you skipped, plus, for new skips, a short title and code), plus the Hermes cron job list (to show whether Nightly is really on). If present, it also reads your optional setup files (`config.json`, `projects.json`), plan files under `plans/`, and your notes — `notes.json` by default, or the file `notes_path` points to.
- **By hand:** the one chat you point it at, from Hermes's own history of this profile (your words and the assistant's only), or text you paste. **Live:** only the message in front of the assistant in the chat you are in. **Nightly:** only chats in this profile that are new or changed since last read. Never other profiles, never tool output.
- **Where text goes.** By hand and Live: the AI you're already talking to suggests items; nothing goes to another chat, provider or destination. That chat already goes to your AI provider as it always does; CAT adds no second destination. CAT does keep the exact quote in its own local folder (`pending.json`) so it can check it and show it to you again — that stays on this computer. A passage you paste is also kept whole in `staged.json` (see below), with the same lazy cleanup. Nightly: to the model you named. If that is a hosted model, those words leave your computer.
- Besides the chat/model traffic described above (your chat's AI, or the model you name for Nightly if it is hosted), the only thing CAT itself initiates is the **Hermes updates** tab, which asks the public Hermes release page whether a newer version exists. A setting turns it off.

**What it writes**

1. The hermes-genui page store: one page called "Chat-to-Action Tracker (CAT)" (`<hermes home>/plugin-data/hermes-genui/...`). That is the board itself; it is not a job and not a note.
2. Its own folder, `<hermes home>/plugin-data/chat-to-action-tracker/`:
   - `settings.json` — the three switches, whether the board may show quoted words, and the nightly model/provider/time. Written only when you change a switch or turn the sweep on.
   - `pending.json` — the possible catches waiting for your choice, plus the choice you have not confirmed yet. **Suggestions only: none of this is a job.**
   - `staged.json` — the whole text you pasted with `/cat catch`, kept on this computer: it belongs to the one chat you pasted it in, and no other chat can read it. CAT stops using it after one catch (once its suggestions are checked) or after an hour, whichever comes first; a successfully checked paste is removed during checking. It is not deleted on a timer: only an expired paste is removed the next time you type a `/cat` command — before the hour, typing `/cat` does not remove a fresh paste. A live catch or the nightly sweep does not remove it, so if you don't type a `/cat` command again it can stay on this computer longer.
   - `skips.json` — fingerprints of quotes you skipped, so they are not offered again. New skips also keep the item's short title and code in this same folder, so `/cat unskip` can show you what you skipped and bring one back. **What is stored, and where:** the fingerprint, a six-character code, the kind of item, the time, and the item's short title, all in `skips.json` in this folder on your computer and nowhere else. The quote itself is not stored there, but the short title is proposed from the chat and **may repeat some or all of the original wording** (a short quote can come back word for word). Treat `skips.json` like the rest of your CAT folder. **Same words in two chats:** items from different chats are separate items, each with its own fingerprint. Un-skipping an item puts it back exactly as it was before you skipped it. So if you saved the words from chat A and skipped the same words in chat B, un-skipping B offers B again, while A stays saved and is never re-offered. Older skip files hold fingerprints only: `/cat unskip` lists those honestly as “no words kept” (it cannot show what they were), but a code shown there still brings that one back.
   - `saved.json` — a record of what each saved catch became (a card or a note), so saving twice adds nothing. **A record, not new work.**
   - `sweep.json` — which chats the nightly sweep has read.
   - `notes/` — one Markdown note per project, plus `inbox.md`. CAT writes a note only when you save or confirm one for a job or project; it never invents one. (The board reads `notes.json` by default; `notes/` is where saved ideas and decisions live.)
   - `refusals.json` — a log of lines the plain-language check refused (each once, with a count).
   - `hermes-updates.json` — what the release check last saw (the updates cache).
   - `.cat.lock` — a short lock while one of these files is being changed.
   - Your optional setup files live here too, but it only reads those.
3. **Only when you turn the nightly sweep on** (`/cat nightly on`), and nothing else outside CAT's own folder:
   - (a) one Hermes scheduled job, which `/cat nightly off` removes;
   - (b) one tiny script, `<hermes home>/scripts/cat_sweep_prepare.py`, which has to live there for Hermes's scheduler to find it. It starts with a line saying CAT installed it. **CAT never overwrites or deletes a file it did not write:** if a file with that name already exists without that line, CAT leaves it exactly as it is, makes no job, and tells you so. CAT replaces or removes only a script it wrote itself. `/cat nightly off` removes the script only if it carries that line. The script is written to a temporary file next to it and then renamed, so a half-written script never appears;
   - (c) see the next item for the jobs and projects you create by typing yes.
4. **Only when you choose it in chat** (the typed yes), and only through Hermes's own commands: one job (`hermes kanban create`, with an idempotency key, no assignee unless you name a worker, and without the chat quote unless you ask) or one project (`hermes project create`). Hermes keeps those; this plugin never writes Hermes's databases itself. CAT reads each one back before telling you it worked.
5. When you run the command line with `--out <file>`, that one file, which you name yourself.

**Suggestions are not work.** `pending.json` holds *suggestions* — possible catches, nothing created. `saved.json` is a record of what you chose, not a new job. The only work CAT creates is one Kanban job or one Hermes project, and only when you type the matching yes. Nothing else becomes a job.

**Showing a quote on the board is not sharing a quote.** `board_quotes` in `settings.json` only decides whether the board may display the exact words of a caught item; it is off by default. When it is on, those words may also appear on the saved GenUI board CAT writes (still only on your computer), while the exact words remain in chat and in `pending.json`. Sharing a card quote is a separate choice: adding `share-quote` to your choice puts the quote on the job card, and anyone who can see that Kanban card will read it. The board setting never shares, sends or copies anything out.

Drawing the board writes none of your jobs, projects or notes. It saves the one genui page and may append to the refusal log if a line is refused. It never writes anywhere outside your Hermes folder, apart from the file you name in item 5. The demo writes to a new temporary folder, or to a folder you name with `--out`.

*Upgrading from a pre-release build?* If a folder named `plugin-data/mission-control-board/` exists, CAT moves it to `plugin-data/chat-to-action-tracker/` the first time it needs it (and never overwrites a new one).

## FAQ

**The CAT button is not in my sidebar.** Both plugins must be installed and enabled (steps 2 and 3), switched on in Desktop (Hermes Market → Installed, step 4), and Desktop reopened.

**`/cat` does nothing, or says it is not a command.** The plugin is not enabled in the profile you are chatting in. Run `hermes plugins list` in that profile.

**It says there are no jobs.** Then your Hermes has no jobs yet, or you are looking at a different Hermes home or profile than the one holding your work. Start with `hermes kanban init` only if you have never used Kanban. CAT reads one Hermes home's `kanban.db`, not every board.

**My project has no tab.** By default there are up to four project tabs. The Projects table (up to 30 open projects) lists the rest. You can pin or merge tabs in the optional setup file.

**It says "No next step yet" or does not show "step 3 of 4".** Those come from an optional recorded plan. Without one, a project can still show finished and running jobs.

**Does it use my model or cost money?** The board does not: it draws with fixed wording and calls no model. `/cat catch` and the live listener use the assistant already in your chat, so they add a little to that chat (see the table above). The nightly sweep uses the model you name, once a night, and only when something changed.

**Why does the live listener sometimes say nothing?** By design: it stays quiet in short chats, waits a few messages after each line, and never repeats a quote you skipped.

**Why did the nightly sweep file nothing?** Check the strip on the board: it says when the sweep last ran and what it did. "Nothing new in your chats, so no model was used" is a normal night. If it says the night was started but nothing was filed back, your Hermes profile may be limiting which tools a scheduled job may use; the job needs the `cat_catch` tool. Turn nightly off and on again after allowing it.

**What does "N chats still waiting to be read" mean?** The nightly cap (8 chats, about 20,000 characters) left some text for another night. Nothing is dropped. The count includes a batch that has been chosen but not filed yet, so it can read a little high for a moment.

**Can the assistant save things for me?** No. It can only suggest. A save, confirm, skip or un-skip happens only when *you* type the command and press Enter — the assistant's tool refuses to un-skip just as it refuses to save. On the public hermes-genui 0.4.1 the board's rows are read-only: tapping one does nothing, so you always type the command yourself (a row's small text names the command; where it says "puts … in your message box", that is not true on 0.4.1).

**I pasted text and the first line is missing or trimmed.** Hermes may trim whitespace around a command's text before CAT receives it. CAT does not change the text further.

**Project buttons on the sidebar board show as plain words** (for example "Go deeper — ask in your project's chat."). Out-of-chat project buttons appear once a drawing tool that supports them is installed; until then CAT shows words rather than risk a button that opens a blank chat. Buttons drawn inside a chat are not affected.

**The ⓘ details do not open.** The pop-out needs a recent hermes-genui. With 0.4.0 the same answers appear in a folded section at the bottom of the Portfolio, called "Why does this need me?".

**Does it go online?** Only the *Hermes updates* tab asks the public Hermes release page whether a newer Hermes exists. Everything else stays on your computer, apart from the model calls described above.

**What is optional?** Plan files, written notes, the setup files below, the live listener, the nightly sweep and the Hermes updates tab.

**Why a cat?** A cat *catches* what slips through. Mostly, though, it is easier to remember than the full name.

## Optional setup files

You never have to create any. If you want to change something, make the folder `plugin-data/chat-to-action-tracker` (inside `plugin-data`) inside your Hermes folder and copy the example files from this repository into it:

| Copy this | To this | What it does |
|---|---|---|
| `config.example.json` | `plugin-data/chat-to-action-tracker/config.json` | Rename its tabs, choose how many project tabs show, list job-name prefixes that are routine (so they stay out of the way), and switch the Hermes updates tab off (`"hermes_updates": {"enabled": false}`). |
| `projects.example.json` | `plugin-data/chat-to-action-tracker/projects.json` | Give a project a friendlier name, choose which projects get their own tab, or merge several projects into one tab. |

Both can also hold `project_homes_path`, the file of saved home chats (see *What the board shows*). Every line in both files is optional. Leave one out and the normal behaviour stays.

## If something looks wrong

- **The button says it cannot draw the board:** hermes-genui is not installed or not turned on (see Setup), or it says hermes-genui "could not be loaded by the Python that runs Hermes": check the interpreter and the error it reports. An older Python (it needs 3.12 or newer) is the usual cause, but a missing file or a syntax error can look the same; fix what the error names.
- **One tab says "This part of the board could not be drawn right now":** only that tab is affected. The rest is fine and the next redraw tries again.
- **The board is out of date:** press the CAT button again.

## Licence and credit

MIT. Free to use, change and share; see `LICENSE`.

The board is drawn with **[hermes-genui](https://github.com/sagarmainkar/hermes-genui)** (MIT), made by its own author, and cannot work without it. See `NOTICE`. The comparison above credits the plugins and products it mentions; they are other people's work.

---

# Developer notes

## What is in the repository

| Path | What it is |
|---|---|
| `cat_tracker/` | The engine (Python, standard library only). `build_front_door.py` is the entry point; `pm_board.py` draws the Portfolio; `first_project.py` writes the three empty-board messages; `brand.py` holds the product name and tagline (the one place to rename it; also change `desktop-src/config.json`, `plugin.yaml`, the README title and `dashboard/manifest.json`, which a test keeps in step); `safety.py` keeps one bad line from freezing the board; `sources.py` is the add-on seam. |
| `cat_tracker/cat_*.py` | CAT. `cat_engine.py` is the shared capture engine (one passage in, a few quote-checked suggestions out; it never writes); `cat_sessions.py` reads one chat from Hermes's history (read-only); `cat_actions.py` makes the owner's choices through the Hermes command line; `cat_store.py` keeps the waiting list, skips, saved records and notes; `cat_settings.py` holds the three switches; `cat_chat.py` is the `/cat` command and the `cat_catch` tool; `cat_board.py` draws the strip and the lists (read-only); `cat_live.py` is the live listener (the guidance hook and the one line); `cat_sweep.py` is the nightly sweep (the cron job, the nightly read, the filing and the honest note). `skills/catch-this-chat/` tells the model when to use it. |
| `dashboard/plugin_api.py` | The Hermes plugin backend: `GET /health`, `POST /refresh`. Reads `<hermes home>/kanban.db` and `projects.db`, saves one hermes-genui page. |
| `desktop/plugin.js` | The one built Desktop bundle (the sidebar button). Built from `desktop-src/` with `node scripts/build_desktop.mjs` (`--check` proves it matches the source). Uses only `@hermes/plugin-sdk` and React. |
| `samples/` | Fictional sample data (`build_samples.py` builds a sample Hermes home in a folder you name; it refuses a folder that already holds something), test fixtures and the sample workspace. |
| `tests/` | Unit tests plus `desktop_contract.mjs`. |
| `METHOD.md` | The one-page method, usable with any AI. |

## Requirements

- Hermes `>=1.0.3`, hermes-genui `>=0.4.0`. Drawn and checked with upstream commit `3be6fa7` (0.4.0) and with upstream `dev` commit `b3a09ba`, which adds the ⓘ details pop-out. On 0.4.0 the same answers appear in a folded section instead.
- Inside Hermes there is nothing to think about: it runs the plugin with its own Python.
- Running the engine yourself (`demo.py`, `python3 -m cat_tracker`, the tests) uses only the standard library, but **drawing a board with hermes-genui needs Python 3.12 or newer**: hermes-genui's `core/catalog_text.py` (both 0.4.0 and dev) uses a 3.12-only f-string, and its store uses `datetime.UTC`. On an older Python CAT says so in plain words ("hermes-genui could not be loaded by the Python that runs Hermes") instead of crashing. Without hermes-genui the engine tests run on Python 3.9+. This is an upstream limit to tell its author about; CAT does not patch hermes-genui.
- **Upstream hermes-genui limits what a board can contain.** A button block needs a message that does not start with `/`, `@` or `!`. CAT's switches and choices are therefore plain list rows, not buttons. A row's small text says it "puts" its command in your message box; that only happens in a drawing tool that can do it. On public hermes-genui 0.4.1 tapping a row does nothing, so type the command yourself. A test walks the board and fails if a button that upstream would refuse is ever added, because upstream replaces the whole Portfolio tab when that happens. Run the tests with `HERMES_GENUI_PLUGIN` set so the real GenUI checker runs on every board.

## Try it without Hermes data

    python3 demo.py                                                  # fictional sample, written to a new temporary folder (path printed)
    python3 demo.py --out <folder>                                   # same, into a folder you name
    HERMES_GENUI_PLUGIN=<hermes-genui folder> python3.14 demo.py     # also runs hermes-genui's own checker
    python3 samples/build_samples.py <folder>                        # only the sample Hermes home; the folder must be new or empty

## Tests

    python3 -m unittest discover -s tests
    HERMES_GENUI_PLUGIN=<hermes-genui folder> python3.14 -m unittest discover -s tests   # adds the GenUI checker
    HERMES_DESKTOP_NODE_MODULES=<folder with react, react-dom, jsdom> node tests/desktop_contract.mjs
    hermes plugins validate .

The backend tests need `fastapi` (present in Hermes's own Python) and are skipped otherwise. The live listener, the nightly sweep and the whole catch-to-note path are tested end to end in a temporary Hermes home with a stand-in model and a stand-in `hermes` command; one test drives the real `hermes cron` command inside a throw-away `HERMES_HOME`. **Not tested:** a real scheduled run, and a real click in the Desktop window.

## Use the engine on its own

    python3 -m cat_tracker --out board.json                        # reads $HERMES_HOME (default ~/.hermes)
    python3 -m cat_tracker --board-id <existing board id> --write  # update an existing GenUI board in place

## One bad line never freezes the board

A line the plain-language check refuses is replaced by a plain fallback ("A job is paused, open it for details"), logged once (`<hermes home>/plugin-data/chat-to-action-tracker/refusals.json`), and the rest of the board still draws. A tab that fails becomes a one-line notice; the other tabs are unaffected. See `cat_tracker/safety.py`.

## Adding your own data (the source seam)

`cat_tracker/sources.py` defines `ProjectSource`. An add-on supplies extra projects, notes or reads from outside this repository: list its folder in `source_paths` and its module in `source_modules` in `config.json`.

## Notes for maintainers

- Quote verification is exact (no whitespace normalisation). The skip and idempotency fingerprints deliberately *do* normalise whitespace so the same words dedupe.
- The nightly job's model must be allowed to call the `cat_catch` tool. A profile whose scheduled-job toolset leaves it out can start the job but cannot file; the board then says the night was started and nothing was filed back.
- Screenshots in `docs/screenshots/` are made-up sample data. Pictures 1–4, 7 and 8 are the real upstream hermes-genui 0.4.1 bundle in headless Chrome, drawing the board that `python3 demo.py` builds from `samples/build_samples.py` (isolated sample home, switches at their shipped defaults). Pictures 5 and 6 are illustrations: the chat window is drawn for the picture; the grey boxes are CAT's real reply text, produced by `cat_chat` against the same sample. `samples/build_samples.py --illustration-switches` is the explicit path for a shot that needs the strip lit — never change the shipped defaults for a picture.

- The optional install line in Setup offers to pin CAT to the commit behind the tag `v0.3.2` (the version in `plugin.yaml`). A commit cannot hold its own hash, so the release is tagged when it is published: `git tag -a v0.3.2 -m "CAT 0.3.2"` on the published commit, then `git push origin v0.3.2`. When the version changes, change the tag in that line to match.

## Known limits

- Continue chat, New chat and the recent-chat buttons need a drawing tool that declares `action_session_open`; without it they are not drawn (a public renderer would send their text instead of opening a chat). Without that capability each project page still shows one fixed sidebar sentence, and when the project has no live home chat it also shows "This project has no live home chat. Nothing was sent." (on the sidebar and with `--for-chat`). CAT does not draw that sentence inside the drawing tool itself.
- The project table and list rows are read-only on the board; they do not jump between tabs.
- Machine-style wording inside a job *title* shown on a project tab is passed through unchanged; only blocked reasons and Portfolio lines are rewritten to plain words.
- When more items wait on you than can carry their “Why does this need me?” help (12 pop-outs, 8 in the folded text), the list says how many have no help and where to see each one. Short lists show no such note. The Finished list shows when it was drawn, because its row numbers belong to that drawing: redraw the board before typing `/cat open <number>` if anything has finished since.
- **The Portfolio draws only so many rows.** *Waiting on you* shows its first 12 rows, then up to six more lists called “More waiting on you”, 12 rows each: at most 84 waiting rows in all. Past 84, the rest are not drawn at all, and a line on the page says how many. *Work in motion* draws at most 12 rows, and *On hold, not on you* draws at most 12 rows; each says on the page how many more are not shown. The numbers in the titles and the notes on the page are the true counts (when more than 12 wait on you, the first *Waiting on you* list is titled for its 12 rows, so read the total in the note under the lists). Your Hermes job board has every job, drawn or not.
- No GitHub tab and no editable ("living") board in this release.
- Only the *Waiting on you* rows use upstream hermes-genui's own details (`info`, shown behind the ⓘ). Other Portfolio rows, table rows and chart bars still carry an older `{label, note}` details field that upstream hermes-genui does not draw; they are not relied on.
- The "Why does this need me?" pop-out shows how long a *stopped job* has waited. For a plan step or a project note no wait time is recorded, and it says "Not recorded."
- One chat at a time: no merging of repeated catches across chats yet, and no hosts other than Hermes.
