"""Tests for scripts/health.py: the self-check against changes in Claude Code.

Run: python3 -m pytest tests  (or: uvx pytest tests)
The hook runs as Claude Code runs it, in a throwaway home; nothing here reads or writes the real
~/.signpost or ~/.claude. The transcript lines and plugin registry are made up but have the real shape.
"""
import json
import os
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(ROOT, "scripts", "hook.py")
HEALTH = os.path.join(ROOT, "scripts", "health.py")


def answer(usage=True, text=True, version="2.1.353"):
    message = {"model": "m", "content": [{"type": "text", "text": "Done."}] if text else
               [{"type": "tool_use", "id": "t", "name": "Read", "input": {}}]}
    if usage:
        message["usage"] = {"input_tokens": 2, "cache_read_input_tokens": 1000, "cache_creation_input_tokens": 10}
    return {"type": "assistant", "isSidechain": False, "version": version, "message": message}


class World:
    def __init__(self, tmp):
        self.tmp = tmp
        self.home = os.path.join(tmp, "signpost")
        self.account = os.path.join(tmp, "account")
        self.project = os.path.join(tmp, "project")
        for d in (self.home, self.project, os.path.join(self.account, "projects", "p1")):
            os.makedirs(d)
        self.transcript = os.path.join(self.account, "projects", "p1", "s1.jsonl")
        self.write([answer()])
        self.env = {k: v for k, v in os.environ.items()
                    if not k.startswith(("CLAUDE", "SIGNPOST", "AI_AGENT")) and k not in ("LC_ALL", "LC_MESSAGES", "LANG")}
        self.env.update(SIGNPOST_HOME=self.home, CLAUDE_CONFIG_DIR=self.account, HOME=tmp, USERPROFILE=tmp,
                        CLAUDE_PID="4242", CLAUDE_CODE_ENTRYPOINT="cli", AI_AGENT="claude-code_2-1-353_agent")

    def write(self, entries):
        with open(self.transcript, "w", encoding="utf-8") as f:
            f.write("".join(json.dumps(e) + "\n" for e in entries))

    def run(self, script, data=None, **env):
        e = {k: v for k, v in {**self.env, **env}.items() if v is not None}
        r = subprocess.run([sys.executable, "-I", script], input=json.dumps(data) if data is not None else "",
                           capture_output=True, text=True, encoding="utf-8", env=e, cwd=self.project, timeout=60)
        assert r.stderr == "", r.stderr
        return r

    def hook(self, data, **env):
        r = self.run(HOOK, data, **env)
        assert r.returncode == 0
        return json.loads(r.stdout) if r.stdout.strip() else None

    def start(self, source="startup", **env):
        data = {"hook_event_name": "SessionStart", "session_id": "s1", "transcript_path": self.transcript}
        if source is not None:
            data["source"] = source
        return self.hook(data, **env)

    def prompt(self, text="please refactor the parser", **more):
        data = {"hook_event_name": "UserPromptSubmit", "session_id": "s1", "transcript_path": self.transcript,
                "prompt": text}
        data.update(more)
        return self.hook(data)

    def asked(self, response):
        return self.hook({"hook_event_name": "PostToolUse", "session_id": "s1", "transcript_path": self.transcript,
                          "tool_name": "AskUserQuestion", "tool_input": {"questions": []}, "tool_response": response})

    def state(self):
        with open(os.path.join(self.home, "health.json"), encoding="utf-8") as f:
            return json.load(f)


@pytest.fixture
def w(tmp_path):
    return World(str(tmp_path))


def told(out, check):
    note = (out or {}).get("systemMessage", "")
    return check in note and "/signpost doctor" in note and note.count("🪧 signpost") == 1


def test_all_well_says_nothing_about_health(w):
    assert "changed something" not in w.start()["systemMessage"]
    assert "systemMessage" not in w.prompt()
    assert w.asked({"questions": [], "answers": {"q": "a"}, "annotations": {}}) is None
    state = w.state()
    assert state["broken"] == {} and state["newest"] == "2.1.353" and state["due"] is True  # waits for answers
    w.write([answer() for _ in range(20)])
    w.start()
    assert w.state()["due"] is False


def test_missing_source_is_told_once_and_heals(w):
    out = w.start(source=None)
    assert told(out, "hook.session_start")
    assert "Claude Code 2.1.353 changed something" in out["systemMessage"]
    assert "changed something" not in (w.start(source=None) or {}).get("systemMessage", "")
    w.start()
    assert w.state()["broken"] == {}


