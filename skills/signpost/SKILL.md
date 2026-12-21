---
name: signpost
description: The one skill to remember. Shows where this chat stands and which of your skills fits next, oversees every open Claude window, checks a request before you send it and changes signpost's settings.
argument-hint: "[all | <folder> | check <text> | on | off | map | settings | ask heavy|always | accounts current|all | forget | doctor]"
disable-model-invocation: true
allowed-tools: Bash(python3 -I -B "${CLAUDE_PLUGIN_ROOT}/scripts/catalog.py"*), Bash(python -I -B "${CLAUDE_PLUGIN_ROOT}/scripts/catalog.py"*), Bash(python3 -I -B "${CLAUDE_PLUGIN_ROOT}/scripts/sessions.py"*), Bash(python -I -B "${CLAUDE_PLUGIN_ROOT}/scripts/sessions.py"*), Bash(python3 -I -B "${CLAUDE_PLUGIN_ROOT}/scripts/config.py"*), Bash(python -I -B "${CLAUDE_PLUGIN_ROOT}/scripts/config.py"*), Bash(python3 -I -B "${CLAUDE_PLUGIN_ROOT}/scripts/health.py"*), Bash(python -I -B "${CLAUDE_PLUGIN_ROOT}/scripts/health.py"*)
---

# signpost

Request: `$ARGUMENTS`

You advise; the user decides. Never write to other chats, never start a skill from here without a yes, never edit project files unless asked. Answer in the user's language: short, headings over prose, one next step rather than a menu. Begin every reply from here with "🪧 signpost:", so the user can tell it from your own text.

## All skills right now

Scripts folder: `${CLAUDE_PLUGIN_ROOT}/scripts` (call scripts as `python3 -I -B "<scripts folder>/<script>.py"`; where only `python` exists, use `python -I -B` instead; reference files below use the same folder).

!`python3 -I -B "${CLAUDE_PLUGIN_ROOT}/scripts/catalog.py" || python -I -B "${CLAUDE_PLUGIN_ROOT}/scripts/catalog.py" || echo "(skill list unavailable)"`

## What to do

| Request | Do |
|---|---|
| empty | **Where we stand.** Read this chat and the project's status file if there is one (`STATUS.md`, `README`, `CLAUDE.md`, a handover; at most 3 files). Run `python3 -I -B "${CLAUDE_PLUGIN_ROOT}/scripts/sessions.py" --brief`. Reply: *Where we are* (2 sentences), *Next step* (one), *Other windows* (one line). If a skill fits the next step, offer it: for a skill the user has to type, the line to send in a code block of its own, starting with /<skill>, and no dialog; for any other, AskUserQuestion with the header "🪧 signpost" and the options "Yes, start /<skill> (Recommended)" and "No, carry on". |
| `all`, a folder or a project name | **Control desk.** Read `${CLAUDE_PLUGIN_ROOT}/skills/signpost/references/control-desk.md` and follow it. |
| `check` plus text, or a quoted request | **Check a request.** Read `${CLAUDE_PLUGIN_ROOT}/skills/signpost/references/check.md` and follow it. |
| `on` / `off` | Run `python3 -I -B "${CLAUDE_PLUGIN_ROOT}/scripts/config.py" on` (or `off`), report in one line. On `off`, also stop suggesting skills in this chat. |
| `settings`, `ask …`, `accounts …`, `forget` | Run `python3 -I -B "${CLAUDE_PLUGIN_ROOT}/scripts/config.py"` with the same words (`status` for `settings`) and report in one line. If the output has a rule for this chat, follow it from now on. |
| `map` | Read `${CLAUDE_PLUGIN_ROOT}/skills/signpost/references/map.md` and follow it. |
| `doctor` | Run `python3 -I -B "${CLAUDE_PLUGIN_ROOT}/scripts/health.py"`. Say in a few lines which checks are broken and what the user loses by it (the third column); if all are ok, say so in one line. For broken ones, suggest an issue with the output on https://github.com/ferbasag/signpost/issues, and never change Claude Code's files to work around it. |

Follow-ups such as "what's happening now?" or "and now?" mean: run the scripts again; never answer from memory.
