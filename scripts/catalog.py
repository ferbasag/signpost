#!/usr/bin/env python3
"""signpost: every skill and slash command this chat can use, read fresh from disk.

Usage:
  catalog.py             all skills and commands, one line each
  catalog.py --manual    only those the user has to type (Claude cannot start them and
                         never sees them in its own skill list)
  catalog.py --unmapped  only those your map (~/.signpost/map.md) does not mention yet

Sources, for the account of the running session only (CLAUDE_CONFIG_DIR, else ~/.claude):
personal skills and commands, project skills and commands (./.claude/...), and the skills
and commands of enabled plugins. Skills built into Claude Code are not files and are not
listed. signpost itself and names in ~/.signpost/ignore.txt are left out. Never fails: on
any error it prints what it has.
"""
import glob
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (active_config_dir, frontmatter, ignored_names, is_manual, mentions, read_json,  # noqa: E402
                    read_text, signpost_home, utf8_stdio)


def plugin_state(config_dir):
    """{plugin id: enabled} from settings.json and settings.local.json of the account and
    the project; later files win, so a project can switch off a plugin the account enables."""
    state = {}
    for d in (config_dir, os.path.join(os.getcwd(), ".claude")):
        for name in ("settings.json", "settings.local.json"):
            plugins = read_json(os.path.join(d, name), {}).get("enabledPlugins")
            if isinstance(plugins, dict):
                state.update({str(k): bool(v) for k, v in plugins.items()})
    return state


def installed_plugins(config_dir):
    """{plugin id: install path} from <config>/plugins/installed_plugins.json, Claude Code's
    plugin registry (undocumented); None when the file is missing or has another shape."""
    installed = read_json(os.path.join(config_dir, "plugins", "installed_plugins.json"), {}).get("plugins")
    if not isinstance(installed, dict):
        return None
    here = [os.path.normcase(os.path.realpath(d)) for d in project_dirs()]
    out = {}
    for pid, installs in installed.items():
        usable = [i for i in (installs if isinstance(installs, list) else []) if isinstance(i, dict)
                  and isinstance(i.get("installPath"), str) and i["installPath"] and os.path.isdir(i["installPath"])]
        mine = [i for i in usable if isinstance(i.get("projectPath"), str) and i["projectPath"]
                and os.path.normcase(os.path.realpath(i["projectPath"])) in here]
        general = [i for i in usable if not i.get("projectPath")]
        pick = (mine or general)[-1:] if (mine or general) else []
        if pick:  # an install of this project, else one for the whole account; never another project's
            out[str(pid)] = pick[0]["installPath"]
        elif any(isinstance(i, dict) for i in (installs if isinstance(installs, list) else [])):
            out[str(pid)] = ""   # listed, but its folder is gone or belongs to another project
    return out


def enabled_plugins(config_dir):
    """(plugin name, install path) for plugins enabled in this account or project."""
    state, installed = plugin_state(config_dir), installed_plugins(config_dir) or {}
    return [(pid.split("@")[0], path) for pid, path in installed.items()
            if state.get(pid) and path and os.path.isdir(path)]


def plugins_readable():
    """False when settings enable a plugin that the registry does not show installed:
    then signpost cannot tell which plugin skills exist and counts none as deleted."""
    config_dir = active_config_dir()
    enabled = [pid for pid, on in plugin_state(config_dir).items() if on]
    if not enabled:
        return True
    installed = installed_plugins(config_dir)
    return installed is not None and all(pid in installed and installed[pid] and os.path.isdir(installed[pid])
                                         for pid in enabled)


def project_dirs():
    """Folders whose .claude/skills Claude Code loads as project skills: the working folder and, inside a git
    repository, every folder above it up to the repository root, nearest first. A folder whose .claude is
    the account folder itself (a session started in the home folder) is no project."""
    here = os.path.abspath(os.getcwd())
    chain, d = [here], here
    while True:
        if os.path.exists(os.path.join(d, ".git")):
            break
        parent = os.path.dirname(d)
        if parent == d:
            chain = [here]  # not inside a repository: only the working folder
            break
        d = parent
        chain.append(d)
    account = os.path.normcase(os.path.realpath(active_config_dir()))
    return [d for d in chain if os.path.normcase(os.path.realpath(os.path.join(d, ".claude"))) != account]


