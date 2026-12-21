#!/usr/bin/env python3
"""signpost: what is happening in the other Claude Code windows. Read-only, local only.

Usage:
  sessions.py [--brief] [--closed] [--hours N] [TERM ...]
      Default: every chat whose window is open right now, for this account only
      (all accounts on this machine with `config.py accounts all`).
      --closed   also chats closed in the last N hours (default 8)
      --brief    one line per chat
      TERM       only chats whose own text, tool calls or working folder contain a term
                 (a folder path or project name). Other open windows are listed in one line.
  sessions.py --full ID [ID ...]
      The working folder and last exchanges of one chat, for a closer look.

The chat that runs this script is skipped. Open windows come from `claude agents --json`
(documented); if that fails, from Claude Code's session registry (<config>/sessions/*.json,
undocumented); if both fail, from recently modified chat logs.
"""
import argparse
import calendar
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import time
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import active_config_dir, all_config_dirs, setting, utf8_stdio  # noqa: E402

RUNNING_SECONDS = 120
SELF = os.environ.get("CLAUDE_CODE_SESSION_ID") or os.environ.get("CLAUDE_SESSION_ID")
NOT_USER = ("<local-command", "Base directory for this skill", "This session is being continued",
            "[Request interrupted", "<task-notification", "Caveat:", "[SYSTEM NOTIFICATION",
            "<agent-message", "Another Claude session sent",
            "<bash-input", "<bash-stdout", "<bash-stderr")  # ! commands: never a request, never their output
NOT_TYPED = ("/clear", "/compact")  # commands that only reset the chat: not a request


def config_dirs():
    if setting("accounts") == "all":
        return all_config_dirs()
    return [active_config_dir()]


def account_label(d):
    name = os.path.basename(d.rstrip("/\\"))
    return "main" if name == ".claude" else name.replace(".claude-", "")