def test_note_comes_first_at_startup(w):
    note = w.start(CLAUDE_PID=None)["systemMessage"]
    assert note.startswith("🪧 signpost: Claude Code 2.1.353 changed something")  # first, so a cut never drops it


def test_missing_claude_pid_counts_only_in_the_terminal(w):
    w.start(CLAUDE_PID=None, CLAUDE_CODE_ENTRYPOINT="claude-desktop")
    assert w.state()["broken"] == {}
    assert told(w.start(CLAUDE_PID=None), "env.claude_pid")


def test_answers_without_usage(w):
    w.write([answer(usage=False) for _ in range(3)])
    assert told(w.prompt(), "transcript.usage")
    w.write([answer()])
    w.prompt()
    assert "transcript.usage" not in w.state()["broken"]


def test_fresh_chat_and_tool_runs_give_no_verdict(w):
    w.write([])
    w.prompt()
    w.write([answer(text=False) for _ in range(40)])
    w.prompt()
    assert w.state()["broken"] == {}


def test_ask_result_without_answers(w):
    assert w.asked("The user doesn't want to proceed with this tool use.") is None  # a refusal: no verdict
    assert w.state()["broken"] == {}
    assert told(w.asked({"questions": [], "picked": "a"}), "hook.ask_answers")
    assert w.asked({"questions": [], "answers": {"q": "a"}}) is None
    assert w.asked('User has answered your questions: "q"="a".') is None
    assert w.asked("Error: InputValidationError: bad") is None
    assert w.state()["broken"] == {}


def test_typed_command_still_gets_the_note(w):
    w.write([answer(usage=False) for _ in range(3)])
    out = w.prompt("/signpost all")
    assert told(out, "transcript.usage") and "hookSpecificOutput" not in out


def test_registry(w):
    cache = os.path.join(w.account, "plugins", "cache", "signpost", "signpost", "9.9.9")
    os.makedirs(cache)
    registry = os.path.join(w.account, "plugins", "installed_plugins.json")
    with open(registry, "w") as f:
        json.dump({"version": 2, "plugins": {"signpost@signpost": [{"scope": "user", "installPath": cache}]}}, f)
    assert "changed something" not in w.start(CLAUDE_PLUGIN_ROOT=cache)["systemMessage"]
    with open(registry, "w") as f:
        json.dump({"version": 3, "installed": []}, f)
    assert told(w.start(CLAUDE_PLUGIN_ROOT=cache), "registry.plugins")
    os.remove(registry)
    w.start(CLAUDE_PLUGIN_ROOT=os.path.join(w.tmp, "clone"))  # a clone: no verdict, nothing heals or breaks
    assert "registry.plugins" in w.state()["broken"]
    newer = os.path.join(w.account, "plugins", "cache", "signpost", "signpost", "9.9.10")
    with open(registry, "w") as f:  # updated while this window still runs the old version folder
        json.dump({"version": 2, "plugins": {"signpost@signpost": [{"scope": "user", "installPath": newer}]}}, f)
    w.start(CLAUDE_PLUGIN_ROOT=cache)
    assert "registry.plugins" not in w.state()["broken"]


def test_the_active_checks_wait_for_answers_of_the_new_version(w):
    w.write([answer() for _ in range(20)])
    w.start()
    w.env["AI_AGENT"] = "claude-code_2-2-0_agent"
    w.start()
    assert w.state()["due"] is True and w.state()["broken"] == {}  # only answers of 2.1.353 so far
    w.write([answer() for _ in range(20)] + [answer(text=False, version="2.2.0") for _ in range(25)])
    out = w.start()
    assert told(out, "transcript.text") and "Claude Code 2.2.0" in out["systemMessage"]
    assert w.state()["due"] is False and w.state()["broken"]["transcript.text"]["since"] == "2.2.0"


def test_an_old_window_does_not_heal_what_a_new_version_broke(w):
    w.env["AI_AGENT"] = "claude-code_2-2-0_agent"
    assert told(w.asked({"questions": [], "picked": "a"}), "hook.ask_answers")
    for _ in range(4):
        w.env["AI_AGENT"] = "claude-code_2-1-353_agent"
        assert w.asked({"questions": [], "answers": {"q": "a"}}) is None
        w.env["AI_AGENT"] = "claude-code_2-2-0_agent"
        assert w.asked({"questions": [], "picked": "a"}) is None
    assert w.state()["broken"]["hook.ask_answers"]["since"] == "2.2.0"


