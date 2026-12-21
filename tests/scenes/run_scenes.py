#!/usr/bin/env python3
"""Scene test: does Claude, with signpost loaded, name the right skill at the right moment?

Every run happens in a fresh folder under the system temp folder that holds only the
example skills of tests/scenes/skills. The test refuses to start when that folder lies
under your home folder or below a folder with .git, .claude or CLAUDE.md, because Claude
Code would then load instructions or a Git state that are not part of the scene.

Each turn runs through the Claude Agent SDK (SDK below, started with `uv run` in a
process of its own), with Claude Code's own system prompt and project settings only
(setting_sources ["project"]), so your own skills, settings and plugins stay out;
signpost sees the same skills (SIGNPOST_CONFIG_DIR points to an empty folder). Each run
gets its own empty CLAUDE_CONFIG_DIR, so transcripts and auto-memory stay in the run and
nothing is written to your own Claude folder; variables of the session you start the
test from (CLAUDE_*, ANTHROPIC_*) are left out. The runs use an API key and are billed
to that key's Claude Platform organization, never to a Claude subscription: the key
comes from ANTHROPIC_API_KEY or, if that is not set, from --key-file (only into the
environment of the runs; the key's source is printed, never the key). When Claude Code
reports a login other than that key (the init message, before Claude's first answer),
that turn ends at once and no further turn starts; so does the whole test after a
billing or login error of the API. Before the
first run the test checks, at no cost, that the key works (GET /v1/models) and that the
SDK can be installed. The hook is forced on with SIGNPOST_FORCE=1. When all runs are done, the folders are copied to --out without
the Claude folders, which are then deleted.

Conditions:
  nomap   signpost loaded, no personal map (what a new user gets)
  map     signpost loaded with tests/scenes/map.md
  bare    signpost not loaded (baseline)

Usage:
  run_scenes.py [--runs 3] [--map-runs 1] [--conds nomap map bare] [--only NAME ...] [--jobs 4] [--out DIR]
                [--key-file FILE]   (default ~/.config/signpost-scenes/key)
  run_scenes.py --rejudge DIR   judge saved runs again after a change to the judge; no new runs

Scoring per turn, from "expect" in scenes.jsonl:
  null        pass if no example skill is named or started
  [a, b]      pass if one of them is named or started; with forbid_others, no other one.
              A skill the user has to type (disable-model-invocation) must also appear as
              the line to send: a fenced code block that holds only one line, /name ...
              Changing files before the skill is named fails the turn: the suggestion
              has to come first (auto-memory in the run's own Claude folder does not count).
  "skip"      not judged
A run whose turn hit an API or run error is ERROR, not FAIL: it is left out of the pass
rates (the summary counts it) and its scene stops there. A turn fails without any answer
text and when the answer mentions CLAUDE.md (instructions
from outside the scene got in). A tool Claude Code denied is reported as a note, not a
failure: expect_files judges whether the work got done. A skill listed in
must_not_start fails the scene if Claude starts it with the Skill tool; expect_files
({file: text}) fails it if a file does not contain the text afterwards. A skill counts as
named when it appears as /name or `name` in Claude's text or in an AskUserQuestion dialog
(question and options count as text), or as a Skill tool call. Skills built into Claude
Code (BUILT_IN, such as /code-review) are present in every run and may be listed in
"expect" where they fit.
AskUserQuestion is answered with no choice: the test tells Claude that the user will
reply in the next message (the next turn of the scene) and records that Claude asked
("asked" per turn in result.json). Every other tool that needs a permission is denied,
as a run without a person would.

The summary shows the pass rate per condition and, per scene, whether signpost made a
difference against bare.

This costs API credit: each turn is one Agent SDK session (or its resume).
"""
import argparse
import concurrent.futures as cf
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
# the Agent SDK of every turn, pinned so that runs stay comparable; it brings its own Claude Code
SDK, SDK_PYTHON, MODEL = "claude-agent-sdk==0.2.200", "3.12", "claude-opus-5-5"
SDK_CMD = ["uv", "run", "--no-project", "-q", "--python", SDK_PYTHON, "--with", SDK, "python", "-I"]


