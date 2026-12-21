# Control desk: every open window at a glance

`<scripts folder>` is the folder named in the signpost skill text.

1. Run `python3 -I -B "<scripts folder>/sessions.py" [TERMS]`.
   - For a folder, pass its full path and its last path segment as two terms.
   - No terms: all open windows. Add `--closed` when the user asks what happened earlier today.
2. If there is a project folder, read its status file and at most 3 more files that hold open decisions or the plan (for example `STATUS.md`, `DECISIONS.md`, a roadmap). Use `python3 -I -B "<scripts folder>/sessions.py" --full <id>` for at most two chats whose excerpt is unclear.
3. Reply in this shape, in the user's language:

```
## First
One sentence: which window, what to do there.

## Windows
### <topic, 2-4 words> · window <name>
Status: one or two sentences.
Waiting for you: yes or no, and on what.
Next: one step. Skill: /<skill> or none, and why.
Paste this:
    a ready-to-send message that states the intent and names the skill; for a skill
    the user has to type, it starts with /<skill>, or sending it does not start the skill

## Watch out
Only if needed: two windows editing the same file, a request that contradicts an
earlier decision, a status file that is out of date, a window stuck mid-work, a
window whose context is nearly full (suggest a handover first).
```

Rules:
- Name each window by the window name from the script and quote Claude's last line there, so the user finds the right terminal.
- Order: what waits on the user and moves the goal most comes first.
- Windows unrelated to the project: one line in total.
- When the blocker is a decision only the user can make, the paste text is a fill-in template with your recommendation per point, not a decision.
- If no clear next step emerges or windows pull against each other, say so and suggest the user's planning or advisory skill, if they have one.
- On a follow-up, run the script again and report only what changed since your last report in this chat.