def entries():
    """{command: (manual, description, argument hint, source, other name, file)}.

    Skills are named by their folder, as Claude Code lists them (tested 20.12.2026: the
    folder name and a different frontmatter `name` both start the skill; the list shows
    "folder (name)"). Earlier sources win as in Claude Code: personal, then project (nearest folder
    first), then plugins."""
    found = {}

    def add(command, path, source, alias=""):
        if command in found:
            return
        fm = frontmatter(path)
        found[command] = (is_manual(fm), fm.get("description", ""), fm.get("argument-hint", ""), source, alias, path)

    def skills(root, prefix, source):
        for p in sorted(glob.glob(os.path.join(root, "skills", "*", "SKILL.md"))):
            folder = os.path.basename(os.path.dirname(p))
            name = frontmatter(p).get("name") or ""
            add(f"/{prefix}{folder}", p, source, f"/{prefix}{name}" if name and name != folder else "")
        for p in sorted(glob.glob(os.path.join(root, "commands", "*.md"))):
            add(f"/{prefix}{os.path.basename(p)[:-3]}", p, source)

    config_dir = active_config_dir()
    skills(config_dir, "", "personal")
    for d in project_dirs():
        skills(os.path.join(d, ".claude"), "", "project")
    for plugin, path in enabled_plugins(config_dir):
        skills(path, plugin + ":", f"plugin {plugin}")
    return found


def short(text, n):
    text = re.sub(r"\s+", " ", text or "").strip()
    return text if len(text) <= n else text[: n - 1].rsplit(" ", 1)[0] + " …"


def visible(command, alias, skip):
    for c in filter(None, (command, alias)):
        name = c.lstrip("/").lower()
        if name.startswith("signpost") or name in skip or name.split(":")[0] in skip or name.split(":")[-1] in skip:
            return False
    return True


def rows(manual_only=False):
    """[(command, manual, description, hint, source, alias)] that signpost may suggest."""
    skip = ignored_names()
    return [(c, *v[:5]) for c, v in sorted(entries().items())
            if visible(c, v[4], skip) and (v[0] or not manual_only)]


def names(short=True, project=None):
    """Every installed skill name, lower case without the slash, aliases included: what may
    count as a skill in a question or in the user's map. short=False leaves out the short
    forms of plugin skills (x for /plugin:x), which may also be another skill's name.
    project=True gives only the skills of this project, False only all others."""
    out = set()
    for command, v in entries().items():
        if project is not None and (v[3] == "project") != project:
            continue
        for c in filter(None, (command, v[4])):
            n = c.lstrip("/").lower()
            out.add(n)
            if short:
                out.add(n.split(":")[-1])
    return out


def changed_at():
    """{name without slash, lower case: when its file last changed}, for newest-first lists."""
    out = {}
    for command, v in entries().items():
        try:
            t = os.path.getmtime(v[5])
        except OSError:
            t = 0
        for c in filter(None, (command, v[4])):
            out[c.lstrip("/").lower()] = t
    return out


def forms(command, alias):
    """The ways a map may name a skill: /plugin:x, its short form x, and its other name."""
    full = command.lstrip("/")
    return {full, full.split(":")[-1]} | ({alias.lstrip("/")} if alias else set())


def unmapped(map_text, found=None):
    """Commands of visible skills that the map does not mention in any form."""
    return [c for c, _m, _d, _h, _s, alias in (found if found is not None else rows())
            if not any(mentions(map_text, f) for f in forms(c, alias))]


def listing(manual_only=False):
    """The catalog as text lines; a broken skill file never breaks a chat."""
    try:
        found = rows(manual_only)
    except Exception as exc:
        return [f"(skill list unavailable: {exc.__class__.__name__})"]
    return format_rows(found) or ["(none)"]


def format_rows(found, marked=True):
    """One line per skill. marked=False leaves out "[user types it; source]", for a list whose heading
    already says that every skill in it is typed by the user."""
    lines = []
    for command, manual, desc, hint, source, alias in found:
        how = "user types it" if manual else "Claude can start it"
        args = f" {hint}" if hint else ""
        also = f" (also {alias})" if alias else ""
        tag = f" [{how}; {source}]" if marked else ""
        lines.append(f"- {command}{args}{also}{tag}: {short(desc, 140 if manual or not marked else 220)}")
    return lines


if __name__ == "__main__":
    utf8_stdio()
    if "--unmapped" in sys.argv[1:]:
        map_text = read_text(os.path.join(signpost_home(), "map.md"))
        try:
            missing = unmapped(map_text) if map_text.strip() else []
        except Exception as exc:
            missing = [f"(skill list unavailable: {exc.__class__.__name__})"]
        if not map_text.strip():
            print("(no map yet: ~/.signpost/map.md does not exist or is empty)")
        else:
            print("\n".join(missing) or "(every skill is in the map)")
    else:
        print("\n".join(listing("--manual" in sys.argv[1:])))