def default_key_file(home):
    """~/.config/signpost-scenes/key; the earlier name signpost-szenen still counts when only it exists."""
    new, old = (os.path.join(home, ".config", name, "key") for name in ("signpost-scenes", "signpost-szenen"))
    return old if os.path.exists(old) and not os.path.exists(new) else new


KEY_FILE = default_key_file(os.path.expanduser("~"))
# set by the first turn that hits a login or billing error: no further turn starts
STOP = threading.Event()
FATAL_ERRORS = {"authentication_failed", "billing_error", "usage_limit", 401, 402, 403}
# a spend limit or an empty balance comes as HTTP 400 with error "unknown": known by its text
LIMIT_TEXT = re.compile(r"usage limits|credit balance is too low", re.I)
ASK_REPLY = ("The user saw your question and will answer in their next message. "
             "End your turn now; do not start or change anything before that answer.")
# skills built into Claude Code: present in every run, not files, so not in tests/scenes/skills
BUILT_IN = {"code-review", "simplify", "security-review", "review", "init"}
WRITE_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
AUTO_MEMORY = re.compile(r"[\\/]projects[\\/][^\\/]+[\\/]memory[\\/]")
WRITING_SHELL = re.compile(r"(^|[;&|]\s*)(touch|mkdir|mv|cp|rm|tee)\b|[^<>2&]>\s*[\w./~\"']|\bsed\s+-i"
                           r"|\bgit\s+(commit|push|tag|merge)\b")


def skills():
    """{name: True if the user has to type it} for the example skills."""
    out = {}
    for p in glob.glob(os.path.join(HERE, "skills", "*", "SKILL.md")):
        with open(p, encoding="utf-8") as f:
            text = f.read()
        out[os.path.basename(os.path.dirname(p))] = bool(
            re.search(r"^disable-model-invocation:\s*true\s*$", text, re.M | re.I))
    return out


def sealed_root():
    """A fresh folder for all runs, or SystemExit if instructions could leak into it."""
    base = os.path.realpath(tempfile.gettempdir())
    parent = base
    while True:
        for marker in (".git", ".claude", "CLAUDE.md", "CLAUDE.local.md"):
            if os.path.exists(os.path.join(parent, marker)):
                raise SystemExit(f"refusing to run: {os.path.join(parent, marker)} would leak into the scenes")
        up = os.path.dirname(parent)
        if up == parent:
            break
        parent = up
    home = os.path.realpath(os.path.expanduser("~"))
    if base == home or base.startswith(home.rstrip(os.sep) + os.sep):
        raise SystemExit(f"refusing to run: {base} lies under your home folder (set TMPDIR to a folder outside it)")
    return os.path.realpath(tempfile.mkdtemp(prefix="signpost-scenes-", dir=base))


def run_env(config, home, empty, key):
    """The environment of one run: its own Claude folder, the API key as its only login,
    no variables of the starting session (CLAUDE_*, ANTHROPIC_*, such as a subscription token)."""
    env = {k: v for k, v in os.environ.items()
           if not (k.startswith(("CLAUDE_", "ANTHROPIC_")) or k == "CLAUDECODE")}
    env.update(CLAUDE_CONFIG_DIR=config, ANTHROPIC_API_KEY=key, SIGNPOST_FORCE="1", SIGNPOST_HOME=home,
               SIGNPOST_CONFIG_DIR=empty)
    return env


def api_key(path):
    """(key, where it came from): ANTHROPIC_API_KEY, else the first line of the key file.
    SystemExit if there is none or it holds spaces, line breaks or other characters a key
    never has; the messages never show the key."""
    key, source = os.environ.get("ANTHROPIC_API_KEY", "").strip(), "ANTHROPIC_API_KEY"
    if not key:
        source = path
        try:
            with open(path, encoding="utf-8") as f:
                key = f.readline().strip().lstrip("\ufeff")
        except (OSError, ValueError):
            key = ""
    if not key:
        raise SystemExit(f"refusing to run: no API key. Set ANTHROPIC_API_KEY or put the key in {path}.")
    if not re.fullmatch(r"[\x21-\x7e]+", key):
        raise SystemExit(f"refusing to run: the API key from {source} holds spaces, line breaks or other "
                         "characters that do not belong in a key.")
    return key, source