def test_several_windows_at_once_tell_it_once(w):
    env = {k: v for k, v in w.env.items() if v is not None}
    data = json.dumps({"hook_event_name": "SessionStart", "session_id": "s1"})  # no source
    procs = [subprocess.Popen([sys.executable, "-I", HOOK], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, env=env, cwd=w.project) for _ in range(8)]
    outs = [p.communicate(data.encode(), timeout=60) for p in procs]
    assert all(err == b"" for _, err in outs)
    assert sum(b"hook.session_start" in out for out, _ in outs) == 1


def test_version_from_the_transcript_without_ai_agent(w):
    w.write([answer(usage=False, version="2.3.1") for _ in range(3)])
    w.env.pop("AI_AGENT")
    assert told(w.prompt(), "transcript.usage")
    assert w.state()["newest"] == "2.3.1"


def test_headless_runs_stay_out(w):
    w.start(source=None, CLAUDE_CODE_ENTRYPOINT="sdk-cli")
    assert not os.path.exists(os.path.join(w.home, "health.json"))


def test_broken_state_file_is_replaced(w):
    with open(os.path.join(w.home, "health.json"), "w") as f:
        f.write("[1, 2")
    w.start()
    assert w.state()["broken"] == {}


def test_doctor(w):
    fake = os.path.join(w.tmp, "bin")
    os.makedirs(fake)
    r = w.run(HEALTH, CLAUDECODE="1", PATH=fake)  # no claude on PATH: agents.list not seen
    assert r.returncode == 0, r.stdout
    assert "Claude Code 2.1.353, signpost tested with" in r.stdout
    for check in ("hook.session_start", "hook.prompt", "hook.ask_answers", "env.claude_pid", "transcript.usage",
                  "transcript.text", "registry.plugins", "agents.list"):
        assert check in r.stdout
    w.write([answer(usage=False) for _ in range(3)])
    r = w.run(HEALTH, CLAUDECODE="1", CLAUDE_PID=None, CLAUDE_CODE_ENTRYPOINT="claude-desktop", PATH=fake)
    assert any(line.startswith("not checked here") and "env.claude_pid" in line for line in r.stdout.splitlines())
    r = w.run(HEALTH, CLAUDECODE="1", CLAUDE_PID=None, PATH=fake)
    assert r.returncode == 1
    lines = r.stdout.splitlines()
    assert any(line.startswith("BROKEN since 2.1.353") and "transcript.usage" in line for line in lines)
    assert any(line.startswith("BROKEN") and "env.claude_pid" in line for line in lines)


@pytest.mark.skipif(os.name == "nt", reason="a shell script stands in for claude")
def test_agents_list_that_stops_being_json(w):
    fake = os.path.join(w.tmp, "bin")
    os.makedirs(fake)
    claude = os.path.join(fake, "claude")
    with open(claude, "w") as f:
        f.write("#!/bin/sh\necho 'unknown command agents'\n")
    os.chmod(claude, 0o755)
    r = w.run(HEALTH, CLAUDECODE="1", PATH=fake + os.pathsep + os.path.dirname(shutil.which("sh") or "/bin/sh"))
    assert r.returncode == 1 and any(line.startswith("BROKEN") and "agents.list" in line
                                     for line in r.stdout.splitlines())


def test_doctor_survives_a_hand_edited_state(w):
    with open(os.path.join(w.home, "health.json"), "w") as f:
        json.dump({"newest": 5, "broken": {"x": "y"}, "ok": [], "seen": {"SessionStart": {"abc": "n"}}}, f)
    assert w.run(HEALTH, PATH=os.path.join(w.tmp, "nothing")).returncode in (0, 1)


def test_badge_shows_the_plugin_version():
    with open(os.path.join(ROOT, ".claude-plugin", "plugin.json"), encoding="utf-8") as f:
        version = json.load(f)["version"]
    with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as f:
        assert f"badge/version-{version}-" in f.read()


def test_tested_version_matches_the_readme():
    with open(HEALTH, encoding="utf-8") as f:
        tested = next(line.split('"')[1] for line in f if line.startswith("TESTED = "))
    with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as f:
        assert f"Claude Code {tested}" in f.read()
