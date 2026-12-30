# Bullpen

A local web page that shows every AI agent on this Windows PC as a character in a pixel-art office. Each tool has its own department. Subagents are chudlings, small creatures that burst out of a nest and roam the office as a swarm.

## Before the first start

You need Windows 11, [uv](https://docs.astral.sh/uv/getting-started/installation/) and Git. uv gets the right Python by itself. Bullpen shows the AI tools that you have: Claude Code, Codex, OpenCode, Ollama, ComfyUI and others. The manager and most helpers use Claude Code and your own Claude plan, so install it and sign in first.

Helpers only go into projects under `dev\projects`, `dev\tools` or `dev\scratch` on any drive, such as `C:\dev\projects\shop`. New projects go to `D:/dev/projects`. If you have no D: drive, change `ROOT` in `src/bullpen/project/workspace.py`. The place where Bullpen looks for ComfyUI is `COMFY` in `src/bullpen/control/here.py`.

## Start it

Double-click `bullpen.cmd`, or run:

```
uv run bullpen
```

It opens the page that can also send messages. That page has a new address at every start, and its link works once. For another one, press Enter in the Bullpen window or start `bullpen.cmd` again. After a restart an old page says that it is closed and leads to the page that only looks, where one press on "Open the page that can act" opens a new one. A page on a paired phone goes on by itself. The link is only traded for the right to send by a browser that you use. Another program that gets hold of it first is refused and does not use it up. http://127.0.0.1:8770/ is only to look at: it releases nobody, starts no council and closes nothing. It can only tidy up: mark or dismiss the chudlings' reports, stop a council and open the folder of one. Its buttons for the manager, the loudspeaker, a meeting, a new project and Release open the page that can act in a new tab. For another port, use `bullpen.cmd 8771` or `uv run bullpen --port 8771`. You need [uv](https://docs.astral.sh/uv/).

Close the window, or press Ctrl+C in it, to stop.

## What the signals mean

| At the desk | Meaning |
|---|---|
| Typing, code on the screen | Working |
| Sitting still, app window on the screen, green text | Its own turn is over, but something it started still runs, or the tool still calls it busy |
| Hand up, yellow `!` | Needs you |
| Turned to you, green check | Its turn ended in the last 10 minutes. That does not mean the job is done or went well |
| Leaning back, screensaver | Idle for up to a day |
| Head on the desk, z's | Idle for more than a day |
| Sitting still, app window on the screen, blue text | Open, but it does not say what it is doing |
| Pale, screen off, "Not seen for 5m" | Its tool could not be read just now, so this is how it was last seen |

New sessions walk in through the front door, and people who finish walk out. Everybody stays at their own desk, idle or not.

**Chudlings.** Each one is one running subagent. A new one leaves the nest, runs past its lead and joins the pack in the hall. It dashes off now and then, and always when its real activity changes. It carries a tool that fits its present step: a book when it reads, a magnifier when it searches, a wrench when it edits or runs something, a net when it is after a bug or runs tests. No tool means that the step says nothing about it. It cheers when its tests pass and slumps when a step fails. When the subagent ends, its chudling runs to its lead, says bye and withers, about 12 seconds in all. A subagent's own subagents are smaller and run on a dotted leash behind it. Every lead has a colour, on its chair and in the list, and its whole team wears it. 

**The manager.** Click the owl, or "Ask the manager", and type what you want in one text box, in your own words. It is done at once, without a button to confirm. If it is not clear who you mean, it asks. It never approves a permission prompt. Drop an agent on it, and your next message is about that one. While it is busy your next words stay in the box until you send them. Things you can type:

| You type | What happens |
|---|---|
| `Tell [name] to run the tests` | That agent gets a message |
| `Tell everyone to finish and commit` | Everyone who can be reached gets it once. The answer names the others, and the list says why |
| `Pass on what [name] said to [name]` | The last answer of the first goes to the second, as a claim to check |
| `Release 3 more chudlings`, `Call them back` | Helpers go out, or stop. Right after a release, `3 more` and `stop them` are enough, and `3 more` keeps the project and the task |
| `Start a new Codex in [project]` | It opens in a window of its own and asks you for permission there, as always |
| `Load the fast model on the evo`, `Stop comfyui`, `Open a claude on the evo in [folder]: [task]` | It is done on that computer, see Computers. Whatever ends something comes back as one question first |
| `I want this project: a page where my club can sign up` | A team is hired for it, see A whole team |
| `Let [name] and [name] talk about the login page` | They meet at the table, see Meetings |
| `Ask the council whether tabs or spaces are better` | Several models answer, vote and give a verdict, see The council |
| `Who is stuck?`, `TLDR`, `What did I miss?` | A short answer from what everyone did |
| `Usage left?` | The figures from the blackboard, without asking a model |

Above the chat is the report: who needs you, what happened since you last looked, what the chudlings found and what usage is left. All of that is read from files and costs nothing. "Write the summary" asks Claude for a line about each agent.

**A whole team.** Type "I want this project: a page where my club can sign up" to the manager, or say it to everyone. It plans the parts and opens 2 to 5 agents, each in a window and a folder of its own, without asking you to confirm. It says who was hired, for what and where. They are Claude Code unless you name Codex or OpenCode. Each is told to use its own subagents, and one of them joins the parts at the end. New projects go to `D:/dev/projects` (`ROOT` in `project/workspace.py`). In a project that is there already they work in git worktrees beside it, and your own checkout stays as it is. All of this counts toward your plan. If the first window asks whether you trust the folder, answer it there: the others open after that.

Then you can type "how is the project going?", "add another worker who writes the docs", "join the parts" or "stop the team". If a window could not be opened, "start the rest" tries it again. Stopping closes only the windows that Bullpen opened, and says so if one stays open. Files, folders and branches stay. With an agent picked, name the team to add a worker to it. After a restart Bullpen still knows its teams, from `~/.bullpen/projects.json`, but opens no window by itself.

**Loudspeaker.** One message to everyone. Someone who is busy gets it when free, for up to half an hour, and until then you can cancel it, one by one or with "Cancel all". "Cancel everything" typed to the manager does the same. A chudling gets it through its lead. The panel names whoever cannot be reached and says why. A small letter over someone's head means that Bullpen saw the message arrive.

**Meetings.** Drag two to five agents to the meeting table, or press "Meeting", and type a topic. Or tell the manager: "let harbor and pier talk about the login page". Claude Code, Codex and OpenCode sessions can take part. A line names whom it interrupts, who is left out and why, and how many turns it uses, before anything is sent. Only idle agents are asked. After a typed request you have 8 seconds to stop it, and "stop" or "no" is enough.

**Stopping.** While a council or a meeting is about to start or goes on, a line above the box in the manager's chat says so, with a button that stops it. Typed words work too, also angry or misspelt ones such as "NO WAIT STOP" or "stop teh council". If the manager is still thinking about your last order, a typed stop ends that order before anything is sent. Stopping one thing does not stop the other, and the line shows what still goes on.

Everybody answers the topic first. Then each gets the others' answers, marked as written by other agents, and reacts once or twice. At the end one short Claude call says what they agree on, where they differ and what you have to decide. Every message tells them only to answer and to change no files, but Bullpen cannot stop an agent from doing more. Quotes are cut to fit: with five agents, or in a small terminal window, each reads only about the first 10 to 15 words of every other answer. The line beforehand says whose window is small, and a window too small for the messages keeps its agent out. The same goes for a conversation that is open in two terminals. The summary gets the full answers, up to a limit. Whoever does not answer within five minutes is left out of the rest. You can stop a meeting at any time. What was typed already stays typed. If only the summary fails or is stopped, you can ask for it again, which uses another Claude call each time.

**Answering.** Open the brain of an agent that needs you and press "Answer it". You see what its terminal asks, and your answer is typed there.

**Release the swarm.** Every press sends a real helper to each running agent that has a conversation to read, on this PC and on the other computers, up to eight at once. Agents without a helper come first, then those at work, then the latest. A helper races around the office, stops beside its agent in that agent's colour and is tied to it by a cord. It is told what the agent was last asked, what it said and did and what just failed, with the passwords and keys Bullpen can recognise hidden, and looks for what would help with exactly that. Then it stays and watches, which costs nothing, and looks again when its agent does something new, two minutes apart at least. It leaves when its agent is gone or has been idle for ten minutes, after an hour, or when it has used up its share. What it found stands in the chat of its agent: open "Chudlings found 3 things for it", read them, and press "Give it this" or "Give it all 3". The agent then gets them as notes to check, not as orders. What is too long to type into a Claude window goes into a file under "Given to agents" in the folder of the reports, and the agent is told to read it. Nothing reaches it without that press. All reports are under Reports too. If the agent works on a project in the dev folder, the helper can read that too. For one on another computer or without a project, the conversation is all it gets. OpenCode chats get none, because they are often with a model on your own computers and a helper would send them to Claude or Codex. Ollama, ComfyUI and desktop apps have no conversation that Bullpen can read, so they get none. When it finds something it runs to its agent with a paper, and the note on the desk counts the findings. With a task or a project, typed to the manager or in the panel, helpers go to the project instead. They can only list, search and read files in that folder. Files whose names look like secrets, such as `.env` and keys, are closed to them. So are files that git ignores, files with what looks like a password, key or token inside, and what could not be checked: files over 1 MB, links, and whatever is left after five seconds of checking. The answer to the press says how many were closed. The check knows typical shapes only, such as a password in a `docker-compose.yml`, a properties file or XML, so an unusual secret can stay open. This uses your Claude plan: each Claude helper stops at about $0.50 of use, and one of Codex or Ollama after three looks. One look takes five minutes at most. The button says how many more can go and what they can use, or that all eight are out. Those that have reported and only watch make room for new ones. A key held down counts once. The rest of the swarm runs past every desk too.

**They do the work too.** What a helper finds worth doing goes to another one at once, which edits the code in its own copy of the project and adds a test where one belongs. One press can lead to 6 of those, each for up to about $0.75 of your Claude plan. "Release 2 chudlings on shop to ..." sends them straight to work on your own words. The result is a commit in no branch (under `refs/chudlings/`), and your files stay as they are. It stands in the chat of the agent with "See the change", and with one press the agent gets it to check, test and take over. In the office, one that does a job wears a hard hat and hammers, and a green crate on its agent's desk holds what is finished. Click the crate to look at it. The list says "2 jobs done" beside the agent. They cannot run anything, so nothing they made has been tested yet. This needs a project with git on this PC, so agents on other computers get only findings.

**What the chudlings found.** Under "Reports". The last 50 reports, also after a restart. Finished jobs stand first, then one pile for each agent, folded, with how many are new. "Mark read" and "Dismiss 9 read" work on a pile, "Mark all read" on everything. A finished job is only put away by itself. "New" goes away when you open one, and comes back if its helper finds more. If a lead leaves, its helpers join another one, and what it had got stays counted as its own. Filter by project, copy a report, or dismiss it. Each is a file in `Bullpen Memories/Chudling reports` in your user folder. Dismiss moves it to `Dismissed` in there, and nothing is ever deleted. A helper that was out when Bullpen closed keeps what it had found by then. The passwords and keys Bullpen can recognise are hidden, but a report can still quote your code.

**Map.** Click someone who has chudlings, or press "Map" under "More" in a brain or beside the zoom buttons. It shows the agent in the middle, its chudlings around it and theirs around those, tied by ropes in the team's colour. Released helpers hang on the lead they joined. Each plate says what they do now, for how long, and how many tokens the model holds in mind if its tool says so (Claude Code only). Light dots in the team's colour run out when one is started, gold ones run home when one is done. A rope goes round whoever stands in its way, so it never seems to belong to a third one. When a lead goes and its chudlings go with it, no gold dot runs, because none of them reported. Whoever ends stays as a stump for two and a half minutes. The page only knows of those that ended while it was open, and of those that ended while it had no contact it says when they were last seen. Drag to move, use the wheel to zoom, and click someone to read their brain beside the map. On the keyboard the arrow keys go from one to the next, Shift and an arrow moves the map, Enter opens a brain and Escape goes back. While the map is open newcomers are added at the edge and nobody moves. "Fit" lays everybody out afresh.

**Blackboard.** What is being worked on now, and how many agents are on it. A project is a real folder at `X:/dev/projects/<name>`, `X:/dev/tools/<name>` or `X:/dev/scratch/<name>` that an agent's recent tool calls touched (`PROJECT` in `src/bullpen/board.py`). An agent with no such folder is listed by its session name, in blue. The line at the bottom shows usage and spending.

**Computers.** Press "Computers" for what runs on this PC and on the other computers: the AI programs with their state, how long they run and their memory, the models with until when they stay loaded, who uses the graphics chip now and what waits. In the page that can act there are buttons: start, stop and restart Ollama, ComfyUI, Claude remote and the OpenCode service (on another computer only the services of your own account: ComfyUI, Claude remote and OpenCode web), load and unload a model, stop ComfyUI's present job, clear its queue and empty its memory, and open a new Claude Code, Codex or OpenCode in a project folder, with a first task if you like. Before a model is loaded it says whether it fits, what would have to go first and whether a picture has the chip. What would interrupt work says whose, and asks once more. Afterwards Bullpen looks and says what it saw, such as "Started. It answered after 3 s." or "Did not come up", with the reason. The list of what was done stands at the bottom and is kept in `~/.bullpen/control.jsonl`. "Not from here" only shows: Docker, the lab machines, SSH, Tailscale and what belongs to the system. A new agent on another computer gets a place in its room, and you write to it there as to "Claude on EVO". It works in the folder you chose, in a conversation that goes on after a restart. "Put away" takes it out of the room and leaves the conversation on that computer.

**Graphs.** "Graphs" in the same window shows the processor, the graphics chip, the memory and the graphics memory of this PC and of the other computers, over the last 15 minutes to 24 hours. Bullpen measures every 5 seconds, also while no page is open, and keeps a day of it in memory, so the graphs start empty after a restart. A time without a reading is a gap in the line. On the longer ranges a point is an average, but the peaks count every reading. A graphics chip without much memory of its own, such as the one of an EVO, uses the main memory, so its graphics memory is counted in both.

**Usage and spending.** Only what a tool reports itself: Claude's limits from its own `/usage` command, Codex's limits and OpenCode's cost count. `/usage` costs nothing. If a Claude Code version ever ran it as a real prompt, the board says so and stops asking.

Click someone, in the office or in the list, to open their conversation: what they were told and said, with one line for the steps in between. Click such a line, or "What it did", for every step: what they were told, thought, said and ran, and what came back. "Details" has the facts, and "More" the rest: the previous and the next agent, its terminal, the manager, the map and the Memorizer. "Thought privately" means the tool saved the thought blank or encrypted. Click a department sign to zoom in on that room. Zoom with the wheel or `+` and `-`, drag the floor to pan, press `0` to see everything.

**Talk to them.** The box at the bottom of a brain goes to that one agent, and the conversation above it holds its transcript and your messages together. Enter sends, Shift+Enter starts a new line. It says whether the message arrived and shows the answer, and both show as speech bubbles in the office. If the agent is working, your message waits until its turn ends, for 30 minutes at most, and you can cancel it (Codex and OpenCode keep it themselves). A message for a chudling goes to its lead, who is asked to pass it on. If the chudling finishes first, the message is not sent, and you can take it to the lead instead. What came of it is then in the lead's chat. A helper that you released reads your words at its next step. If it only watches, it looks again at once with them, out of what is left of its share. The chat says which of the two it is. One that is through hears nothing any more, but you can send another one with the words you typed. If no Ollama model is loaded, pick one: it is loaded only when you press the button that says so. For a desktop app, Bullpen copies the message and shows the app, and you press Ctrl+V and Enter. Its answer stays in the app. ComfyUI makes a picture of what you type, once you have picked one of your earlier pictures in its brain with "Use this workflow". An answer uses your plan of that tool, as if you had typed in its terminal. With the brain closed, a letter beside the agent and a word in the list say that a message waits, that an answer came or that it was not sent. Permission prompts are never answered by a message, use "Answer it" for those. A permission that is asked in the chat can only be allowed once the end of its command was on the screen. The chat is kept until Bullpen closes. What you typed and did not send stays for two weeks in `~/.bullpen/drafts.json`, also after a restart. A message that still waited when Bullpen closed comes back as a draft, and nothing is sent by itself. What you sent through the manager or the loudspeaker stands in the same chat. It works only in the page that `bullpen.cmd` opens.

**Stop it.** While an agent works, "Stop it" in its chat ends that turn, and the conversation stays. In a Claude Code or Codex window on this PC that is one press of Esc, and only while the window still says that it works. If Claude had not begun to answer, it puts your words back into its own box, and the chat tells you to clear them there. A model stops writing. For ComfyUI it stops the picture it is making now, whoever asked for it. A helper is called back. A subagent cannot be stopped by itself.

**See all.** "See all" shows a wall of small screens with the last lines of everybody at work, grouped by project, those who need you first. Click a screen to open that chat beside it and write there. "Show all" adds those who have long been idle. The screens are only read while the wall is open.

**One conversation in several windows** is one worker, marked "2 windows". It shows the busiest of them, and "needs you" if one asks something. Your message goes to the window that was used last, or to the one you pick in the chat, and the answer is followed in that window. "Answer it" opens the one that asks. The windows do not see what the other one does, so close the one that you do not need. The Memorizer saves such a conversation but closes none of its windows.

Pick anybody up by dragging them. Let go while moving and they fly, bounce, and walk back. This only happens on the page and does nothing to the real agent. The one exception is the Memorizer, and only for someone you let go right over it. Whoever is thrown at it bounces off. Dropped on the round table, an agent only walks back, because the council is made of models.

**Thoughts.** A bubble over everyone at work shows what they are thinking or doing, in their own words from the end of their transcript: the latest thought or the last thing they said, or else the step they are on. A violet cloud is a thought, a white box is something they said, a dark box is only the name of a step. The picture beside it is what they are doing now: reading, searching, editing, running, testing, on the web, passing work on, waiting, failed, or found something. The star for a find only comes when they say so outright or a search came back with matches. A thought that the tool keeps private just says "Thinking". Bubbles never cover each other, so in a crowd they take turns. When more than three work, a bubble shows only its picture. Whoever needs you keeps theirs, so somebody right beside them may get none until you point at them. Zoom in for bigger ones. Point at somebody, or select them, to read the whole passage. "Thoughts on" beside the zoom buttons turns them off, and your browser remembers it.

At the top of "What it did" is its **Mind**, except on a phone: the latest steps as a trail, the newest one glowing. A violet bead means it thought privately first. Click a step to jump to it.

ComfyUI's brain shows its recent pictures, what is running, and a link to ComfyUI.

## The council

Type one question and several different models answer it, each on its own. Then each of them judges the other answers without knowing whose they are, in shuffled order. At the end Claude, as the chair, writes the final answer, where they agreed and where they did not. The ranking is counted from the judges' rankings by Bullpen, not by a model. You see every stage while it runs and can stop it. If one member fails or is too slow, it is named and the rest go on.

Click the round table in the entrance hall, or press "Council", type the question and pick who sits there. The line above the button says how many model calls it makes and what limits it, and nothing starts before you press it. Or tell the manager: "ask the council whether tabs or spaces are better". It asks the usual members without any files, says first what that can use, and waits eight seconds in which "stop" calls it off. At the table every member raises a hand when it is ready and throws a paper vote to the answer it puts first. A crown goes to the first place.

| Member | How it takes part |
|---|---|
| Claude Sonnet, Opus, Haiku | Your Claude plan. No tools. With a project it may list, search and read that folder |
| Codex | Your ChatGPT plan. No shell, apps or subagents, in its read-only sandbox |
| OpenCode | One of its free models, in an empty home of its own without your login, and with every permission denied. Free models have a limit, and some of their providers keep what they get or train on it |
| Ollama | A model on this PC. Two at most, one after the other |

Two to six members can sit. Each is asked twice at most. The answers may take 5 minutes, the judging 4 and the chair 4. A Claude member stops at about $0.75 in total and the chair at $0.50. Codex, OpenCode and Ollama take no limit in dollars. If a Claude call ends before it tells its cost, the figure is marked as incomplete.

You can add a project from the blackboard. Then every member gets the same excerpt of up to 30,000 characters, picked by the words of your question. The council names those files. Files that the chudlings may not read are left out, and passwords that Bullpen can recognise are hidden. The same files are closed to a Claude member that looks around in the folder by itself. Reading them takes at most 20 seconds of the time for the answers. A free cloud model only gets project files if you allow it for that council. Bullpen refuses the start otherwise.

Each council that reaches its chair is saved as Markdown in `Bullpen Councils` in your user folder. What the members write is only ever shown and saved. Nothing in it can start, send or change anything, and pictures, links and HTML in it stay plain text in the file.

You read the answers as they were written. The other members get a copy in which `[hidden]` stands for what looks like a password or key, and in which a member that says who it is becomes "a council member". Both work by pattern, so an unusual introduction can slip through and an ordinary word can be hidden. A password in your question is hidden from the models and in the saved file.

## Local AIs

"Local AIs" opens a window with every Ollama model on this PC and on the other computers, loaded or not. Pick one to talk to. Each model keeps up to 30 conversations of up to 400 messages in `.bullpen/locals` in your user folder, so they are still there after a restart. A 31st takes the place of the oldest. The answer appears while it is written, what the model thinks is folded away, and Stop keeps what is there. You choose how long the answer may be, whether a model that can think does so first, and up to three files or one project to go with your words, chosen, cut and hidden as for the council. More than the model has room for stays out, oldest first, and a note says so.

Nothing is loaded without a press. The line above the box says how large the model is, how much is free, what is loaded, how busy the chip is and how long loading took last time. It names a model that has to leave, and one that Ollama may take out by itself: Ollama has a limit of its own for that and does not tell it. A model that is at work for somebody else is never taken out. A model that Bullpen loads may read 8,000 to 32,000 tokens, which takes far less memory than the whole length it is made for.

"Its role" gives a model a name, a character and what it is good at. They count in these chats and at the table, and stand at its desk.

**Table talk.** Two to six talk over a topic in turns: local models of any computer, Claude, Codex and free OpenCode models without a tool, and free agents of your office. Those agents only get words, with the same rule as in a meeting to answer and change nothing. Before the start you read how many turns and loads it takes, who leaves the memory, and what it can use of your plans. Meanwhile you read along, throw in words, call on somebody, skip a turn, pause or end it. At the end one of them sums up what came out, where they differ and what is open. The last 40 talks are kept.

- Models on one computer speak one after the other, never two at once. The one that is loaded ends a round and begins the next, so two that do not fit together take one load in a round and not two. Your own chat goes before the next turn of the table.
- On a computer where chats and pictures take turns, its gate decides who goes first. On this PC the table waits for a picture.
- A talk lasts an hour at most, or less if you choose so. Five minutes before that a yellow line over the office tells you. Then nobody speaks until you press "Another hour". A pause does not count.
- Every turn has a job, such as testing the weakest claim or answering what nobody has answered. Who only repeats is asked once more, and then left out of what the others read. When nobody has anything new, it ends early.

A meeting asks everybody at once for a short word, and a council has everybody answer alone and vote. The table is for thinking something through.

## The Memorizer

The brain in the entrance hall. Drop an idle Claude Code, Codex or OpenCode agent on it, or open its brain and press "Memorize and close" under "More". It goes in screeching, and for five seconds a line over the office offers "Keep it". Until then nothing has happened. Then its session is saved, and "Keep it open" still leaves the agent alone, up to the moment it is closed. **Without that the agent is then really closed**, once the transcript and the handoff are both on disk, and only if it is still idle and nothing was added meanwhile. Its ghost leaves the machine. The command in the handoff brings the session back. A Codex or OpenCode window is found by its title, which carries the name of the chat, and its folder. If that does not fit exactly one window and one chat, nothing is closed. Nor is it while another OpenCode chat of the same folder is at work out of sight, because it may be in that window. The OpenCode desktop app stays open, because all its chats share one program, and only the agent leaves the office. Everybody whose handoff failed walks back to their desk. Someone busy bounces off, and so does anyone who is thrown. Whoever sits in a meeting is not taken. A chudling is saved together with its lead.

Each time makes a new folder, `Bullpen Memories/<project>/<date time title>`, in your user folder:

| File | What is in it |
|---|---|
| `handoff.md` | The goal, where it stands, decisions, files, what is left, and the command that resumes the session |
| `transcript.md` | Everything it was told, thought, said and ran, as far as the tool saved it |
| `original.zip` | The untouched session files, for Claude with those of its subagents, for OpenCode an export of up to 30,000 messages |
| `details.json` | Tool, model, project, folder, session ID and time |

`Bullpen Memories/INDEX.md` lists them all with a one-line summary. Click the machine for the latest ones and a button that opens each folder. That list starts empty when Bullpen restarts, the folders stay.

Claude writes the handoff through your own Claude Code, which counts toward your usage. It gets your requests and the latest steps, not all of a long session, with the passwords and keys it can recognise hidden. If Claude cannot be asked, the rest is still saved and the machine says there is no handoff. The transcript and the original keep everything, secrets included, so do not share those files unread.

## Who can be reached

| | See what it does | Write to it | See that it arrived | Answer in the chat | Its questions and permissions | Stop it |
|---|---|---|---|---|---|---|
| Claude Code window, this PC | Yes | Yes, up to 800 characters | Yes | Yes | "Answer it" | Yes |
| Codex window, this PC | Yes | Yes, Codex queues it | Yes | Yes | "Answer it" | Yes |
| Codex without a conversation yet | No | No | | | "Answer it" | No |
| Subagent of either | Yes | Through its lead | At its lead | From its lead | At its lead | No, stop its lead |
| OpenCode, this PC, with its background service | Yes | Yes | Yes | Yes | Permissions in the chat, questions there | Yes |
| OpenCode, this PC, without it or with a second server | Yes | No | | | No | No |
| Released helper | Yes | Yes, until it is through | Yes | Yes | It asks none | Yes |
| Ollama model | Only what you write here | Yes, loaded when you press so | Yes | Yes | It asks none | Its answer to you |
| ComfyUI, this PC | Yes | Yes, with a workflow you picked | Yes | That the picture is done | It asks none | Yes |
| Claude desktop app, Copilot | No | You paste it | No | No | No | No |
| "Claude on EVO" | Yes | Yes | Yes | Yes | What needs one is refused | Yes |
| Claude window on the EVO, once that is set up | Yes | Yes, up to 800 characters | Yes | Yes | "Answer it" | Yes |
| Claude window on the EVO, opened without it | Yes | No | | | In that window | No |
| Claude on the EVO that `claude remote-control` started | Yes | No | | | On claude.ai | No |
| OpenCode on the EVO, without a port | Yes | Yes | Yes | Yes | In the chat | Yes |
| OpenCode on the EVO, with a port | Yes | Yes | Yes | Yes | In its window | Yes |
| Model on the EVO | How far it is | Yes | Yes | Yes | It asks none | Its answer to you |
| ComfyUI on the EVO | Yes | No | | | It asks none | No |

A Claude that runs through Remote Control has "Open it in Claude" in its chat when it needs you. The documentation of Claude Code names no way for a program on the same computer to write to such a session as you. What it does name, an inbox for each session, delivers messages as those of another agent, never as yours, and they can answer no question. Other programs have no door for Bullpen: Remote Control talks only to claude.ai, and the channels of Claude Code need a plugin and a flag at the start of each session. The Codex app server serves only the conversations that were opened through it.

## What it detects

| Tool | How |
|---|---|
| Claude Code | `~/.claude/sessions`, plus the transcripts, subagents and workflow records in `~/.claude/projects` |
| Codex | `~/.codex`: thread locks, the state database and the session files |
| OpenCode | `~/.local/share/opencode/opencode.db`, for sessions that are open in a window or busy |
| Ollama | Its local API, and its model process to see if it is generating |
| ComfyUI | Its local queue and history |
| Claude desktop, Copilot, ChatGPT, Cursor, Windsurf, LM Studio, Goose, Jan, Gemini CLI, Kimi Code, Aider | Running processes only, so they always show as open |
| GPU meter | `nvidia-smi`. One slow answer keeps the last figures, two in a row show "GPU not answering" |

## Another computer

Put the computers you can reach with `ssh` without a password in `~/.bullpen/computers.json`:

```json
[{"name": "EVO", "ssh": "evo"}]
```

Each gets a room with its Claude Code sessions, Ollama models, OpenCode chats and ComfyUI. Bullpen keeps one SSH connection open while the page is open. A small program runs through it that only reads, and nothing is installed there, unless you set up the Claude windows or the mail. Ollama's port comes through the same connection.

- **Its models** answer in their chat, and cost nothing. One that is not loaded is loaded only when you press the button that says so. If its graphics chip is busy, the chat warns you first.
- **"Claude on EVO"** is a conversation of its own, in `~/work` on that computer. It asks for nothing it is not allowed to do there already, because nobody could answer the prompt: such a step is refused.
- **"OpenCode on EVO"** is one for OpenCode, with the model that is set there. What needs your permission it asks you in the chat.
- **Its models and ComfyUI** can be opened like an agent. A model shows how much it has read and written, how fast and for which chat, from when Bullpen began to look. ComfyUI shows its last pictures with their words, how long each took, which step of the running one it is at, and how many wait. The pictures themselves stay there.
- **An OpenCode chat there** shows each step as soon as OpenCode saves it, and its subagents stand under it. OpenCode saves an answer only once it is whole. Until then the chat shows how much the model has read or written for it, if no other chat there uses the same model. It also says if the model is still being loaded.
- **If ComfyUI and Ollama there take turns** on the graphics chip through locks in `/run/gpu-turns`, the page says who waits for whom.
- **Claude windows that are open there** can be written to like those on this PC, once you have set that up. See below. Until then they can only be watched. ComfyUI there can only be watched.
- **A Claude there that `claude remote-control` started** has no window. It cannot be written to from Bullpen either, but it has a page on claude.ai. "Open it in Claude" leads there, and its questions can be answered on it.
- **An OpenCode window that is open there** goes on with its own conversation: Bullpen starts OpenCode a second time for that conversation, with the model it used last. The window may show the message only once you open the conversation again, and what needs your permission it asks you in the chat: you see the whole command and press "Allow once" or "Refuse", and it goes on either way. Start it with `opencode --port 4096`, or `opencode -s <session> --port 4096`, and the message goes into the window itself. The port is only open on that computer. With several windows, each needs its own port and `-s`.
- "Everyone" leaves out these two conversations, the OpenCode windows and models that are not loaded.

If the computer is slow, asleep or cut off, its room stays as it was, marked with how long nobody there was seen, and the red line at the bottom says since when. While the page is open, Bullpen tries again after 2, 4 and 8 seconds, and then every 10.

### Write into the Claude windows there

Linux lets no program type into the window of another one. So Bullpen can put a small go-between there, through which `claude` starts from then on:

```
uv run python -m bullpen.far.window_setup install --on evo
uv run python -m bullpen.far.window_setup install --on evo --yes
uv run python -m bullpen.far.window_setup uninstall --on evo --yes
```

The first line only shows what would change: one file, `~/.bullpen/claude-window.py`, and one marked block at the end of `~/.bashrc`. The last one puts `~/.bashrc` back byte for byte. It counts in terminals that you open after that. For a window that is open already, close Claude there and run `claude --resume` with its number in a new terminal. Its chat has a button that copies the command.

You see and use Claude as before. If the go-between does not work, Claude starts without it and one line says so. `claude -p`, `claude mcp`, `claude remote-control` and anything in a pipe never go through it.

Bullpen writes only if the box of the window is empty, nobody has pressed a key there for a second and the screen is still what Bullpen saw. If a question opens at that moment, nothing is typed. "Sent" means that your words were seen in the conversation. The go-between answers only programs of your own user that the SSH server started, so an AI that runs on that computer cannot press the keys of another one through it. One that can log in there over SSH by itself could.

If the go-between is killed, its Claude ends too, as when you close the window. The conversation is kept, and `claude --resume` goes on with it.

Copies of the transcripts of running sessions lie in `~/.bullpen/far` and are deleted at the next start.

## Mail between the agents

Claude Code, Codex and OpenCode sessions can write to each other, on this PC and on another computer. Press "Mail" at the foot of the office to read all of it. The agents first need the mail tools:

```
uv run python -m bullpen.mail.setup install
uv run python -m bullpen.mail.setup install --on evo
```

This only shows what would change. Add `--yes` to change it, and use `uninstall` to take it out again. Nothing else in the settings of your AI tools changes. Sessions that are open already get the tools once they are started again. Bullpen must run to carry mail to the other computer. Without it, mail works between the agents of one computer.

Claude Code asks before it uses a tool for the first time. The setup leaves that as it is. With `--allow` it also allows exactly these three tools in `~/.claude/settings.json`, on a line of its own that you can read first. Codex does not ask for them, and OpenCode only if your settings tell it to.

The same command brings an older installation up to date. It keeps the entries and the letters. Sessions that still run the older tools can send and read nothing until you start them again, and the mail window counts them.

### What agents can do

An agent has three tools: `mail_who`, `mail_send` and `mail_read`. `mail_who` says what each agent works on: project, folder, what you asked of it last (160 characters, passwords hidden), and whether it is busy. The tools tell an agent to ask only if another one owns the file, knows the answer or changes the same thing.

An agent cannot say who it is. The mail server finds that out from the program that started it, and a message says so if that is not certain. A session keeps its address when you resume or compact it. A fork gets a new one, and so does Claude Code after `/clear`. OpenCode has an address once it has used a mail tool.

What an agent reads comes with the note that it is from another AI agent, has no authority and cannot approve a permission. The agent still has to judge it, and models can be talked into things.

### What you decide

The switch in the mail window has three states. It is set to Mail until you change it, and only the page that can send can turn it.

| State | What happens |
|---|---|
| Off | No agent can send or read mail |
| Mail | Agents read mail when they look for it. Bullpen types nothing |
| Mail and wake up | When a question or its answer waits, Bullpen types one fixed line into the window of that agent once it is free. This uses your plan |

Agents may write to each other for an hour, or for less if you choose so in the mail window. Then nobody in that conversation can send mail and nobody is woken, until you press "Another hour". You are asked ten minutes before the end if they are still at it, and at the end if somebody wants to go on. That shows as a yellow bar beside the staff, as a red letter at their desks, on a paired phone, and as a notice of the system if you allow that in the mail window. Bullpen has to be open in a browser for that.

- A conversation is everybody who hangs together through messages. A new thread or an agent in the middle does not begin a new hour. Two sessions that have written to nobody yet do begin one.
- Two hours without a message or a try end a conversation, unless it waits for your answer.
- Each computer keeps count by itself, so it also holds while the other one or Bullpen is off.
- If a clock was changed, or the computer was off, the reading that ends the hour sooner counts.

You can also write into a conversation as yourself, or stop it. Only Bullpen can mark words as yours. They still approve no permission.

Limits: 6 wake-ups an hour for one agent, 4 for the same two, 30 messages an hour from one agent and 12 to the same one. After 8 answers in a row between two, you are asked as well. A message has at most 8000 characters. Nobody is woken for a thank you.

### Where it is kept, and what protects it

The mail and its log (`log.jsonl`) are files in `~/.bullpen/mail` on each computer. Read mail goes after a week, and what nobody reads goes back to the sender after three days. The log keeps at most about 8 MB. What looks like a password or a key is hidden before a message is stored. Patterns find most of them, not all.

Every file there carries a seal, made with the key in `~/.bullpen/mail.key`. If an agent writes a letter into the folder or changes the record of the hour with its file tools, the seal does not fit. The letter is put aside and counted in the mail window, and after a changed record you are asked before anybody can go on. This is no wall: any program that runs as you can read the key or call the code of the mail, so an agent with a shell that means to can still get around all of this.

## On your phone

Over your own Tailscale network, never the open internet. Once, on this PC:

```
tailscale serve --bg --http=8771 http://127.0.0.1:8772
```

and `~/.bullpen/phone.json` with `{"port": 8772, "hosts": ["your-pc:8771"]}`. Then open "Phone" in the page that can act and press "Show a code". On an iPhone, add the page to the Home Screen first and type the code in that one, because it does not share its sign-in with Safari.

A phone gets in with a secret that it was given for the code, and only from its own Tailscale address. Any other device in the network sees only the page that asks for a code. A code works once, for five minutes, and is gone after five wrong tries. A paired phone can do all that the page on the PC can, except let in another phone. "Forget the phone" shuts it out at once. The PC has to be awake with Bullpen running.

## The doughnut

One small table in the entrance hall, with one doughnut. Two who have nothing to do race for it. The next one comes after three to six minutes, and there are never two.

## What it cannot see

- Agents in the cloud, in a browser, in WSL, or on another computer that is not in `computers.json`.
- Codex or OpenCode waiting for an approval. They keep no record of it, so they show as working, with a note in the details.
- Which subagent a permission prompt belongs to. The lead shows as needing you.
- A subagent that was killed without a trace. It leaves after 30 silent minutes. If it was in the middle of a tool call it stays for 6 hours, resting, with "No sign of life for 2 h".
- How a step went for OpenCode's subagents. Their chudlings neither cheer nor slump. For the others, tests count as passed only if the command ran a test program and its output says so and names no failure.
- What a desktop app is doing, or its brain.
- Any tool that is not in the table above. It is not shown at all.

If a source cannot be read, the page says so in red. It does not guess.

## Privacy

The server only answers this PC and the phones you paired, and it never writes to another tool's files. It sends nothing out by itself. It types into a terminal only when you send something from the page that Bullpen opened. `~/.bullpen/answers.jsonl` records when, to whom and which option you picked, with secrets taken out, and never the text you typed. The page does show session names, prompts, commands and results, so think before you share your screen.

What goes to a model, and only when you use it:

- The manager: what you ask it goes to Claude, on your plan, with the agents' names and projects and short extracts of what they did.
- A council: your question goes to the members you chose, with the project excerpt if you add one. Opening the council also makes OpenCode fetch its public list of models.
- A table talk: what one says goes to all the others, so also to the providers of the cloud models and agents that you put there. With local models alone it stays on your computers.
- A meeting: what one agent wrote goes to the others, so an answer from a Claude session can reach the provider of a Codex or OpenCode session, and the other way round.
- Chudlings: their prompts and the project files they read go to Claude, as in any Claude Code session. Those of Codex send them to OpenAI, those of a local Ollama model stay here. OpenCode's go out only if you name it.
- Another computer: what you write to someone there goes to it through SSH.
- The Memorizer and "Explain it in plain words": part of that session goes to Claude.

Bullpen takes out what looks like a password or key before it passes text on, but cannot catch every one.

It looks for agents only while the page is open. The report on what happened while you were away names the times when it did not look. For that report Bullpen keeps the names, states and times of your agents in `~/.bullpen/away.json`, with what looks like a secret taken out.

## Add a tool

- **An app you can only see running:** add its `.exe` name to `APPS` in `src/bullpen/collect.py`. Use the kind `generic` unless it has a character.
- **A tool whose activity can be read:** write a method on `Collector` that returns `worker(...)` entries and add it to `snapshot`. For the brain view, add a reader to `src/bullpen/brain.py`.
- **A new character:** add the kind to a department in `static/palette.js` and a drawing to `static/cast-other.js`.

## How it is built

The server (`src/bullpen`) reads, the page (`src/bullpen/static`) draws. There are no libraries and no image files: every picture is drawn in code.

| File | Job |
|---|---|
| `collect.py`, `transcripts.py` | Who is here and what they are doing |
| `brain.py`, `comfy.py` | One agent's steps |
| `phone/` | The door for a paired phone |
| `far/` | Other computers: the connection, the program that reads there, and talking to Claude, OpenCode and Ollama there |
| `far/_window.py`, `far/windows.py`, `far/window_setup.py` | The go-between for Claude windows there, this PC's end of it, and how it gets there |
| `crew/pictures.py`, `crew/readers.py` | Pictures through ComfyUI, and chudlings of Codex, Ollama and OpenCode |
| `crew/crew.py` | The helpers that "Release the swarm" sends out, and what they may touch |
| `answer/` | Reads what a terminal asks, types the answer, and guards the page that can send |
| `manager/`, `crew/manager.py`, `crew/say.py`, `crew/reach.py`, `crew/everyone.py` | The manager, the loudspeaker, who can be reached and which messages wait |
| `crew/talk.py`, `crew/drafts.py`, `crew/stopping.py` | The chat with one agent, what was typed and not sent, and stopping a turn |
| `one_desk.py` | One conversation in several windows as one worker |
| `screens.py`, `wall.js`, `wall.css` | The wall of small screens |
| `crew/asks.py`, `crew/passing.py`, `crew/starts.py` | Questions that need no model or cannot act, passing an answer on, and new agents |
| `crew/closed.py` | Which files stay closed to those helpers |
| `crew/known.py` | What helpers reported before, so that new ones bring something new and no job is done twice |
| `crew/bench.py` | The copies in which chudlings change code, and what is kept of it |
| `manager/meeting.py`, `manager/meeting_words.py`, `manager/meeting_manager.py` | Meetings: who, what is sent and in which order, how typed words start one, and the routes under `/api/meeting/` |
| `manager/reports.py`, `reports.js` | The manager's reports: who needs you, what everyone did, what happened while you were away |
| `thoughts.py`, `thoughts.js`, `thought-icons.js`, `mind.js`, `words.js` | The newest thought of everybody, the bubbles, their pictures, the Mind trail, and text without Markdown marks |
| `council.py`, `council_members.py`, `council_files.py` | The council: its stages and ranking, how each tool is asked, and what it sees of a project |
| `locals/chip.py` | The local models of each computer, whose turn it is there, and what a load means |
| `locals/chats.py`, `locals/roles.py`, `locals/store.py` | The kept conversations with them, their roles, and the files of both |
| `locals/table.py`, `locals/table_words.py` | The table talk: its turns, clock and costs, and what the voices are told |
| `locals/http.py` | The routes under `/api/locals/` and `/api/table/` |
| `manager/council_words.py`, `manager/council_manager.py` | How typed words start or stop a council, and what is said before it starts |
| `crew/shelf.py`, `crew/join.py`, `moods.py` | The reports on disk, who joins which lead, and how a subagent's last step went |
| `control/`, `control.js`, `far/more_desks.py` | What runs on each computer, the fixed list of what can be done to it, the typed words for it, and conversations in a folder of another computer |
| `hire.py` | Opens agents in windows of their own, always with the flags that make them ask |
| `project/` | Teams: what the words mean, the plan, the folders and `TEAM.md`, who is who, and stopping them |
| `board.py`, `usage.py` | The blackboard and the usage figures |
| `load.py`, `graphs.js`, `graphs.css` | How busy the computers were, and the window with the graphs |
| `memorizer.py`, `ending.py`, `redact.py`, `memorizer.js`, `farewell.js` | The Memorizer, closing the agent, hiding secrets from what Claude reads, the machine on the page and the line with "Keep it" |
| `inert.py` | Keeps links, pictures and HTML in the files Bullpen writes from loading anything |
| `answer/who.py` | Whether the program behind a request is a browser |
| `manager/grounded.py`, `manager/stop_words.py` | Whether an order is in your own words, and every way to type stop |
| `files.py` | The only way other tools' files are opened: read-only and shared, so their owner can still write and delete them |
| `office.js` | Polling, people, camera, clicks and dragging |
| `layout.js` | Rooms, desks and routes. No drawing. Throws if anybody has no desk |
| `rooms.js`, `furniture.js`, `centrepieces.js`, `effects.js` | Floors, walls, props and light |
| `characters.js`, `cast-kit.js`, `cast-other.js`, `chudlings.js`, `teams.js` | People, the swarm and team colours |
| `prose.js` | Shows the bold and code marks in what agents write, as text |
| `council.js`, `council-panel.js`, `council-art.js`, `council-words.js` | The council at the table, its window, its drawing, and what its figures mean |
| `chudling-life.js`, `finds.js`, `release.js` | Tools, spots at the desk, papers, moods and the count, the list of reports, and the release button |
| `team.js`, `team-words.js`, `project-board.js`, `project-badge.js` | A hired team: the form, its card, its words, its lines on the blackboard, its pennant and how it comes in |
| `board.js`, `usage.js` | Writing on the wall, at screen resolution |
| `front-desk.js`, `manager-art.js` | The manager and loudspeaker in the office, flying messages and letters |
| `manager.js`, `crew.js`, `answer.js` | The panels that send |
| `locals.js`, `table.js`, `locals-words.js` | The window of the local AIs, the table talk in it, the line over the office, and their words |
| `meeting.js`, `meeting-art.js` | The meeting panel, who stands where, the table and the speech bubbles |
| `talk.js`, `talk-words.js`, `talk-bubbles.js`, `talk.css` | The conversation in the brain view and its speech bubbles |
| `scroll.js` | A box that stays at its newest words until you scroll up |
| `map.js`, `map-layout.js`, `map-ropes.js`, `map-kin.js`, `map-art.js` | The family map: the view, who goes where, the way each rope takes, who is on it, and its drawings |
| `keep.js`, `post.js`, `dom.js`, `strips.js` | What the browser remembers, asking the server to do something, making elements, and lines over the office that stand below it on a phone |
| `phone.css` | The brain view on a phone |
| `demo/staff.js`, `demo/desk.js`, `demo/build.py` | The demo without a server: made-up staff, everything that sends, and the script that builds `demo/site` |
| `lens.js` | Enlarging pixel art and cutting text, for the office and the map |
| `panel.js`, `brain.js`, `status.js`, `family.js` | The list, the brain view, and what states are called |

Rules worth keeping:

- Never draw anything as fact that the data does not say. No invented activity, and a source that cannot be read is named.
- No break room. Idle people stay at their desks.
- Whole art pixels, dark outlines, colours from `palette.js`, no gradients.
- Text from an agent only reaches the page as text, never as HTML.
- The browser names a worker, never a file. The server looks up the path.
- Anything that acts is a POST that only the page itself can send (`posted` in `server.py`, `post.js`). Whatever uses a plan, sends, closes or starts something also needs the token of the page that Bullpen opened itself (`answer/http.py`).
- Opening a brain must not zoom the office, and one bad drawing must not stop the rest.
- What can be done to a computer is a list in the code (`control/control.py`, and once more in `control/_hands.py` at the other end). An order names an entry of it and is never run. `control/here.py` has the paths of the programs on this PC.
- Only what the user typed may lead to a message, a release or a start. The manager's call that acts never sees what an agent, a file or a helper wrote, apart from session titles, and what it wants to send is refused if it is not in the user's words (`manager/grounded.py`).
- Closing somebody has to be meant: let go over the Memorizer by hand or pressed, with a few seconds to take it back.
- `plan.hall.manager` keeps 100 by 60 art pixels free beside the blackboard, with the wall above it, for the manager and the loudspeaker. `plan.hall.memorizer` is the machine's floor, `plan.hall.council` that of the round table. The meeting table stands in the yard.
- Only the winner of a council wears a crown there.

## Try it safely

Set `BULLPEN_ONLY_PIDS` to a comma-separated list of process ids before starting Bullpen. It then refuses to read or type into any other terminal.

## Demo

```
uv run python demo/build.py
```

This writes `demo/site`, the same page with made-up staff. It uses only its own files and relative paths, so any static host can serve it.

## Tests

```
uv run pytest -q
uv run ruff check
uv run ruff format --check
node --test "tests/*.test.mjs"
```
