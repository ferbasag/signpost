# Changelog

## 0.3.4 (2026-12-21)

- README rewritten without the demo GIF: examples of a question, a typed-skill suggestion and the control desk; settings, what it reads and the limits checked against the code. The demo files are gone for now.
- The manifest and skill descriptions have no serial comma.

## 0.3.3 (2026-12-21)

- Every Python call in the hooks and the skill passes `-B`, so signpost writes no `__pycache__` into the plugin folder and really writes only in `~/.signpost`.
- The README says what the code does: a no to a typed-skill suggestion is learned, `/signpost off` leaves the rules in chats already open, the hook reads the end of the chat log with every message and with baton on signpost leaves the large-chat note to baton.
- New demo GIF: four steps with one title each, the part that matters lit, Retina sharp.

## 0.3.2 (2026-12-21)

- Self-check against Claude Code updates: `/signpost doctor` checks every field and format signpost relies on, and the hooks say once per Claude Code version when one has changed.
- README: what signpost does on your machine, why to use it, a demo GIF; `SECURITY.md` and issue templates.

## 0.3.1 (2026-12-21)

Fixes from a test round with twelve blind testers:

- Control desk: no `!` commands or meta lines, empty windows shown as such, a limit on how much it reads.
- The skill list follows Claude Code: personal skills before project skills, parent folders, the matching installation.
- Request checks know typed skills; the list of typed skills is complete.
- An unreadable `config.json` is never overwritten.

## 0.3.0 (2026-12-21)

- signpost speaks 17 languages.
- Typed skills are suggested as text with the line to send, never in a dialog.

## 0.2.1 to 0.2.4 (2026-12-20 and 2026-12-21)

- Suggestions are marked with 🪧.
- Fixes from four review rounds; README and skill texts match the code.

## 0.2.0 (2026-12-20)

- Learns from yes and no; quieter on text that Claude Code sends in your place.
- Robust settings files and a check for your personal map.

## 0.1.0 (2026-12-20)

- First version: skill suggestions at the moments that matter, the control desk `/signpost all`, the check of requests that skip a step.