def listed_by_claude(d):
    """Sessions from `claude agents --json` for one config dir, or None if it cannot tell."""
    exe = shutil.which("claude")
    if not exe:
        return None
    env = dict(os.environ)
    env.pop("CLAUDE_CONFIG_DIR", None)
    if os.path.realpath(d) != os.path.realpath(os.path.expanduser("~/.claude")):
        env["CLAUDE_CONFIG_DIR"] = d
    try:
        out = subprocess.run([exe, "agents", "--json"], env=env, capture_output=True, text=True,
                             encoding="utf-8", errors="replace", timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    try:
        listed = json.loads(out)
    except ValueError:  # claude ran but printed no JSON: the command changed
        note_agents(False, d)
        return None
    if isinstance(listed, dict):  # tolerate {"sessions": [...]} should the shape change
        listed = listed.get("sessions") or listed.get("agents")
    if not isinstance(listed, list):
        note_agents(False, d)
        return None
    note_agents(True, d)
    return [s for s in listed if isinstance(s, dict)]


def note_agents(ok, d=None):
    """Tell the self-check (health.py) whether `claude agents --json` still gives a list. Only for the
    account this chat runs in: another account may just not be signed in."""
    if d is not None and os.path.realpath(d) != os.path.realpath(active_config_dir()):
        return
    try:
        import health
        health.record("", {"agents.list": ok})
    except Exception:
        pass


def listed_in_registry(d):
    """Sessions from <config>/sessions/*.json, or None if there is no registry."""
    folder = os.path.join(d, "sessions")
    if not os.path.isdir(folder):
        return None
    out = []
    for f in glob.glob(os.path.join(folder, "*.json")):
        try:
            pid = int(os.path.basename(f)[:-5])
            if os.name != "nt":  # on Windows os.kill(pid, 0) would end the process
                os.kill(pid, 0)
            with open(f, encoding="utf-8") as fh:
                data = json.load(fh)
        except (ValueError, OSError):
            continue
        if isinstance(data, dict):
            out.append(data)
    return out


def open_windows():
    """({sessionId: (account, window name, status)}, whether any source could tell)."""
    found, ok = {}, False
    for d in config_dirs():
        listed = listed_by_claude(d)
        if listed is None:
            listed = listed_in_registry(d)
        if listed is None:
            continue
        ok = True
        for s in listed:
            if s.get("sessionId") and s.get("kind", "interactive") == "interactive":
                found[s["sessionId"]] = (account_label(d), str(s.get("name") or "?"),
                                         str(s.get("status") or "?"), s.get("pid"))
    return found, ok


def self_id(windows):
    """This chat's session id: from the environment, else by the pid of the running Claude."""
    if SELF:
        return SELF
    pid = os.environ.get("CLAUDE_PID")
    for sid, w in windows.items():
        if pid and str(w[3]) == pid:
            return sid
    return None


def chat_logs():
    seen = set()
    for d in config_dirs():
        for p in glob.glob(os.path.join(d, "projects", "*", "*.jsonl")):
            real = os.path.realpath(p)
            if real not in seen:
                seen.add(real)
                yield real


def sid_of(path):
    return os.path.basename(path)[:-6]


def ts(entry):
    try:
        return calendar.timegm(time.strptime(str(entry.get("timestamp"))[:19], "%Y-%m-%dT%H:%M:%S"))
    except (ValueError, TypeError, OverflowError):
        return None


def mtime(path):
    try:
        return os.path.getmtime(path)
    except OSError:  # the log vanished between listing and reading
        return 0


def text_of(content, role):
    if isinstance(content, str):
        t = content
    else:
        t = "\n".join(x["text"] for x in content if isinstance(x, dict) and x.get("type") == "text"
                      and isinstance(x.get("text"), str)) if isinstance(content, list) else ""
    if role == "user":
        t = t.split("<system-reminder>")[0]
        cmd = re.search(r"<command-name>(.*?)</command-name>", t, re.S)
        if cmd:  # a typed slash command: show it as the user typed it
            args = re.search(r"<command-args>(.*?)</command-args>", t, re.S)
            t = (cmd.group(1).strip() + " " + (args.group(1).strip() if args else "")).strip()
        t = re.sub(r"</?pasted_content[^>]*>", " ", t)
    return re.sub(r"\[Image[^\]]*\]", "[image]", t).strip()


def is_user_input(t):
    return bool(t) and not t.startswith(NOT_USER) and t.split()[0] not in NOT_TYPED and t != "[image]"


def load(path):
    """The entries of a chat log that have the expected shape; anything else is skipped."""
    out = []
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if isinstance(e, dict):
                    if not isinstance(e.get("message"), dict):
                        e["message"] = {}
                    out.append(e)
    except OSError:
        pass
    return out


def analyse(path, since):
    """What a chat log says. "unreadable" is True when the log has entries but none in a
    shape signpost knows (no "type" field anywhere, or user and assistant entries whose
    message has no content): a sign that Claude Code changed the format."""
    first, user_msgs, last_claude, changed, cwd = None, [], None, [], None
    finished, own_text, context_tokens, signpost_on = False, [], None, False
    entries, typed, talk, readable = 0, 0, 0, 0
    for e in load(path):
        entries += 1
        cwd = e.get("cwd") if isinstance(e.get("cwd"), str) and e.get("cwd") else cwd
        kind = e.get("type")
        typed += isinstance(kind, str)
        if kind in ("user", "assistant"):
            talk += 1
            readable += isinstance(e["message"].get("content"), (str, list))
        if kind == "system" and e.get("subtype") == "turn_duration":
            finished = True
            continue
        if kind not in ("user", "assistant") or e.get("isMeta"):
            continue  # meta lines are Claude Code's own notes (images, other sessions), not the user
        msg = e["message"]
        content = msg.get("content")
        if kind == "user":
            raw = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)
            if "<command-name>/signpost" in raw:
                signpost_on = True
            t = text_of(content, "user")
            if is_user_input(t):  # tool results and system text do not start a new turn
                finished = False
                first = first or t
                user_msgs.append((ts(e), t))
                own_text.append(t)
        else:
            finished = msg.get("stop_reason") == "end_turn"
            u = msg.get("usage") if isinstance(msg.get("usage"), dict) else {}
            total = 0
            for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"):
                try:
                    total += int(u.get(k) or 0)
                except (TypeError, ValueError):
                    pass
            if total:
                context_tokens = total
            t = text_of(content, "assistant")
            if t:
                last_claude = (ts(e), t)
                own_text.append(t)
            for x in content if isinstance(content, list) else []:
                if isinstance(x, dict) and x.get("type") == "tool_use":
                    inp = x.get("input") if isinstance(x.get("input"), dict) else {}
                    own_text.append(json.dumps(inp, ensure_ascii=False))
                    fp = inp.get("file_path") or inp.get("notebook_path")
                    if isinstance(fp, str) and fp and x.get("name") in ("Edit", "Write", "NotebookEdit") and (ts(e) or 0) >= since:
                        changed.append(fp)
    return {"first": first, "user": user_msgs, "claude": last_claude, "cwd": cwd,
            "changed": list(dict.fromkeys(changed)), "finished": finished,
            "context": context_tokens, "signpost": signpost_on,
            "unreadable": bool(entries) and (not typed or (talk and not readable)),
            "own": "\n".join(own_text + [cwd or ""]).lower()}


