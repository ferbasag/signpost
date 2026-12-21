#!/usr/bin/env python3
"""Self-check: does Claude Code still give signpost what signpost relies on?

signpost depends on things a Claude Code update may change: fields of the hook input, the
answer of AskUserQuestion, the transcript format, CLAUDE_PID, Claude Code's plugin registry
and `claude agents --json`. When one breaks, signpost does not fail loudly, it falls silent
(no learning, no window overview, a wrong skill list). So the hook checks the fields it uses
anyway while it runs, which costs nothing because the data is at hand. A broken check is
remembered here and the user hears of it once, in one line. `/signpost doctor` (this script)
shows the record and actively checks what no hook sees on its own; after an update of Claude
Code, SessionStart runs the quick active checks once.

Rules that keep it quiet when nothing is wrong:
- a check that cannot tell (a fresh chat has no answers yet) gives no verdict and changes nothing;
- a broken check heals only by a good verdict from the same or a newer version, so an old window
  still open next to a new one does not heal what the new version broke;
- the line for a broken check is told once per check and version, decided by creating a marker
  file exclusively, so several windows starting at once do not all tell it;
- the active checks wait for answers of the running version and only count those.

State in <signpost home>/health.json: newest (highest Claude Code version seen), due (active
checks wanted), broken ({check: {since}}), ok ({check: version of the last good verdict}), seen
({event: {version: count}}). Markers in <signpost home>/health-told/. SIGNPOST_SELFCHECK=0
switches the hook side off (the contract tests use it, their hook input is minimal).
Standard library only, Python 3.8+. The hook side never raises.
"""
import glob
import json
import os
import re
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import active_config_dir, message, read_json, signpost_home, utf8_stdio, write_json  # noqa: E402

TESTED = "2.1.353"  # the Claude Code version the last release was tested with (README says the same)
FILE = "health.json"
CHECKS = {
    "hook.session_start": "SessionStart sends source (startup, resume, clear, compact, fork)",
    "hook.prompt": "UserPromptSubmit sends prompt, session_id and transcript_path",
    "hook.ask_answers": "the AskUserQuestion result carries the chosen answers (learning from yes and no)",
    "env.claude_pid": "CLAUDE_PID is set in the terminal (finding this chat among the windows)",
    "transcript.answers": "the transcript holds Claude's answers as type assistant (control desk, learning)",
    "transcript.usage": "answers in the transcript carry message.usage with the input counters (large-chat note)",
    "transcript.text": "answers in the transcript carry text blocks (learning from typed replies)",
    "registry.plugins": "plugins/installed_plugins.json lists signpost (skill list)",
    "agents.list": "`claude agents --json` lists the open windows (/signpost all)",
}
VERSION_RE = re.compile(r"claude-code_(\d+(?:-\d+)+)")
NUMBER_RE = re.compile(r"\d+(\.\d+)+")
COUNTERS = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
KEEP_VERSIONS = 3
COUNT_CAP = 50  # past this, counting one more event is not worth a write
TAIL = 2 * 1024 * 1024
TEXTLESS = 20  # answers without a single text block before transcript.text counts as broken
NEWEST = 3  # the newest answers that decide transcript.usage
NO_ANSWER_LINES = 50  # lines of the running version without a single answer: transcript.answers broken


def cc_version(entry=None):
    """The running Claude Code version: from AI_AGENT (claude-code_2-1-353_agent), else from a
    transcript line, else ""."""
    m = VERSION_RE.search(os.environ.get("AI_AGENT", ""))
    return m.group(1).replace("-", ".") if m else entry_version(entry)


def entry_version(entry):
    v = entry.get("version") if isinstance(entry, dict) else None
    return v if isinstance(v, str) and NUMBER_RE.fullmatch(v) else ""


def version_key(v):
    """A sortable form of a version; () for anything that is not one (a hand-edited state file)."""
    return tuple(int(x) for x in v.split(".")) if isinstance(v, str) and NUMBER_RE.fullmatch(v) else ()


def load():
    data = read_json(os.path.join(signpost_home(), FILE), {})
    for key in ("broken", "seen", "ok"):
        if not isinstance(data.get(key), dict):
            data[key] = {}
    return data


def save(data):
    try:
        write_json(FILE, data)
        return True
    except (OSError, TypeError, ValueError):
        return False


def record(event, results, version=""):
    """Remember what one hook or script saw. results: {check: True | False | None}; None means no
    verdict. Returns the state as written."""
    version = version or cc_version()
    data = load()
    before = json.dumps(data, sort_keys=True)
    if version and version_key(version) > version_key(data.get("newest")):
        data["newest"], data["due"] = version, True  # first run or an update: run the active checks
    if event and version:
        counts = data["seen"].get(event)
        counts = data["seen"][event] = counts if isinstance(counts, dict) else {}
        n = counts.get(version) if isinstance(counts.get(version), int) else 0
        counts[version] = min(n + 1, COUNT_CAP)
        for old in sorted(counts, key=version_key)[:-KEEP_VERSIONS]:
            counts.pop(old, None)
    for check, verdict in results.items():
        b = data["broken"].get(check)
        if verdict is False and not isinstance(b, dict):
            data["broken"][check] = {"since": version or "?"}
        elif verdict is True:
            if version:
                data["ok"][check] = version
            since = b.get("since") if isinstance(b, dict) else None
            if b is not None and (not isinstance(b, dict) or version_key(version) >= version_key(since)):
                data["broken"].pop(check, None)  # healed only by the same or a newer version
    if json.dumps(data, sort_keys=True) != before:
        save(data)
    return data