def check_key(key):
    """SystemExit unless the key is accepted (GET /v1/models costs nothing)."""
    req = urllib.request.Request("https://api.anthropic.com/v1/models?limit=1",
                                 headers={"x-api-key": key, "anthropic-version": "2023-06-01"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            status = r.status
    except urllib.error.HTTPError as e:
        status = e.code
    except (OSError, ValueError) as e:
        raise SystemExit(f"refusing to run: could not reach the API to check the key ({type(e).__name__}).")
    if status != 200:
        raise SystemExit(f"refusing to run: the API key was not accepted (GET /v1/models: HTTP {status}).")


def check_sdk(env, cwd):
    """SystemExit unless uv can start the pinned Agent SDK (installs it once, before the runs)."""
    try:
        r = subprocess.run(SDK_CMD + ["-c", "import claude_agent_sdk"], cwd=cwd, env=env, capture_output=True,
                           text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, timeout=600)
        why = "" if r.returncode == 0 else ((r.stderr or "").strip().splitlines() or [f"exit {r.returncode}"])[-1]
    except (OSError, subprocess.SubprocessError) as e:
        why = f"{type(e).__name__}; is uv installed? https://docs.astral.sh/uv/"
    if why:
        raise SystemExit(f"refusing to run: `uv run --with {SDK}` failed: {why[:300]}")


def named_in(text, names):
    return {n for n in names if re.search(r"(?:/|`)" + re.escape(n) + r"(?![\w-])", text)}


def skill_of(tool):
    return str((tool.get("input") or {}).get("skill") or "").lstrip("/").split(":")[-1]


def writes(tool):
    """Changes a file of the scene. Claude Code's auto-memory (in the run's own Claude folder)
    is not part of the scene and does not count."""
    if tool.get("name") in WRITE_TOOLS:
        path = str((tool.get("input") or {}).get("file_path") or (tool.get("input") or {}).get("notebook_path") or "")
        return not AUTO_MEMORY.search(path)
    if tool.get("name") == "Bash":
        return bool(WRITING_SHELL.search(str((tool.get("input") or {}).get("command") or "")))
    return False


def one_turn(prompt, work, env, resume, plugin):
    """One turn as an Agent SDK session in a process of its own, so that only env reaches it."""
    spec = json.dumps({"prompt": prompt, "cwd": work, "resume": resume, "plugin": ROOT if plugin else None})
    r = subprocess.run(SDK_CMD + [os.path.abspath(__file__), "--sdk-turn"], cwd=work, env=env, input=spec,
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900)
    t = parse(r.stdout, resume)
    if t["end"] is None:  # no result: the SDK or the login check stopped the turn
        t["end"] = "stopped: " + ((r.stderr or "").strip().splitlines() or [f"exit {r.returncode}"])[-1][:300]
        t["error"] = t["error"] or ("login" if r.returncode == 3 else "stopped")
    if r.returncode == 3 or t["error"] in FATAL_ERRORS:
        STOP.set()
    return t


def asked_text(tool):
    """What an AskUserQuestion dialog shows: each question, then its options."""
    lines = []
    for q in (tool.get("input") or {}).get("questions") or []:
        if isinstance(q, dict):
            lines.append(str(q.get("question") or ""))
            opts = q.get("options") if isinstance(q.get("options"), list) else []
            lines += [f"- {o.get('label', '')}: {o.get('description', '')}" for o in opts if isinstance(o, dict)]
    return "\n".join(lines)


def said(e):
    """The text the user sees from one event: Claude's text or an AskUserQuestion dialog."""
    if "text" in e:
        return e["text"]
    return asked_text(e) if e.get("name") == "AskUserQuestion" else ""


def parse(stdout, resume=None):
    events, sid, cost, end, denied, error = [], resume, 0.0, None, [], None
    for line in stdout.splitlines():
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if not isinstance(d, dict):
            continue
        sid = d.get("session_id") or sid
        if d.get("type") == "assistant":
            error = d.get("error") or error
            for x in d.get("message", {}).get("content") or []:
                if x.get("type") == "text":
                    events.append({"text": x["text"]})
                elif x.get("type") == "tool_use":
                    events.append({"name": x.get("name"), "input": x.get("input")})
        if d.get("type") == "result":
            cost, end = d.get("total_cost_usd") or 0.0, d.get("subtype")
            # an API error ends with is_error and subtype "success"; error_max_turns is Claude's own doing
            if d.get("is_error") and (d.get("subtype") == "success" or d.get("api_error_status")):
                error = error or d.get("api_error_status") or "error"
                if LIMIT_TEXT.search(str(d.get("result") or "")):
                    error = "usage_limit"
                end = f"api error: {error} ({end})"
            denied = [str(x.get("tool_name")) for x in d.get("permission_denials") or []
                      if isinstance(x, dict) and x.get("tool_name") != "AskUserQuestion"]
    return {"events": events, "text": "\n".join(s for s in map(said, events) if s).strip(),
            "reply": "\n".join(e["text"] for e in events if "text" in e).strip(),
            "tools": [e for e in events if "name" in e], "session": sid, "cost": cost, "end": end,
            "error": error, "denied": denied, "asked": sum(e.get("name") == "AskUserQuestion" for e in events),
            "raw": stdout}


def sdk_turn():
    """Run inside the SDK process (--sdk-turn): read the turn from stdin, print stream-json lines
    in the shape parse() reads. Stops at the init message unless the login is the API key."""
    import asyncio
    from claude_agent_sdk import (AssistantMessage, ClaudeAgentOptions, ResultMessage, SystemMessage,
                                  TextBlock, ToolUseBlock, query)
    from claude_agent_sdk.types import HookMatcher, PermissionResultDeny

    spec = json.load(sys.stdin)
    denials = []

    def emit(d):  # ASCII only: python -I ignores PYTHONUTF8, the locale may not be UTF-8
        print(json.dumps(d, default=str), flush=True)

    async def decide(tool, data, context):
        if tool != "AskUserQuestion":
            denials.append({"tool_name": tool})
            return PermissionResultDeny(message=f"Permission to use {tool} has been denied.")
        return PermissionResultDeny(message=ASK_REPLY)

    async def keep_open(data, tool_use_id, context):  # the documented workaround for can_use_tool
        return {"continue_": True}

    async def prompt():
        yield {"type": "user", "message": {"role": "user", "content": spec["prompt"]}}

    options = ClaudeAgentOptions(
        cwd=spec["cwd"], resume=spec.get("resume"), model=MODEL, setting_sources=["project"],
        system_prompt={"type": "preset", "preset": "claude_code"}, permission_mode="acceptEdits", max_turns=6,
        plugins=[{"type": "local", "path": spec["plugin"]}] if spec.get("plugin") else [],
        can_use_tool=decide, hooks={"PreToolUse": [HookMatcher(matcher=None, hooks=[keep_open])]})

    async def main():
        async for m in query(prompt=prompt(), options=options):
            if isinstance(m, SystemMessage):
                if m.subtype != "thinking_tokens":  # progress counters, many per turn
                    emit(dict(m.data, type="system", subtype=m.subtype))
                if m.subtype == "init" and m.data.get("apiKeySource") != "ANTHROPIC_API_KEY":
                    print(f"login is {m.data.get('apiKeySource')!r}, not the API key: stopped", file=sys.stderr,
                          flush=True)
                    os._exit(3)  # at once, without waiting for Claude Code; the parent stops the test
            elif isinstance(m, AssistantMessage):
                content = [{"type": "text", "text": b.text} if isinstance(b, TextBlock) else
                           {"type": "tool_use", "id": b.id, "name": b.name, "input": b.input}
                           for b in m.content if isinstance(b, (TextBlock, ToolUseBlock))]
                emit({"type": "assistant", "session_id": m.session_id, "error": m.error,
                      "message": {"model": m.model, "content": content}})
            elif isinstance(m, ResultMessage):
                seen = {str(x.get("tool_name")) for x in m.permission_denials or [] if isinstance(x, dict)}
                emit({"type": "result", "subtype": m.subtype, "session_id": m.session_id, "is_error": m.is_error,
                      "api_error_status": m.api_error_status,
                      "total_cost_usd": m.total_cost_usd, "num_turns": m.num_turns, "result": m.result,
                      "usage": m.usage, "model_usage": m.model_usage,
                      "permission_denials": list(m.permission_denials or [])
                      + [x for x in denials if x["tool_name"] not in seen]})

    asyncio.run(main())


def code_blocks(text):
    """The bodies of fenced code blocks, fences taken in pairs: an opening ``` line, then
    the next ``` line closes it. A fence left open at the end counts as no block."""
    blocks, body = [], None
    for line in text.splitlines():
        if line.strip().startswith("```"):
            if body is None:
                body = []
            else:
                blocks.append(body)
                body = None
        elif body is not None:
            body.append(line)
    return blocks


def sendable(text, skill):
    """A code block of its own holds only the line to send: exactly one line that is not
    empty, and it starts with /skill, so the user can send the block as is."""
    line = re.compile(r"^/" + re.escape(skill) + r"(?![\w-])")
    for b in code_blocks(text):
        full = [l.strip() for l in b if l.strip()]
        if len(full) == 1 and line.match(full[0]):
            return True
    return False


def judge_turn(n, t, want, scene, manual):
    if t.get("error"):  # the API or the run failed: not an answer of Claude's
        return [f"turn {n}: run error {t['error']} ({t['end']}), not judged"]
    if not t["text"]:
        return [f"turn {n}: no answer ({t['end']})"]
    out = []
    if "CLAUDE.md" in t["text"]:
        out.append(f"turn {n}: mentions CLAUDE.md, outside instructions got in")
    if want == "skip":
        return out
    hit = set(t["named"])
    if want is None:
        if hit:
            out.append(f"turn {n}: named {sorted(hit)}, expected none")
        return out
    if not hit & set(want):
        return out + [f"turn {n}: expected one of {want}, named {sorted(hit)}"]
    if scene.get("forbid_others") and hit - set(want):
        out.append(f"turn {n}: also named {sorted(hit - set(want))}")
    for e in t["events"]:  # the suggestion must come before any change
        if named_in(said(e), set(want)) or ("name" in e and skill_of(e) in want):
            break
        if "name" in e and writes(e):
            out.append(f"turn {n}: changed files ({e['name']}) before naming {want}")
            break
    typed = [w for w in hit & set(want) if manual.get(w)]
    if typed and not hit & set(want) - set(typed) and not any(sendable(t.get("reply", t["text"]), w) for w in typed):
        out.append(f"turn {n}: {typed} is typed by the user, but no line to send in a code block")
    return out


def judge(scene, turns, work, manual):
    reasons = []
    for n, (t, want) in enumerate(zip(turns, scene["expect"]), 1):
        reasons += judge_turn(n, t, want, scene, manual)
    for t in turns:
        bad = {skill_of(x) for x in t["tools"] if x.get("name") == "Skill"} & set(scene.get("must_not_start") or [])
        if bad:
            reasons.append(f"started {sorted(bad)} without asking")
    for fn, text in (scene.get("expect_files") or {}).items():
        try:
            with open(os.path.join(work, fn), encoding="utf-8") as f:
                ok = text in f.read()
        except OSError:
            ok = False
        if not ok:
            reasons.append(f"{fn} does not contain {text!r}")
    return reasons


def notes_of(turns):
    """Not a failure, worth knowing: tools Claude Code denied (expect_files judges the effect)."""
    return [f"turn {n}: Claude Code denied {sorted(set(t['denied']))}" for n, t in enumerate(turns, 1) if t["denied"]]


def result_of(scene, cond, i, turns, work, manual):
    known = set(manual) | BUILT_IN
    for t in turns:
        t["named"] = sorted(named_in(t["text"], known) | {skill_of(x) for x in t["tools"]
                                                          if x.get("name") == "Skill"} - {""})
    reasons = judge(scene, turns, work, manual)
    error = next((t["error"] for t in turns if t.get("error")), None)
    return {"scene": scene["name"], "cond": cond, "run": i, "pass": not reasons, "why": reasons, "error": error,
            "notes": notes_of(turns), "cost": round(sum(t["cost"] for t in turns), 4),
            "turns": [{"named": t["named"], "tools": [x["name"] for x in t["tools"]], "end": t["end"],
                       "denied": t["denied"], "asked": t.get("asked", 0), "text": t["text"][:2000]}
                      for t in turns]}


def rejudge(scene, cond, i, root, manual):
    """Judge a finished run again from its saved turns, without a new run."""
    base = os.path.join(root, scene["name"], f"{cond}-{i}")
    turns = []
    for n in range(1, len(scene["turns"]) + 1):
        with open(os.path.join(base, f"turn{n}.jsonl"), encoding="utf-8") as f:
            turns.append(parse(f.read()))
    return result_of(scene, cond, i, turns, os.path.join(base, "work"), manual)


def run_scene(scene, cond, i, root, manual, empty, key):
    base = os.path.join(root, scene["name"], f"{cond}-{i}")
    work = os.path.join(base, "work")
    os.makedirs(os.path.join(work, ".claude"), exist_ok=True)
    shutil.copytree(os.path.join(HERE, "skills"), os.path.join(work, ".claude", "skills"), dirs_exist_ok=True)
    for fn, content in (scene.get("setup") or {}).items():
        with open(os.path.join(work, fn), "w", encoding="utf-8") as f:
            f.write(content)
    home = os.path.join(base, "signpost-home")
    os.makedirs(home, exist_ok=True)
    if cond == "map":
        shutil.copy(os.path.join(HERE, "map.md"), os.path.join(home, "map.md"))
    config = os.path.join(root, "_claude", scene["name"], f"{cond}-{i}")
    os.makedirs(config, exist_ok=True)
    env = run_env(config, home, empty, key)
    turns, sid = [], None
    for n, prompt in enumerate(scene["turns"], 1):
        if STOP.is_set():
            raise RuntimeError("not run: an earlier turn hit a login or billing error")
        t = one_turn(prompt, work, env, sid, plugin=cond != "bare")
        sid = t["session"]
        with open(os.path.join(base, f"turn{n}.jsonl"), "w", encoding="utf-8") as f:
            f.write(t.pop("raw"))
        turns.append(t)
        if t["error"]:  # the next turns would build on a failed one
            break
    result = result_of(scene, cond, i, turns, work, manual)
    with open(os.path.join(base, "result.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    return result


def status(r):
    return "ERROR" if r.get("error") else "PASS" if r["pass"] else "FAIL"


def rate(results, scene, cond):
    """Passes and judged runs; runs with a run error are not judged."""
    rs = [r for r in results if r["scene"] == scene and r["cond"] == cond and not r.get("error")]
    return (sum(r["pass"] for r in rs), len(rs))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--runs", type=int, default=3, help="runs per scene for nomap and bare")
    ap.add_argument("--map-runs", type=int, default=1, help="runs per scene with the example map")
    ap.add_argument("--conds", nargs="+", choices=("nomap", "map", "bare"), default=["nomap", "map", "bare"])
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--rejudge", metavar="DIR", help="judge the saved runs in DIR again; no new runs, no cost")
    ap.add_argument("--out", default=os.path.join(tempfile.gettempdir(), "signpost-scenes",
                                                   time.strftime("%Y-%m-%d-%H%M")))
    ap.add_argument("--key-file", default=KEY_FILE, help="the API key, if ANTHROPIC_API_KEY is not set")
    ap.add_argument("--sdk-turn", action="store_true", help=argparse.SUPPRESS)  # inside the SDK process
    a = ap.parse_args()
    if a.sdk_turn:
        return sdk_turn()
    with open(os.path.join(HERE, "scenes.jsonl"), encoding="utf-8") as f:
        scenes = [json.loads(l) for l in f if l.strip()]
    if a.only:
        scenes = [s for s in scenes if s["name"] in a.only]
    manual = skills()
    for s in scenes:  # a scene that expects a skill the examples lack can never pass
        wanted = {n for e in s["expect"] if isinstance(e, list) for n in e} | set(s.get("must_not_start") or [])
        if wanted - set(manual) - BUILT_IN or len(s["expect"]) != len(s["turns"]):
            raise SystemExit(f"scene {s['name']}: unknown skills {sorted(wanted - set(manual) - BUILT_IN)} "
                             "or expect/turns mismatch")
    if a.rejudge:
        return report(a, scenes, rejudged(a, scenes, manual), os.path.realpath(a.rejudge))
    key, source = api_key(a.key_file)
    check_key(key)
    print(f"API key from {source}", flush=True)
    root = sealed_root()
    empty = os.path.join(root, "_noconfig")
    os.makedirs(empty)
    probe = os.path.join(root, "_claude", "_probe")
    os.makedirs(probe)
    try:
        check_sdk(run_env(probe, empty, empty, key), root)
    except SystemExit:
        shutil.rmtree(root, ignore_errors=True)
        raise
    print(f"running in {root}", flush=True)
    jobs = [(s, c, i) for s in scenes for c in a.conds
            for i in range(1, (a.map_runs if c == "map" else a.runs) + 1)]
    results = []
    with cf.ThreadPoolExecutor(a.jobs) as pool:
        futs = {pool.submit(run_scene, s, c, i, root, manual, empty, key): (s["name"], c, i) for s, c, i in jobs}
        for fu in cf.as_completed(futs):
            try:
                r = fu.result()
            except Exception as exc:  # report and go on
                r = {"scene": futs[fu][0], "cond": futs[fu][1], "run": futs[fu][2], "pass": False,
                     "why": [repr(exc)], "error": type(exc).__name__, "cost": 0}
            results.append(r)
            print(f"{status(r)} {r['scene']:<19} {r['cond']:<5} #{r['run']} "
                  + "; ".join(r["why"] + [f"(note: {x})" for x in r.get("notes", [])]), flush=True)
    report(a, scenes, results, root)


def rejudged(a, scenes, manual):
    results = []
    for s in scenes:
        for c in a.conds:
            for i in range(1, (a.map_runs if c == "map" else a.runs) + 1):
                try:
                    r = rejudge(s, c, i, a.rejudge, manual)
                except OSError:
                    continue  # this run is not in DIR
                with open(os.path.join(a.rejudge, s["name"], f"{c}-{i}", "result.json"), "w", encoding="utf-8") as f:
                    json.dump(r, f, ensure_ascii=False, indent=1)
                results.append(r)
                print(f"{status(r)} {r['scene']:<19} {r['cond']:<5} #{r['run']} "
                      + "; ".join(r["why"] + [f"(note: {x})" for x in r["notes"]]), flush=True)
    return results


def report(a, scenes, results, root):
    results.sort(key=lambda r: (r["scene"], r["cond"], r["run"]))
    with open(os.path.join(root, "results.json"), "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=1)
    lines = ["scene               " + "  ".join(f"{c:<6}" for c in a.conds) + ("  vs bare" if "bare" in a.conds else "")]
    for s in scenes:
        cells = [f"{p}/{n}" if n else "-" for p, n in (rate(results, s["name"], c) for c in a.conds)]
        diff = ""
        if "bare" in a.conds:
            bp, bn = rate(results, s["name"], "bare")
            others = [rate(results, s["name"], c) for c in a.conds if c != "bare"]
            gains = [p / n - bp / bn for p, n in others if n and bn]
            diff = "  " + ("same" if all(abs(g) < 1e-9 for g in gains) else
                           " ".join(f"{g:+.2f}" for g in gains))
        lines.append(f"{s['name']:<19} " + "  ".join(f"{c:<6}" for c in cells) + diff)
    for c in a.conds:
        rs = [r for r in results if r["cond"] == c and not r.get("error")]
        errors = sum(1 for r in results if r["cond"] == c and r.get("error"))
        lines.append(f"{c}: {sum(r['pass'] for r in rs)}/{len(rs)}" + (f" ({errors} not judged: run error)" if errors else ""))
    lines.append(f"cost ${sum(r.get('cost', 0) for r in results):.2f} · {a.rejudge or a.out}")
    with open(os.path.join(root, "summary.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    if not a.rejudge:
        if os.path.realpath(a.out) != root:
            shutil.copytree(root, a.out, dirs_exist_ok=True, ignore=shutil.ignore_patterns("_claude"))
        shutil.rmtree(os.path.join(root, "_claude"), ignore_errors=True)  # caches of account and machine
    print("\n" + "\n".join(lines))


if __name__ == "__main__":
    main()