def status(path, a, window):
    idle_min = int((time.time() - mtime(path)) // 60)
    if window is None:
        return f"CLOSED, last active {idle_min} min ago" + ("" if a["finished"] else " (closed mid-work)")
    if window[2] == "waiting":
        return "WAITING for your answer (permission prompt or question)"
    if window[2] == "busy" or (not a["finished"] and idle_min < RUNNING_SECONDS / 60):
        return "WORKING"
    if a["finished"]:
        return f"WAITING for you for {idle_min} min"
    return f"STUCK for {idle_min} min mid-work (permission prompt, open question or interrupted?)"


def short(t, n):
    t = " ".join((t or "").split())
    return t if len(t) <= n else t[: n - 1] + " …"


def clock(s):
    return time.strftime("%d.%m. %H:%M", time.localtime(s)) if s else "?"


def rel(path, terms):
    for t in terms:
        if os.path.isabs(t) and path.startswith(t.rstrip("/") + "/"):
            return path[len(t.rstrip("/")) + 1:]
    return path.replace(os.path.expanduser("~"), "~")


BUDGET = 20_000  # characters of the whole overview: Claude Code moves longer tool output to a file


def overview(hours, terms, brief, closed):
    since = time.time() - hours * 3600
    windows, registry_ok = open_windows()
    me = self_id(windows)
    logs = [p for p in chat_logs() if sid_of(p) in windows
            or ((closed or not registry_ok) and mtime(p) > since)]
    logs.sort(key=mtime, reverse=True)
    out = []
    if not registry_ok:
        out.append(f"(Could not list open windows: showing chats active in the last {hours:g} h instead.)")
    lterms = [t.lower() for t in terms]
    who_changed, chats, others, unreadable, seen = defaultdict(list), [], [], 0, {me}
    for p in logs:
        sid = sid_of(p)
        if sid == me:
            continue
        try:
            a = analyse(p, since)
        except Exception:  # an unexpected log format costs this chat, not the whole overview
            unreadable += 1
            seen.add(sid)
            continue
        if a["unreadable"]:
            unreadable += 1
            seen.add(sid)
            continue
        if not a["user"]:
            continue  # an open window without a request yet is named below
        seen.add(sid)
        w = windows.get(sid)
        if lterms and not any(t in a["own"] for t in lterms):
            if w:
                others.append(f"{w[1]}: {status(p, a, w).lower()}, {short(a['first'], 60)}")
            continue
        chats.append((p, sid, a, w))
        for f in a["changed"]:
            who_changed[f].append(sid[:8])
    clash = {f: s for f, s in who_changed.items() if len(set(s)) > 1}
    if not brief:  # first, so it survives any cut
        out.append("######## Same file changed in more than one chat")
        out.append("\n".join(f"- {rel(f, terms)}: {', '.join(sorted(set(s)))}" for f, s in clash.items()) or "- none")
    used, cut = sum(len(x) + 1 for x in out), 0
    for p, sid, a, w in chats:
        label = f"window {w[1]} ({w[0]})" if w else "window closed"
        ctx = f", context ~{a['context'] // 1000}k tokens" if a["context"] else ""
        line = f"- {sid[:8]} | {label} | {status(p, a, w)}{ctx} | {short(a['first'], 90)}"
        if brief or cut:
            block = line
        else:
            rows = [f"\n######## {label}, chat {sid[:8]} (last {clock(mtime(p))}{ctx})", f"Folder: {a['cwd']}",
                    f"Status: {status(p, a, w)}" + ("  |  signpost used there" if a["signpost"] else ""),
                    f"First request: {short(a['first'], 220)}"]
            rows += [f"User {clock(z)}: {short(t, 450)}" for z, t in a["user"][-3:]]
            if a["claude"]:
                rows.append(f"Claude last {clock(a['claude'][0])}: {short(a['claude'][1], 1600)}")
            if a["changed"]:
                rows.append("Changed: " + ", ".join(rel(f, terms) for f in a["changed"][-10:]))
            block = "\n".join(rows)
            if used + len(block) > BUDGET:  # the rest as one line each
                cut, block = 1, "\n(Output limit reached: the remaining chats in one line each; "\
                                "look closer with --full ID.)\n" + line
        out.append(block)
        used += len(block) + 1
    empty = [f"{w[1]} ({w[0]})" for s, w in windows.items() if s not in seen]
    if not chats:
        out.append("No matching chats." + ("" if closed else " Add --closed to include closed chats."))
    if unreadable:
        out.append(f"\n({unreadable} chat logs could not be read; Claude Code may have changed their format.)")
    if others:
        out.append("\nOther open windows: " + " | ".join(others))
    if empty:
        out.append("Open windows without any request yet: " + ", ".join(empty))
    print("\n".join(out))


def full(ids):
    logs = list(chat_logs())
    for i in ids:
        hits = [p for p in logs if os.path.basename(p).startswith(i)]
        if len(hits) != 1:
            print(f"Chat '{i}': {len(hits)} matches, give more characters")
            continue
        talk, cwd = [], None
        for e in load(hits[0]):
            cwd = e.get("cwd") if isinstance(e.get("cwd"), str) and e.get("cwd") else cwd
            role = e.get("type")
            if role in ("user", "assistant") and not e.get("isMeta"):
                t = text_of(e["message"].get("content"), role)
                if t and (role == "assistant" or is_user_input(t)):
                    talk.append((role, ts(e), t))
        print(f"\n######## chat {i}, last exchanges")
        print(f"Folder: {cwd or 'unknown'}")
        tail = talk[-24:]
        for n, (role, z, t) in enumerate(tail):
            limit = 6000 if n == len(tail) - 1 else 1800  # keep the latest message whole
            print(f"\n=== {'USER' if role == 'user' else 'CLAUDE'} {clock(z)} ===\n{short(t, limit)}")


def main(argv):
    utf8_stdio()
    parser = argparse.ArgumentParser(prog="sessions.py", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter, add_help=True)
    parser.add_argument("--brief", action="store_true")
    parser.add_argument("--closed", action="store_true")
    parser.add_argument("--hours", type=float, default=8.0)
    parser.add_argument("--full", nargs="+", metavar="ID")
    parser.add_argument("terms", nargs="*")
    args = parser.parse_intermixed_args(argv)
    if args.full:
        full(args.full + args.terms)
    else:
        overview(args.hours, [t for t in args.terms if t.strip()], args.brief, args.closed)


if __name__ == "__main__":
    main(sys.argv[1:])