def first_to_tell(check, version):
    """True for exactly one caller per check and version: the one that creates the marker."""
    folder = os.path.join(signpost_home(), "health-told")
    try:
        os.makedirs(folder, exist_ok=True)
        fd = os.open(os.path.join(folder, re.sub(r"[^\w.-]", "_", f"{check}@{version}")),
                     os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.close(fd)
        return True
    except OSError:
        return False


def notice():
    """One line for the user about broken checks not yet told for their version, or None. At most
    two names, so the line always fits."""
    data = load()
    new = sorted(c for c, b in data["broken"].items()
                 if isinstance(b, dict) and first_to_tell(c, str(b.get("since") or "?")))
    if not new:
        return None
    since = max((str(data["broken"][c].get("since") or "?") for c in new), key=version_key)
    return message("broken", version=since, checks=", ".join(new[:2]) + (" …" if len(new) > 2 else ""))


# ---------- what the hook sees anyway ----------

def ask_answers(tool_response):
    """Does an AskUserQuestion result still carry the answers? None when it cannot tell (an error)."""
    if isinstance(tool_response, str):  # the older text form "question"="label", an error or a refusal
        return True if '"="' in tool_response else None
    stack, depth = [tool_response], 0
    while stack and depth < 200:
        depth += 1
        x = stack.pop()
        if isinstance(x, dict):
            if isinstance(x.get("answers"), dict):
                return True
            stack.extend(x.values())
        elif isinstance(x, list):
            stack.extend(x)
        elif isinstance(x, str) and '"="' in x:
            return True
    if isinstance(tool_response, (dict, list)) and any("rror" in str(k) for k in (
            tool_response if isinstance(tool_response, dict) else [])):
        return None
    return False if tool_response is not None else None


def registry():
    """Does Claude Code's plugin registry list this plugin (any of its versions)? None when signpost
    runs from somewhere else, such as a clone or a --plugin-dir checkout."""
    root = os.path.realpath(os.environ.get("CLAUDE_PLUGIN_ROOT") or os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))))
    config = active_config_dir()
    cache = os.path.realpath(os.path.join(config, "plugins", "cache"))
    rel = os.path.relpath(root, cache).replace("\\", "/").split("/") if root.startswith(cache + os.sep) else []
    if len(rel) < 3:  # <cache>/<marketplace>/<plugin>/<version>
        return None
    plugins = read_json(os.path.join(config, "plugins", "installed_plugins.json"), {}).get("plugins")
    if not isinstance(plugins, dict):
        return False
    installs = plugins.get(f"{rel[1]}@{rel[0]}")  # an open window may still run an older version folder
    return isinstance(installs, list) and any(isinstance(i, dict) and isinstance(i.get("installPath"), str)
                                              and i["installPath"] for i in installs)


def scan(entries, version=""):
    """Among the main-chain answers of these entries (oldest first), only lines of version when given:
    (lines, answers, whether each answer had usage newest first, answers with a text block)."""
    lines = answers = text = 0
    newest = []
    for e in reversed(entries):
        if not isinstance(e, dict) or (version and entry_version(e) != version):
            continue
        lines += 1
        if e.get("type") != "assistant" or e.get("isSidechain"):
            continue
        answers += 1
        m = e.get("message") if isinstance(e.get("message"), dict) else {}
        u = m.get("usage")
        if len(newest) < NEWEST:
            newest.append(isinstance(u, dict) and any(isinstance(u.get(k), int) for k in COUNTERS))
        content = m.get("content")
        text += isinstance(content, list) and any(isinstance(b, dict) and b.get("type") == "text" for b in content)
    return lines, answers, newest, text


def verdicts(lines, answers, newest, text):
    usage = True if newest and newest[0] else (False if len(newest) >= NEWEST and not any(newest) else None)
    return {"transcript.answers": True if answers else (False if lines >= NO_ANSWER_LINES else None),
            "transcript.usage": usage,
            "transcript.text": True if text else (False if answers >= TEXTLESS else None)}


def tail_entries(path, size=TAIL):
    try:
        with open(path, "rb") as f:
            end = f.seek(0, 2)
            f.seek(max(0, end - size))
            lines = f.read().split(b"\n")
    except (OSError, TypeError, ValueError):
        return []
    out = []
    for line in lines[1:] if end > size else lines:
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def pid_checked_here():
    return os.environ.get("CLAUDE_CODE_ENTRYPOINT") == "cli"  # other entrypoints may run without it


