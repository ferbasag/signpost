<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/brand/logo-dark.svg">
    <img alt="signpost" src="assets/brand/logo-light.svg">
  </picture>
</p>

<p align="center">
  <img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-0b5a31?style=for-the-badge">
  <img alt="Version 0.3.4" src="https://img.shields.io/badge/version-0.3.4-007a41?style=for-the-badge">
  <img alt="Built for Claude Code" src="https://img.shields.io/badge/built_for-Claude_Code-D97757?style=for-the-badge&logo=claude&logoColor=white">
  <img alt="Runs on macOS, Linux and Windows" src="https://img.shields.io/badge/runs_on-macOS_%7C_Linux_%7C_Windows-0b5a31?style=for-the-badge">
  <img alt="Dependencies: none" src="https://img.shields.io/badge/dependencies-none-007a41?style=for-the-badge">
</p>

**The one skill to remember: a Claude Code plugin that offers the right one of your skills at the right moment.**

You installed twenty skills, maybe forty, and in the moment that matters you remember none of them. signpost keeps track for you. When a plan is finished, a fix has failed twice or a draft is about to go out, Claude offers the matching skill. Before a heavy one, which runs long, uses helper agents or changes something, it asks, and you say yes or no. With several Claude Code windows open, `/signpost all` shows at a glance what each one is doing and which one is waiting for you.

| Claude Code without signpost | Claude Code with signpost |
|---|---|
| Claude starts one of your skills only when your request matches its description. | Claude also offers the matching skill at moments you did not ask about, such as after two failed fixes. |
| A skill that only you can start is hidden from Claude. If you forget it, nothing reminds you. | signpost tells Claude about these skills. When one fits, Claude stops and gives you the exact line to send. |
| A request that skips a step, such as building five screens of an app before there is a plan, is done as asked. | Claude names the missing step in one sentence and offers the better path. You decide. |
| With five windows open, you click through them to find the one that is waiting for you. | `/signpost all` lists every open window: what it is doing, whether it is waiting for you, the next step and a message ready to paste. |
| Two windows edit the same file, and you find out when their changes collide. | When you run `/signpost all`, it points out windows that edited the same file with Claude's file tools. |

## What it looks like

When a heavy skill fits that Claude can start itself, Claude asks first, in Claude Code's choice dialog:

```
🪧 signpost
Now /second-opinion fits: three reviewers check the finished plan before you build on it. Start it?
  1. Yes, start /second-opinion (Recommended)
  2. No, carry on
```

A light skill that only reads, such as a proofread, starts directly with a one-line note.

Some skills start only when you type them: their file sets `disable-model-invocation: true`, and Claude never sees them in its own skill list. This README calls them typed skills. When one fits, or a request skips a step that one covers, Claude stops and gives you the line to send:

```
> Build the onboarding for my recipe app, all five screens.

🪧 signpost: The project has no plan.md yet, so it's better to plan first:
/plan-app writes the plan for the five screens. Send this line to start it:

/plan-app onboarding for the recipe app, five screens
```

With several windows open, `/signpost all` opens the control desk:

```
🪧 signpost:

## First
Go to window checkout-api: it is waiting for your decision on partial refunds, and the release depends on it.

## Windows
### Refund rules · window checkout-api
Status: The refund endpoint is built and its tests pass. Last line: "Should partial refunds keep the shipping fee?"
Waiting for you: yes, on the shipping-fee rule.
Next: decide, then have the change reviewed. Skill: /second-opinion, because it touches payments.
Paste this:
    Partial refunds keep the shipping fee: yes / no (I recommend yes, it matches the terms page).
    Then run /second-opinion on the refund change.

### Onboarding screens · window web-app
Status: Stuck for 25 min mid-work, context ~170k tokens. Last line: "Next I'll wire the five screens to the router."
Waiting for you: yes, probably a permission prompt.
Next: answer the prompt, then hand over before the next big step. Skill: /handover, because the chat is nearly full.
Paste this:
    /handover onboarding screens: router wiring is next, the plan is in docs/plan.md

Other windows: 2 unrelated, both idle.

## Watch out
checkout-api and web-app both edited src/routes.js.
```

`/second-opinion`, `/plan-app` and `/handover` stand for your own skills. signpost brings no skills of its own besides `/signpost`.

## Why not just …

- **Let Claude pick skills itself?** It does, when your request matches a description. signpost adds the moments in between and tells Claude about your typed skills, which it never sees otherwise.
- **A list in `CLAUDE.md`?** A line like "run /review after every plan" works for one rule. It does not change when you install a skill or decline a suggestion. signpost builds its list from the skills you have installed, repeats a short reminder with almost every message and learns which suggestions you keep declining.

