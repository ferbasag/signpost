#!/usr/bin/env python3
"""signpost settings in ~/.signpost/config.json.

Usage:
  config.py status
  config.py on | off              passive mode
  config.py ask heavy | always    ask before heavy skills only (default), or before every skill
  config.py accounts current | all   control desk: this account only (default), or every
                                     Claude Code account on this machine (~/.claude-*)
  config.py forget                what signpost learned from your yes and no, deleted
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CHOICES, FEEDBACK_FILE, config_problem, load_config, load_feedback, setting, signpost_home, utf8_stdio, write_json  # noqa: E402,E501


def save(cfg):
    write_json("config.json", cfg)


def main(args):
    utf8_stdio()
    cfg, problem = load_config(), config_problem()
    path = os.path.join(signpost_home(), "config.json")
    changes = args[:1] in (["on"], ["off"]) or (len(args) == 2 and args[0] in CHOICES and args[1] in CHOICES[args[0]])
    if changes and problem:
        print(f"Nothing changed: {path} cannot be read, {problem}. Fix it or delete it, then run this again."
              " Until then signpost uses the default settings.")
        return 1
    if args[:1] in (["on"], ["off"]):
        cfg["passive"] = args[0] == "on"
        save(cfg)
    elif len(args) == 2 and args[0] in CHOICES and args[1] in CHOICES[args[0]]:
        cfg[args[0]] = args[1]
        save(cfg)
    elif args[:1] == ["forget"]:
        try:
            os.remove(os.path.join(signpost_home(), FEEDBACK_FILE))
        except OSError:
            pass
    elif args and args[0] != "status":
        print(__doc__)
        return
    home = signpost_home()
    if problem:
        print(f"config.json unreadable ({problem}): default settings active, the file is left as it is. {path}")
    has_map = os.path.exists(os.path.join(home, "map.md"))
    print(f"passive: {'on' if setting('passive') else 'off'} · ask: {setting('ask')} · accounts: {setting('accounts')}"
          f" · big_chat: {setting('big_chat')} tokens · lang: {setting('lang')} (edit config.json to change these two)")
    print(f"personal map: {os.path.join(home, 'map.md') if has_map else 'none yet (/signpost map drafts one)'}")
    fb = load_feedback()
    if fb:
        print("learned: " + ", ".join(f"/{k} {v['yes']} yes {v['no']} no" for k, v in sorted(fb.items())))
    if args[:1] == ["off"]:
        print("Off: no more lines per message from now on; chats started from now get no signpost rules.")
    if args[:1] == ["ask"] and len(args) == 2 and setting("passive"):
        print("New chats get this at start. For this chat, follow it from now on instead of the earlier ask rule:")
        from hook import ASK_ALWAYS, ASK_HEAVY
        print(ASK_ALWAYS if setting("ask") == "always" else ASK_HEAVY)
    if args[:1] == ["on"]:
        print("On: new chats get the rules at start. For this chat, the rules follow:")
        from hook import session_context
        text, notes = session_context()
        print(text)
        if notes:
            print("\nNotes for the user: " + " · ".join(notes))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