def hook_results(data, entries=None):
    """What one hook call tells about Claude Code: {check: verdict}."""
    event = data.get("hook_event_name")
    out = {}
    if event == "SessionStart":
        source = data.get("source")
        out["hook.session_start"] = isinstance(source, str) and bool(source)
        if pid_checked_here():
            out["env.claude_pid"] = os.environ.get("CLAUDE_PID", "").isdigit()
        out["registry.plugins"] = registry()
    elif event == "UserPromptSubmit":
        out["hook.prompt"] = all(isinstance(data.get(k), str) and (data[k] or k == "prompt")
                                 for k in ("prompt", "session_id", "transcript_path"))
        if entries:  # text blocks only in the active checks: long tool runs have none for a while
            found = verdicts(*scan(entries))
            out["transcript.usage"] = found["transcript.usage"]
            out["transcript.answers"] = True if found["transcript.answers"] else None
    elif event == "PostToolUse" and data.get("tool_name") == "AskUserQuestion":
        out["hook.ask_answers"] = ask_answers(data.get("tool_response")) if "tool_response" in data else False
    return out


def check_hook(data):
    """Called by hook.py for each event: record, run the active checks after an update, and return a
    line for the user or None. Never raises."""
    if os.environ.get("SIGNPOST_SELFCHECK") == "0":
        return None
    try:
        event = data.get("hook_event_name") if isinstance(data.get("hook_event_name"), str) else ""
        if event not in ("SessionStart", "UserPromptSubmit", "PostToolUse"):
            return None
        entries = None
        if event == "UserPromptSubmit" and isinstance(data.get("transcript_path"), str):
            entries = tail_entries(data["transcript_path"], 400_000)  # what context_tokens reads too
        version = cc_version() or next((entry_version(e) for e in reversed(entries or []) if entry_version(e)), "")
        record(event, hook_results(data, entries), version)
        if event == "SessionStart" and load().get("due"):
            run_due()
        return notice()
    except Exception:
        return None


# ---------- active checks ----------

def newest_transcripts(limit=5, days=14):
    """The newest transcripts of this account only."""
    cutoff, found = time.time() - days * 86400, []
    for p in glob.glob(os.path.join(active_config_dir(), "projects", "*", "*.jsonl")):
        try:
            mtime = os.path.getmtime(p)
        except OSError:
            continue
        if mtime >= cutoff:
            found.append((mtime, p))
    return [p for _, p in sorted(found, reverse=True)[:limit]]


def active(version="", with_agents=False):
    """Checks no hook sees by itself, from the end of the newest transcripts of this account (only
    counted, nothing kept or shown). Only lines of the running version count, when it is known;
    with_agents also runs `claude agents --json`. Returns ({check: verdict}, answers counted)."""
    version = version or cc_version()
    lines = answers = text = 0
    newest = []
    for p in newest_transcripts():
        n, a, u, t = scan(tail_entries(p), version)
        lines, answers, text = lines + n, answers + a, text + t
        newest += u[:max(0, NEWEST - len(newest))]
    out = verdicts(lines, answers, newest, text)
    if with_agents:
        out["agents.list"] = agents_list()
    return out, answers


def agents_list():
    """True when `claude agents --json` gives a list, False when it no longer does, None without claude."""
    if not shutil.which("claude"):
        return None
    import sessions  # only here: it starts claude
    return sessions.listed_by_claude(active_config_dir()) is not None


def run_due():
    """After an update (or the first run): the active checks, until enough answers of the new version
    were there to judge every one of them."""
    results, answers = active()
    data = record("", results)
    if answers >= TEXTLESS or results.get("transcript.answers") is False:
        data["due"] = False
        save(data)


def doctor():
    """Lines for `/signpost doctor` and whether everything is fine."""
    version = cc_version()
    results, _ = active(version, with_agents=True)
    if pid_checked_here():
        results["env.claude_pid"] = os.environ.get("CLAUDE_PID", "").isdigit()
    results["registry.plugins"] = registry()
    data = record("", results, version)
    version = version or str(data.get("newest") or "")
    lines = [f"Claude Code {version or '(version unknown)'}, signpost tested with {TESTED}"
             + (" (newer than tested)" if version_key(version) > version_key(TESTED) else "")]
    for check, what in CHECKS.items():
        b = data["broken"].get(check)
        if isinstance(b, dict):
            state = f"BROKEN since {b.get('since', '?')}"
        elif check == "env.claude_pid" and not pid_checked_here():
            state = "not checked here"
        elif version and data["ok"].get(check) == version:
            state = "ok"
        else:
            state = f"ok in {data['ok'][check]}" if isinstance(data["ok"].get(check), str) else "not seen yet"
        lines.append(f"{state:<20} {check:<20} {what}")
    seen = []
    for ev, counts in sorted(data["seen"].items()):
        if isinstance(counts, dict):
            n = counts.get(version) if isinstance(counts.get(version), int) else 0
            seen.append(f"{ev} {n}{'+' if n >= COUNT_CAP else ''}")
    lines.append(f"hooks seen in this version: {', '.join(seen) or 'none yet'}")
    return lines, not data["broken"]


def main():
    utf8_stdio()
    lines, fine = doctor()
    print("\n".join(lines))
    sys.exit(0 if fine else 1)


if __name__ == "__main__":
    main()