## Install

Run in Claude Code:

```
/plugin marketplace add ferbasag/signpost
/plugin install signpost@signpost
```

Then run `/reload-plugins` or restart Claude Code. signpost needs Python 3.8 or newer and nothing else. After the next start of Claude Code the chat opens with the line `🪧 signpost on · /signpost shows where things stand`, in your language. If it does not appear, check that `python3 --version` or `python --version` works in a terminal; without Python signpost stays silent. `/signpost doctor` shows every check.

## Use

| Type | You get |
|---|---|
| nothing | From the next chat on, signpost gives Claude its rules at chat start and a short reminder with each message (passive mode). Claude speaks up when a skill fits. |
| `/signpost` | Where this chat stands and the next step, plus one line on the other open windows. |
| `/signpost all` | The control desk: for each open window, what it is doing, whether it is waiting for you, the next step, the matching skill and a message ready to paste. Ask "and now?" later and you get only what changed. |
| `/signpost <folder or project>` | The control desk for the windows that work on or mention that folder or project; the others share one line. |
| `/signpost check <request>` | A verdict on a request before you send it to this or another Claude window, and a better version if it needs one. |
| `/signpost map` | A personal map of when to use which skill, drafted from your skills for you to edit. |
| `/signpost off` / `on` | Pause or resume passive mode in every window and account; the `/signpost` commands keep working. To switch another open chat at once, type the command there too (see [Limits](#limits)). |
| `/signpost settings` | The current settings and what signpost has learned. |
| `/signpost ask heavy` / `ask always` | Ask before heavy skills only, or before every skill. |
| `/signpost accounts current` / `accounts all` | Which Claude Code accounts the control desk sees. |
| `/signpost forget` | Delete what signpost learned from your yes and no. |
| `/signpost doctor` | Whether Claude Code still gives signpost what it relies on, check by check (see [When Claude Code updates](#when-claude-code-updates)). |

## What it does

Everything signpost says starts with 🪧, so you can tell it from Claude's own text: suggestions, questions, the line at chat start and the replies of `/signpost`.

- **Suggests the right skill at the right moment.** It speaks up when a task or phase begins or ends, when work is done or about to go out, when the same thing fails twice or when the chat is getting full. Otherwise it stays quiet. It makes at most one suggestion per reply and, within a chat, does not repeat one you declined.
- **Asks before heavy skills.** A heavy skill runs long, uses helper agents or changes, commits, publishes or sends something; Claude asks before starting it. A light skill takes one step that only reads, such as reviewing a draft; it starts directly with a one-line note. With `ask always` Claude asks before every skill it starts on its own.
- **Knows your typed skills.** See [What it looks like](#what-it-looks-like).
- **Catches requests that skip a step.** If a request would skip an open decision or a plan that should come first, or contradicts an earlier decision, Claude says so in one sentence and offers the better path. You have the final say.
- **Learns what you want.** A skill you have declined at least three times, and three times as often as you took it, is offered only when the case is clear.
- **Oversees every open Claude Code window.** The control desk gives each window a status (working, waiting for your answer, waiting for you, stuck mid-work) and its context size, says which window to go to first and suggests a handover when a chat is nearly full. When a window is waiting for a decision, the message to paste is a template with a recommendation per point; the decision stays yours.

## What it does on your machine

signpost is a few Python scripts that use only the standard library. It installs no packages, makes no network calls and sends no telemetry. The one program it starts is `claude agents --json`, to list your open windows for `/signpost`, the control desk, `/signpost doctor` and `/signpost check` when the request is meant for another window. It writes only in `~/.signpost`; Python runs with `-B`, so not even a `__pycache__` folder lands in the plugin folder.

You can check this yourself, in a clone of this repo or in the installed copy under `~/.claude/plugins/cache/signpost/signpost/<version>/`:

```
grep -rnE '^\s*(import|from) (subprocess|socket|urllib|http|requests|ftplib|smtplib)\b|os\.(system|popen|exec|spawn)' scripts/
```

It prints one line: the `import subprocess` in `scripts/sessions.py`, for that one program. To report a security problem, see [SECURITY.md](SECURITY.md).

### What it reads, and when

signpost reads skill files, settings, chat logs and the list of open windows on your machine. Much of what it reads goes into the chat you are in, and so to your model provider like anything else there; each item below says what does.

- **At every chat start, into the chat:** the signpost rules, your map, your list of ignored skills in `ignore.txt` and deleted skills your map still names, the skills you keep declining with their counts and the names and descriptions of your typed skills. Read but not passed on: `settings.json` and `settings.local.json` of your account and project and Claude Code's plugin registry (`plugins/installed_plugins.json`), to know which plugins are on.
- **With any `/signpost` command, into the chat:** the names and descriptions of all your skills. `/signpost on` also prints the chat-start text.
- **With `/signpost`, into the chat:** up to three status files of the project (such as `STATUS.md` or `README`) and one line per other open window with its status and first request.
- **With `/signpost all`, into the chat:** from each other chat its folder, its first and last three requests, Claude's last reply and the paths of changed files; up to four files of the project with its status, plan or open decisions, also for a folder you name. When a closer look is needed, it reads up to the last 24 messages of at most two chats.
- **With `/signpost check`, into the chat:** up to three files of the target chat's project with its status, plan or open decisions. When the request is meant for another window, also the one-line list of windows and, for a closer look at that chat, its folder and up to its last 24 messages.
- **With every message you send:** the end of this chat's log, to know how full the chat is and whether you answered a typed-skill suggestion. Only the large-chat note, when it is due, goes into the chat.
- **For the self-check:** the end of the newest chat logs of the account you are in, at chat start after installing and after each update of Claude Code until they contain responses from the new version, and when you run `/signpost doctor`. Only the verdict per check goes into the chat.

If neither `claude agents --json` nor Claude Code's session registry (`<config>/sessions/*.json`) can be read, `/signpost` and `/signpost all` use the chats active in the last 8 hours instead, closed ones included. When you ask the control desk what happened earlier today, it also looks at chats closed in the last 8 hours. With `accounts current` all of this comes only from the account you are in.

### Its own files

All in `~/.signpost/`. A missing or broken file counts as empty, and stray bytes are read as replacement characters; neither switches signpost off.

- `config.json`: the settings below
- `map.md`: your map. Keep it short and readable, under 3,000 characters, so the list of typed skills still fits. If space runs short, that list falls back to names only, with project skills and skills your map names first.
- `ignore.txt`: skills or plugins never to suggest, one per line
- `feedback.json`: yes and no counts per skill
- `seen.json`: names of the skills seen installed, project skills per project folder, for the map check
- `state.json`: when the large-chat note was last given, per chat, and which typed-skill suggestion was last answered
- `health.json` and `health-told/`: the self-check record: the newest Claude Code version seen, broken checks, how often each hook ran and which broken check you were told of for which version
- `debug.log`: only with `SIGNPOST_DEBUG=1`, see [Limits](#limits)

## Settings

`~/.signpost/config.json`, one file for all your windows and accounts; the commands above change it. If the file cannot be read, say after a stray comma in a hand edit, signpost runs on the defaults and no command overwrites it. `/signpost settings` tells you.

| Key | Default | Meaning |
|---|---|---|
| `ask` | `heavy` | `heavy`: asks before heavy skills and starts light ones directly. `always`: asks before every skill it starts on its own. A change also applies to the chat you are in. |
| `accounts` | `current` | `current`: the control desk sees only the Claude Code account you are in. `all`: every account on this machine (`~/.claude`, every `~/.claude-*` folder and the folder in `CLAUDE_CONFIG_DIR`). Excerpts from the chats of one account then go to the model provider of the account you are in, so think twice if one is for work and one is private. |
| `passive` | `true` | `true`: signpost suggests skills in every chat. `false`: no rules, no suggestions and no signpost line in new chats; the `/signpost` commands keep working. `/signpost off` and `/signpost on` set it. |
| `lang` | your locale (not on Windows), else `en` | Language of signpost's own notes (see [Works in your language](#works-in-your-language)). No command: edit `config.json`. |
| `big_chat` | `150000` | Tokens from which Claude offers your handover skill, such as baton, before a big new step (kept between 10,000 and 10,000,000). The note comes once, then again every 50,000 tokens or every third of `big_chat` (whichever is more) and again after the chat was compacted and has grown back. With a 1M context window, try `{"big_chat": 600000}`. No command: edit `config.json`. If baton is installed and enabled, signpost leaves this note out, since baton reminds Claude by its own measure. |

## Your map

`~/.signpost/map.md` holds your own notes on when a skill fits, for example `chat getting full → /baton`. They take precedence over skill descriptions. `/signpost map` drafts one from your skills.

At every chat start signpost checks the map against the skills you have installed. A skill you deleted is left out and never suggested, whether the map names it in full (`/plugin:xyz`) or by its short form. Project skills are tracked per project folder.

A skill you installed since the last chat start that the map does not mention appears once in the chat-start line: `new: /xyz, not in your map yet (/signpost map)`. This note needs a map; without one there is nothing to compare. `/signpost map` lists every skill the map lacks and offers a line for each.

A map names a skill as `/xyz` or `` `xyz` ``; skill names with a hyphen or colon are also recognized when written as plain words. Skills built into Claude Code are not files, so signpost leaves map lines about them as they are.

## Works in your language

Claude suggests skills and talks to you in whatever language you use. The few fixed notes that signpost prints itself, such as the start line, come in 17 languages:

🌐 English · Čeština · Deutsch · Español · Français · Magyar · Italiano · 日本語 · 한국어 · Nederlands · Polski · Português (Brasil) · Русский · Türkçe · Українська · 简体中文 · 繁體中文

Set them with `lang`: `en`, `cs`, `de`, `es`, `fr`, `hu`, `it`, `ja`, `ko`, `nl`, `pl`, `pt-BR`, `ru`, `tr`, `uk`, `zh-Hans`, `zh-Hant` (`de_DE`, `zh_TW` and the like work too). Without it signpost reads your locale (`LANGUAGE`, `LC_ALL`, `LC_MESSAGES` or `LANG`). Windows usually sets none of these, so set `lang` there. English and German are written by hand, the other 15 are machine translations: corrections from native speakers are welcome in `scripts/messages.py`.

## Limits

- **Rules, not locks:** asking before heavy skills, one suggestion per reply and not repeating a declined one are instructions to Claude, not enforced by a hook. They work only as well as your model follows instructions, and "not repeating" holds within one chat.
- **Typed skills stop the chat on purpose:** when the matching skill is a typed skill, Claude stops at the suggestion and waits for your line or your "carry on without it".
- **Pausing:** `/signpost off` and `on` take effect at once in the chat where you type them. In every other chat only the reminder with each message stops or returns at once; the rules a chat got at its start stay as they are. So after `off`, Claude in another open chat may still suggest a skill until you type `/signpost off` there or `/clear`. After `on`, a chat started during the pause gets the reminder without the rules until you type `/signpost on` there, or until `/clear`, `/resume` or compaction loads them. While passive mode is off, signpost learns nothing from your answers, not even from those in `/signpost` itself. Its hooks also skip their self-check, but `/signpost doctor` still runs it.
- **Learning:** answers in a 🪧 signpost dialog are counted, and for typed skills, which are suggested as text, your next message: the suggested line is a yes, a short no or "carry on without it" a no, anything else counts as neither. What Claude Code passes to the `PostToolUse` hook for a question is not documented. signpost also reads the answer text of the question as a fallback; `SIGNPOST_DEBUG=1` logs the shape of each hook input (keys and types only) to `~/.signpost/debug.log`.
- **Judgment:** suggestions are only as good as your skill descriptions. A personal map makes them sharper. For skills Claude can start itself, it sees only the list Claude Code provides, and Claude Code may shorten their descriptions there; signpost adds only the typed skills.
- **Chat logs:** Claude Code's chat log format is internal and may change with an update. Logs that can no longer be read are counted and skipped; the control desk then shows less until signpost catches up. The self-check tells you when that happens.
- **Plugin registry and session registry:** which plugins are installed comes from `installed_plugins.json`, and the control desk's fallback from `<config>/sessions/*.json`. Both are undocumented. If the plugin registry cannot be read, no plugin skill counts as deleted.
- **Same-file warning:** it sees edits made with Edit, Write and NotebookEdit in other windows during the last 8 hours, not changes made through shell commands.
- **Space:** Claude Code caps each text a hook returns at 10,000 characters and replaces longer text with a file path and a short preview. signpost keeps its whole output under 9,000. If your map and typed skills exceed that, the list is cut first and you see a note at chat start.

## When Claude Code updates

signpost relies on things a Claude Code update may change: the fields its hooks receive, the answer that comes back from a question dialog, the chat log format, the variable `CLAUDE_PID`, the plugin registry and `claude agents --json`. If one of them changes, signpost does not crash; it falls silent: it stops learning, the control desk shows less or the skill list is off. So it checks them while it works. The hooks look at the fields they use anyway, the control desk notes whether the window list still arrives and after an update the next chat start runs the remaining checks as soon as the chat logs contain responses from the new version. If something breaks, you get one line saying what, once per version, and `/signpost doctor` lists every check. CI runs the tests on macOS, Linux and Windows, and I use signpost every day on macOS, so I notice early when an update breaks something.

Last tested with Claude Code 2.1.353. If signpost stopped working after an update, please [open an issue](https://github.com/ferbasag/signpost/issues/new?template=stopped-after-update.md) with the output of `/signpost doctor`.

## How it works

- **A `SessionStart` hook** gives Claude the signpost rules at every start, resume, fork, `/clear` and compaction. It adds your typed skills and your personal map, if you wrote one. The `🪧 signpost on` line comes only at a fresh start; after resume, `/clear` or compaction you see a line only when there is news, such as a new skill.
- **A `UserPromptSubmit` hook** adds one line per message so the rules stay in mind. It adds nothing for slash commands you type, most short replies such as `ok`, `yes`, `thanks` or `go ahead`, text that Claude Code sends in your place and subagents. When Claude suggested a typed skill as text, it also notes your answer.
- **A `PostToolUse` hook** notes whether you said yes or no to a suggestion, for questions with the 🪧 signpost header only. Only the names of installed skills and two counts are kept.
- **Claude decides** with the model you already use: no extra model, no API key.
- **It never gets in the way.** It never blocks a tool and never shows you a message on every turn. It is silent where nobody could answer a question: when Claude Code marks the session as unattended or runs it through the Agent SDK, as with `claude -p` (both read from undocumented environment variables).
- **The skill catalog** covers your personal skills, project skills from the working folder up to the Git root, the skills of enabled plugins and old commands in `.claude/commands/`. Skills built into Claude Code are left out on purpose.
- **The control desk** reads `claude agents --json` (documented) and your local chat logs, with the fallbacks under [What it reads, and when](#what-it-reads-and-when).

**Speed and context cost.** Measured in December 2026 on a Mac with an Apple M3 Max and Python 3.14, with `tests/timing.py`: the hook started as its own process the way Claude Code starts it, so Python's start counts (alone about 16 ms), median of 50 runs, with made-up skills (descriptions of about 200 characters) and made-up transcripts of 6 MB and 325 MB (the last line 24 MB). A hook run takes 35 to 55 ms; only a chat start with 100 skills and a personal map takes about 75 ms. The transcript's size makes no difference, since the hook reads only its last 400 KB. In Claude's context, the skill's description in the skill list is 195 characters (about 55 tokens). At every chat start, resume, `/clear` and compaction the rules come in once, with your typed skills and your map: about 4,200 characters (about 1,300 tokens) without typed skills, 5,000 (about 1,550 tokens) with 20 skills of which 5 are typed and 7,000 (about 2,200 tokens) with a 1,800-character map on top. More typed skills are shortened to their names, so a chat start never adds more than 9,000 characters (about 2,800 tokens); 100 skills with 25 typed came to 8,100 (about 2,550 tokens). Each message adds 131 characters (about 45 tokens), short replies such as `ok` and typed commands nothing. Once a chat passes 150,000 tokens, one message adds a note of about 100 characters (about 30 tokens) on top, again every 50,000 tokens, unless baton is enabled. Answers to a 🪧 signpost question add nothing. Tokens were counted with Anthropic's token counting API for Claude Opus 5.5.

## Tests

```
python3 -m pytest tests
```

Contract tests for the hooks and scripts, in throwaway folders: valid output within the size limit, silence where it belongs, broken files and logs, the skill list, the map check, learning and speed. They need pytest (`python3 -m pip install pytest`), or run them without installing anything with `uv run --with pytest python -m pytest tests`.

To measure the hook's speed and context cost on your own machine (about a minute, needs about 350 MB of free disk space for a while):

```
python3 tests/timing.py
```

`--show` also prints every text signpost adds to the context, `--runs 20` is faster.

`python3 tests/scenes/run_scenes.py` runs scene tests with Claude itself, using example skills in `tests/scenes/skills`, one Claude Agent SDK session per turn via [uv](https://docs.astral.sh/uv/). Each session runs in a fresh temp folder with its own empty Claude config, so nothing of yours gets in or is written. The runs need an API key (`ANTHROPIC_API_KEY` or `--key-file`, default `~/.config/signpost-scenes/key`) and are billed as API usage, never to a Claude subscription.

## Uninstall

```
/plugin uninstall signpost@signpost
/plugin marketplace remove signpost
```

Your map, settings and counts stay in `~/.signpost`; delete the folder if you want them gone.

## See also

**[baton](https://github.com/ferbasag/baton)** hands a long chat over to a fresh one: a short, checked handover, a reminder before automatic compaction and pick-up after `/clear`. If both are installed and baton is enabled, signpost leaves its large-chat note to baton, so you get one reminder, not two.

## License

MIT (see `LICENSE`), except `assets/brand/pixel_glyphs.py`: glyph bitmaps derived from the font Press Start 2P by CodeMan38, under the SIL Open Font License 1.1 (see `assets/brand/OFL.txt`). The logo and icon SVGs and the PNGs (social preview, plugin icon) drawn with them are not bound by the OFL.
