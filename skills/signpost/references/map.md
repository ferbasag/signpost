# Personal map: when to use which skill

`~/.signpost/map.md` holds the user's own notes on when a skill fits. In passive mode it is read at every chat start and takes precedence over skill descriptions.

Space: Claude Code passes at most 10,000 characters of hook output, and signpost keeps its whole output under 9,000. The signpost rules take about 3,900, so the map can use up to about 4,100 before it is cut. Keep it under 3,000: the list of skills the user has to type comes after the map and is the first thing cut when space runs out (the user then sees a note at chat start).

At every chat start signpost checks the map against the installed skills: deleted skills are left out and never suggested, and skills installed since the last start that the map does not mention are named once ("new: /xyz, not in your map yet"). A map names a skill as `/xyz` or `` `xyz` ``; names with a hyphen or colon also count as plain words.

1. If the file exists, run `python3 -I -B "<scripts folder>/catalog.py" --unmapped` (`<scripts folder>` is the folder named in the signpost skill text). Show a short summary, the length in characters, and the skills the map lacks with one proposed line each; ask what to change.
2. If it does not exist, draft one from the skill list in the signpost skill text:
   - Group by moment, in the order work happens: start or plan, build, review, write, present, ship, stuck, chat full.
   - One line per skill: `<moment> → /<skill>` plus a prerequisite if any (for example "needs a plan file, run /x first"). Add "(user types)" only for skills the list marks "user types it".
   - Name the typical sequences, for example "plan → build → review".
   - Mark skills that are only being tried out.
   - Leave out skills nobody should be offered; put their names in `~/.signpost/ignore.txt`, one per line.
3. Show the draft. Write the file only after the user says yes. Ask questions only where the descriptions leave a real doubt.
