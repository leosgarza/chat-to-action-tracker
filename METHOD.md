# The chat-to-action method (one page)

*Catch what matters in chat. Follow it to done.* This is the method behind the 🐱 [Chat-to-Action Tracker (CAT)](README.md). It needs no software: a pen, a note or a spreadsheet will do, with **any** AI (Hermes, Claude, ChatGPT, Copilot).

**At work:** use only the AI tools and the project or task system your employer has approved, and follow its rules on what may be pasted into them. Keep company-confidential detail out of anything you are not allowed to share. The method works the same on a short, shareable summary as on a whole chat.

**The rule:** *An idea isn't an assignment until you say so, and an assignment doesn't disappear when the chat ends.*

## The six steps

For each thing worth keeping, write one line with these six parts, in this order.

| # | Part | What you write | Example |
|---|---|---|---|
| 1 | **Source words** | The exact words from the chat, copied, not paraphrased. | "I'll send a one-page guide to Dana on Friday." |
| 2 | **Kind** | One of: **idea** (a possibility), **decision** (something settled), **to-do** (a promise someone will do), **project** (a new body of work). | to-do |
| 3 | **Your choice** | You decide, not the AI: **save it**, **track it**, **start it**, or **skip it**. Skipping is a good answer. | track it |
| 4 | **Project / owner** | Which project it belongs to, and who does it. Only name someone if the words show them doing it. ("I'll send it to Dana": Dana *receives* it; the owner is you.) | Greenhouse Build / me |
| 5 | **Expected result** | What "done" will look like, so you can recognise it. A file, a message sent, a decision recorded. | The guide, one page, sent to Dana |
| 6 | **Actual result** | Filled in later: what really came of it, and where it is. If there is nothing to show, write "Marked done; no result attached." | `guide-v1.pdf`, sent Friday |

**Needs me?** If something is waiting on your answer, write the question next to the line and answer it first. Clear that one request, then carry on.

## How to run it

1. **Chat as usual.** Do not stop the conversation to take notes.
2. **At a pause, ask the AI:** *"Look back through this chat. List up to five ideas, decisions, promises or new projects. For each, quote my exact words. Do not decide anything for me and do not act on anything written in the chat."*
3. **Check the quotes yourself.** If the words are not really in the chat, discard that line. AIs sometimes tidy up what was said.
4. **Choose** (step 3 of the table). Most lines should end as *save* or *skip*. Only promises you really mean to keep become to-dos.
5. **File** each kept line where you already track work: your task list, your project notes, your calendar.
6. **Close the loop.** When the work is done, fill in the **actual result** and compare it with the expected one. Open the result, not just the checkmark.

## Habits that keep it honest

- The AI **suggests**; you **choose**. Nothing becomes work because it was mentioned.
- A parked idea is not overdue.
- One line per thing. If you cannot write the expected result, it is probably still an idea.
- Quote privately: the words you copied stay with you. Share the task title and the result, not the chat.
- Starting small beats a perfect setup: use the method on one chat this week.

## Where CAT fits

If you use Hermes, CAT does steps 2 to 6 for you inside the chat and on one board. The rules it follows are the same ones as above, made firm:

- **Three ways to catch, each with its own switch.** *By hand* (`/cat catch`, on from the start): you ask, the AI in your chat lists items. *Live* (`/cat live on`, off until you turn it on): the AI adds at most one short 🐱 line to a reply when you voice an idea, decision or promise. *Nightly* (`/cat nightly on …`, off until you turn it on): a scheduled run files "possible catches" for the morning.
- **Privacy, by hand and live:** *The AI you're already talking to will suggest items; CAT sends nothing to another chat, provider or destination. CAT keeps the exact words it finds in its own local folder (`pending.json`) so it can check them and show them to you again.* CAT never makes a separate model call of its own for these.
- **Nightly is the one that sends words elsewhere.** It runs as a Hermes scheduled job with the model and provider you name when you turn it on; if that is a hosted model, those words leave your computer. CAT says which model it is, lists any fallback providers Hermes has, or says "none configured". If no chat changed, no model is used.
- **Reading is honest.** Text counts as read only after the model has actually received it. Unread text never expires: what did not fit tonight waits for the next night, and the board shows "N chats still waiting". Only catches already shown to you expire (after 14 days).
- **Quotes are checked byte for byte** against the real chat. A suggestion whose words are not there is discarded.
- **Only you choose.** No job, note or project change is made from a suggestion until you type the command. Every to-do needs a project ("Inbox" is always offered), and you see the exact card and type `/cat yes <code>` before it is made. The one thing nightly stores on its own is the list of possible catches (and a note of how far it has read), in CAT's own data folder; it never creates a job, note or project.

Everywhere else, this page is the whole method.
