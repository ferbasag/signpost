# Check a request before it is sent

`<scripts folder>` is the folder named in the signpost skill text.

The user shows a message they plan to send to a chat (this one or another window).

1. Find the target chat. Unless the user or the text points to another window, the target is this chat. Only then find that window with `python3 -I -B "<scripts folder>/sessions.py" --brief` (it lists the other windows, not this one); if it stays unclear which one, ask in one line. For another window, read where it stands with `python3 -I -B "<scripts folder>/sessions.py" --full <id>`.
2. Find the target's project folder: for this chat its working folder, for another window the `Folder:` line of `--full` (if it says unknown, skip this step). Read its status file and the files that hold open decisions or the plan (for example `STATUS.md`, `DECISIONS.md`, a handover, a roadmap), at most three in all. Earlier decisions that are no longer in the chat's last messages are often only there.
3. Check:
   - Does it fit the current state?
   - Does it skip a step: an open decision, a missing plan, a skill that should run first?
   - Does it contradict an earlier decision, in the chat or in the files from step 2?
   - Does it use the right skill?
   - Would a chat without your context understand it?
4. Reply:
   - **Verdict:** "fine", "fine with a change" or "I would not send this", each with a one-sentence reason.
   - **Better:** the improved message, ready to paste, keeping the user's intent. When it should start a skill the user has to type, it starts with /<skill>, or sending it does not start the skill. Leave it out when the verdict is "fine".

The user decides what to make. You only correct the how: order, skill, clarity.
