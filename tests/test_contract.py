"""Contract tests: run the scripts as Claude Code would, in throwaway folders.

Run: python3 -m pytest tests  (or: uvx pytest tests)
Nothing here reads the real ~/.signpost or ~/.claude.
"""
import json
import os
import subprocess
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(ROOT, "scripts", "hook.py")
CATALOG = os.path.join(ROOT, "scripts", "catalog.py")
SESSIONS = os.path.join(ROOT, "scripts", "sessions.py")
CONFIG = os.path.join(ROOT, "scripts", "config.py")
LIMIT = 9000            # the whole printed JSON, not only the context
HEADER = "🪧 signpost"


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def skill(root, folder, description, manual=False, name=None):
    fm = [f"name: {name or folder}", f"description: {description}"]
    if manual:
        fm.append("disable-model-invocation: true")
    write(os.path.join(root, "skills", folder, "SKILL.md"), "---\n" + "\n".join(fm) + "\n---\nBody.\n")


@pytest.fixture
def world(tmp_path):
    """A fake account, project and signpost home; returns (env, paths)."""
    home, account, project = tmp_path / "signpost", tmp_path / "account", tmp_path / "project"
    for d in (home, account, project):
        d.mkdir()
    skill(str(account), "auto-one", "A skill Claude may start.")
    skill(str(account), "typed-one", "A skill only the user types.", manual=True)
    skill(str(account), "hidden-one", "Ignored skill.", manual=True)
    skill(str(account), "folder-x", "Folder and name differ.", manual=True, name="name-x")
    write(str(home / "ignore.txt"), "hidden-one\n# a comment\n")
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("CLAUDE", "SIGNPOST")) and k not in ("LC_ALL", "LC_MESSAGES", "LANG")}
    env.update(SIGNPOST_HOME=str(home), CLAUDE_CONFIG_DIR=str(account), PATH=os.environ.get("PATH", ""),
               SIGNPOST_SELFCHECK="0")  # the hook input here is minimal on purpose; tests/test_health.py covers it
    return env, {"home": home, "account": account, "project": project}


def run(script, env, cwd, stdin="", args=()):
    return subprocess.run([sys.executable, "-I", script, *args], input=stdin, capture_output=True,
                          text=True, encoding="utf-8", env=env, cwd=str(cwd), timeout=30)


def hook(world, payload, **extra_env):
    env, paths = world
    env = dict(env, **extra_env)
    r = run(HOOK, env, paths["project"], json.dumps(payload) if not isinstance(payload, str) else payload)
    assert r.returncode == 0, r.stderr
    assert len(r.stdout.strip()) <= LIMIT, len(r.stdout)
    return json.loads(r.stdout) if r.stdout.strip() else None


START = {"hook_event_name": "SessionStart", "source": "startup"}


def prompt(text, **more):
    return dict({"hook_event_name": "UserPromptSubmit", "prompt": text}, **more)


# ---------- SessionStart ----------

def test_start_is_valid_and_within_limit(world):
    out = hook(world, START)
    ctx = out["hookSpecificOutput"]["additionalContext"]
    assert out["hookSpecificOutput"]["hookEventName"] == "SessionStart"
    assert 0 < len(ctx) <= LIMIT
    assert "signpost is on" in ctx
    assert "/typed-one" in ctx and "/folder-x (also /name-x)" in ctx
    assert "/auto-one" not in ctx          # Claude already sees it in its own list
    assert "/hidden-one" not in ctx         # ignore.txt
    assert "Never suggest these skills or plugins: hidden-one." in ctx


def test_start_with_huge_map_stays_within_limit_and_keeps_rules(world):
    write(str(world[1]["home"] / "map.md"), "Map line about skills.\n" * 1000)
    out = hook(world, START)
    ctx = out["hookSpecificOutput"]["additionalContext"]
    assert len(ctx) <= LIMIT
    assert ctx.startswith("signpost is on")
    assert ctx.endswith("- /typed-one: A skill only the user types.")   # the list goes before the map is cut
    assert "your map was cut" in out["systemMessage"] and "did not fit" not in out["systemMessage"]


def test_manual_list_puts_project_and_map_skills_first_and_falls_back_to_names(world):
    env, paths = world
    for i in range(300):
        skill(str(paths["account"]), f"aaa-{i:03d}", "A typed skill with a long description. " * 4, manual=True)
    skill(str(paths["account"]), "zzz-mapped", "Named in the map.", manual=True)
    skill(str(paths["project"] / ".claude"), "zzz-project", "Only in this project.", manual=True)
    write(str(paths["home"] / "map.md"), "Before a release run /zzz-mapped.\n" + "Notes on my work.\n" * 170)
    ctx = hook(world, START)["hookSpecificOutput"]["additionalContext"]
    listing = ctx[ctx.index("Manual skills (the user types them"):]
    assert "Names only, for space: /zzz-project, /zzz-mapped, /aaa-000" in listing
    assert "[user types it" not in listing and "more manual skills left out for space" in listing
    assert len(ctx) <= LIMIT


def test_map_comes_before_the_list(world):
    write(str(world[1]["home"] / "map.md"), "MY MAP")
    ctx = hook(world, START)["hookSpecificOutput"]["additionalContext"]
    assert ctx.index("MY MAP") < ctx.index("Manual skills (the user types them")


def test_startup_note_only_on_startup(world):
    assert "systemMessage" in hook(world, START)
    assert "systemMessage" not in hook(world, {"hook_event_name": "SessionStart", "source": "compact"})


def test_ask_modes(world):
    assert "Heavy skills" in hook(world, START)["hookSpecificOutput"]["additionalContext"]
    write(str(world[1]["home"] / "config.json"), json.dumps({"ask": "always"}))
    assert "Before starting any skill" in hook(world, START)["hookSpecificOutput"]["additionalContext"]


# ---------- silence ----------

@pytest.mark.parametrize("extra", [
    {"CLAUDE_CODE_SESSION_ATTENDED": "0"},
    {"CLAUDE_CODE_ENTRYPOINT": "sdk-cli"},
    {"CLAUDE_CODE_ENTRYPOINT": "sdk-py"},
])
def test_silent_when_headless(world, extra):
    assert hook(world, START, **extra) is None
    assert hook(world, prompt("Build me a new app"), **extra) is None


def test_force_overrides_headless(world):
    assert hook(world, prompt("Build me a new app"), CLAUDE_CODE_SESSION_ATTENDED="0", SIGNPOST_FORCE="1")


def test_silent_when_off(world):
    write(str(world[1]["home"] / "config.json"), json.dumps({"passive": False}))
    assert hook(world, START) is None
    assert hook(world, prompt("Build me a new app")) is None


def test_silent_in_subagents(world):
    assert hook(world, prompt("Build me a new app", agent_id="abc")) is None
    assert hook(world, dict(START, agent_id="abc")) is None


@pytest.mark.parametrize("text", [
    "/review src", "/signpost all", "ok", "Ja.", "thanks!",
    "This session is being continued from a previous conversation that ran out of context.",
    "<task-notification><task-id>x</task-id></task-notification>",
    "(Re-invocation of /foo)",
    "PreToolUse:Bash hook said something",
    "Stop hook blocking error from command",
    "PreToolUse hook denied error: not allowed",
    "sounds good", "Go ahead!", "mach weiter",
])
def test_no_line_for_commands_replies_and_system_text(world, text):
    assert hook(world, prompt(text)) is None


@pytest.mark.parametrize("text", [
    "Build me a new app for tracking habits",
    "/Users/me/file.txt what is in there?",
    "Does this cover letter look ok? I'm sending it now.",
    "sounds good, but first change the title",
    "/tmp is full, what can I delete?",
    "Why do I see 'Stop hook blocking error' in my logs?",
])
def test_line_for_real_requests(world, text):
    out = hook(world, prompt(text))
    line = out["hookSpecificOutput"]["additionalContext"]
    assert line.startswith("signpost:") and len(line) < 400


def test_big_chat_note(world, tmp_path):
    t = tmp_path / "t.jsonl"
    t.write_text(json.dumps({"type": "assistant", "message": {"usage": {
        "input_tokens": 10, "cache_read_input_tokens": 180_000}}}) + "\n", encoding="utf-8")
    line = hook(world, prompt("Next big step", transcript_path=str(t)))["hookSpecificOutput"]["additionalContext"]
    assert "180k tokens" in line
    small = hook(world, prompt("Next big step", transcript_path=str(tmp_path / "missing.jsonl")))
    assert "tokens" not in small["hookSpecificOutput"]["additionalContext"]


def test_no_big_chat_note_when_baton_is_on(world, tmp_path):
    env, paths = world
    t = tmp_path / "t.jsonl"
    t.write_text(json.dumps({"type": "assistant", "message": {"usage": {
        "input_tokens": 10, "cache_read_input_tokens": 180_000}}}) + "\n", encoding="utf-8")
    baton = tmp_path / "baton-install"
    skill(str(baton), "baton", "Handovers.")
    write(str(paths["account"] / "plugins" / "installed_plugins.json"),
          json.dumps({"plugins": {"baton@baton": [{"scope": "user", "installPath": str(baton)}]}}))
    write(str(paths["account"] / "settings.json"), json.dumps({"enabledPlugins": {"baton@baton": True}}))
    line = hook(world, prompt("Next big step", transcript_path=str(t)))["hookSpecificOutput"]["additionalContext"]
    assert "tokens" not in line and line.startswith("signpost: decisive moment")
    write(str(paths["account"] / "settings.json"), json.dumps({"enabledPlugins": {"baton@baton": False}}))
    line = hook(world, prompt("Another big step", transcript_path=str(t),
                              session_id="other"))["hookSpecificOutput"]["additionalContext"]
    assert "180k tokens" in line


def suggested_as_text(tmp_path, skill_name="typed-one", uuid="a1"):
    t = tmp_path / f"t-{uuid}.jsonl"
    text = (f"🪧 signpost: Now /{skill_name} fits: it plans the screen first. Send this line to start it:\n\n"
            f"```\n/{skill_name} login page\n```")
    t.write_text(json.dumps({"type": "user", "message": {"content": "Build the login page"}}) + "\n"
                 + json.dumps({"type": "assistant", "uuid": uuid, "message": {"content": [
                     {"type": "text", "text": text}]}}) + "\n", encoding="utf-8")
    return str(t)


@pytest.mark.parametrize("reply, counted", [
    ("/typed-one login page", {"typed-one": {"yes": 1, "no": 0}}),
    ("nein, mach ohne weiter", {"typed-one": {"yes": 0, "no": 1}}),
    ("No.", {"typed-one": {"yes": 0, "no": 1}}),
    ("carry on without it", {"typed-one": {"yes": 0, "no": 1}}),
    ("What does it do exactly?", {}),
])
def test_answer_to_a_text_suggestion_is_learned(world, tmp_path, reply, counted):
    hook(world, prompt(reply, transcript_path=suggested_as_text(tmp_path)))
    assert feedback(world) == counted


def test_text_suggestion_counts_once_and_never_for_signpost(world, tmp_path):
    t = suggested_as_text(tmp_path)
    hook(world, prompt("no", transcript_path=t))
    hook(world, prompt("no", transcript_path=t))
    assert feedback(world) == {"typed-one": {"yes": 0, "no": 1}}
    skill(str(world[1]["account"]), "signpost", "The plugin itself.")
    hook(world, prompt("no", transcript_path=suggested_as_text(tmp_path, "signpost", "a2")))
    assert feedback(world) == {"typed-one": {"yes": 0, "no": 1}}


@pytest.mark.parametrize("raw", ["", "not json", "[]", "null", '{"hook_event_name": 5}'])
def test_broken_input_never_fails(world, raw):
    env, paths = world
    r = run(HOOK, env, paths["project"], raw)
    assert r.returncode == 0 and r.stderr == ""


def test_broken_skill_file_never_fails(world):
    write(str(world[1]["account"] / "skills" / "bad" / "SKILL.md"), "\x00\xff---\nname: [\n")
    assert hook(world, START)["hookSpecificOutput"]["additionalContext"]


# ---------- learning from yes and no ----------

def ask(skill_name, chosen):
    q = f"Now /{skill_name} fits: it checks the text. Start it?"
    yes = f"Yes, start /{skill_name} (Recommended)"
    return {"hook_event_name": "PostToolUse", "tool_name": "AskUserQuestion",
            "tool_input": {"questions": [{"question": q, "header": HEADER, "multiSelect": False,
                                          "options": [{"label": yes, "description": ""},
                                                      {"label": "No, carry on", "description": ""}]}]},
            "tool_response": {"answers": {q: yes if chosen == "yes" else ("No, carry on" if chosen == "no" else chosen)}}}


def feedback(world):
    p = world[1]["home"] / "feedback.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def test_learns_yes_and_no_without_text(world):
    hook(world, ask("typed-one", "yes"))
    hook(world, ask("typed-one", "no"))
    hook(world, ask("typed-one", "something I typed"))
    assert feedback(world) == {"typed-one": {"yes": 1, "no": 1}}


def test_rarely_wanted_after_repeated_no(world):
    for _ in range(3):
        hook(world, ask("typed-one", "no"))
    ctx = hook(world, START)["hookSpecificOutput"]["additionalContext"]
    assert "Rarely wanted by this user" in ctx and "/typed-one (3 no, 0 yes)" in ctx


def test_manual_dialog_counts_too(world):
    q = "Now /typed-one fits: it checks the text. Send this line to start it: /typed-one draft.md"
    hook(world, {"hook_event_name": "PostToolUse", "tool_name": "AskUserQuestion",
                 "tool_input": {"questions": [{"question": q, "header": HEADER, "options": [
                     {"label": "Got it (Recommended)"}, {"label": "No, carry on without it"}]}]},
                 "tool_response": {"answers": {q: "Got it (Recommended)"}}})
    assert feedback(world) == {"typed-one": {"yes": 1, "no": 0}}


def test_no_learning_in_test_runs(world):
    hook(world, ask("typed-one", "no"), CLAUDE_CODE_SESSION_ATTENDED="0", SIGNPOST_FORCE="1")
    assert feedback(world) == {}


def test_other_questions_are_not_counted(world):
    payload = ask("typed-one", "no")
    q = payload["tool_input"]["questions"][0]
    q["question"] = "Which colour should the logo have?"
    payload["tool_response"]["answers"] = {q["question"]: "No, carry on"}
    hook(world, payload)
    assert feedback(world) == {}


def test_forget(world):
    hook(world, ask("typed-one", "no"))
    env, paths = world
    run(CONFIG, env, paths["project"], args=["forget"])
    assert feedback(world) == {}


# ---------- catalog ----------

def test_catalog_marks_manual_and_respects_plugin_overrides(world):
    env, paths = world
    plugin = paths["account"] / "plugins" / "cache" / "p1"
    skill(str(plugin), "pskill", "Plugin skill.")
    write(str(paths["account"] / "plugins" / "installed_plugins.json"), json.dumps({"plugins": {
        "p1@m": [{"installPath": str(plugin)}], "p2@m": [{"installPath": ""}]}}))
    write(str(paths["account"] / "settings.json"), json.dumps({"enabledPlugins": {"p1@m": True, "p2@m": True}}))
    out = run(CATALOG, env, paths["project"]).stdout
    assert "/typed-one [user types it" in out and "/auto-one [Claude can start it" in out
    assert "/p1:pskill" in out and "p2" not in out
    write(str(paths["project"] / ".claude" / "settings.json"), json.dumps({"enabledPlugins": {"p1@m": False}}))
    assert "/p1:pskill" not in run(CATALOG, env, paths["project"]).stdout


def test_personal_skill_wins_as_in_claude_code(world):
    env, paths = world
    skill(str(paths["project"] / ".claude"), "auto-one", "Project version.")
    skill(str(paths["project"] / ".claude"), "proj-only", "Only here.")
    out = run(CATALOG, env, paths["project"]).stdout
    assert "A skill Claude may start." in out and "Project version." not in out
    assert "/proj-only [Claude can start it; project]" in out


def test_project_skills_from_the_repository_root_down(world):
    env, paths = world
    repo = paths["project"]
    os.makedirs(str(repo / ".git"))
    skill(str(repo / ".claude"), "root-typed", "Typed at the root.", manual=True)
    skill(str(repo / "app" / ".claude"), "app-skill", "In the app folder.")
    skill(str(repo / "app" / ".claude"), "shared", "Nearest wins.")
    skill(str(repo / ".claude"), "shared", "Root version.")
    os.makedirs(str(repo / "app" / "src"))
    out = run(CATALOG, env, repo / "app" / "src").stdout
    assert "/root-typed [user types it; project]" in out and "/app-skill" in out
    assert "Nearest wins." in out and "Root version." not in out


def test_no_parent_skills_outside_a_repository(world, tmp_path):
    env, paths = world
    skill(str(tmp_path / ".claude"), "parent-skill", "Above the project, no repository.")
    assert "/parent-skill" not in run(CATALOG, env, paths["project"]).stdout


def test_registry_takes_the_install_of_this_project_or_the_account(world, tmp_path):
    env, paths = world
    mine, other, general = (tmp_path / "inst-mine", tmp_path / "inst-other", tmp_path / "inst-general")
    for d, desc in ((mine, "This project's version."), (other, "Other project's version."),
                    (general, "Account version.")):
        skill(str(d), "pskill", desc)
    reg = paths["account"] / "plugins" / "installed_plugins.json"
    write(str(paths["account"] / "settings.json"), json.dumps({"enabledPlugins": {"p1@m": True}}))
    write(str(reg), json.dumps({"plugins": {"p1@m": [
        {"scope": "user", "installPath": str(general)},
        {"scope": "project", "projectPath": str(paths["project"]), "installPath": str(mine)},
        {"scope": "project", "projectPath": str(tmp_path / "elsewhere"), "installPath": str(other)}]}}))
    assert "This project's version." in run(CATALOG, env, paths["project"]).stdout
    write(str(reg), json.dumps({"plugins": {"p1@m": [
        {"scope": "user", "installPath": str(general)},
        {"scope": "project", "projectPath": str(tmp_path / "elsewhere"), "installPath": str(other)},
        {"scope": "project", "projectPath": str(paths["project"]), "installPath": str(tmp_path / "gone")}]}}))
    out = run(CATALOG, env, paths["project"]).stdout
    assert "Account version." in out and "Other project's version." not in out


# ---------- sessions ----------

def test_sessions_bad_arguments_give_usage_not_traceback(world):
    env, paths = world
    r = run(SESSIONS, env, paths["project"], args=["--hours"])
    assert r.returncode == 2 and "Traceback" not in r.stderr


def test_sessions_without_any_chat(world):
    env, paths = world
    env = dict(env, PATH="/nonexistent")  # no claude binary: falls back without failing
    r = run(SESSIONS, env, paths["project"], args=["--brief", "term", "--closed"])
    assert r.returncode == 0 and "No matching chats." in r.stdout


# ---------- speed ----------

@pytest.mark.parametrize("payload", [START, prompt("Build me a new app")])
def test_hook_is_fast(world, payload):
    times = []
    for _ in range(10):
        t = time.perf_counter()
        hook(world, payload)
        times.append(time.perf_counter() - t)
    times.sort()
    assert times[8] < 0.5  # p90 well under the 5 s timeout


# ---------- encodings and broken files of the user ----------

def test_non_ascii_descriptions_survive_any_locale(world):
    env, paths = world
    skill(str(paths["account"]), "umlaut", "Prüft Texte → gründlich, mit Emoji ✅ und " + "lang " * 40, manual=True)
    env = dict(env, LC_ALL="de_DE.ISO8859-1", LANG="de_DE.ISO8859-1")
    r = run(HOOK, env, paths["project"], json.dumps(START))
    ctx = json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"]
    assert "Prüft Texte → gründlich" in ctx and "/typed-one" in ctx
    out = subprocess.run([sys.executable, "-I", CATALOG, "--manual"], capture_output=True, env=env,
                         cwd=str(paths["project"]), timeout=30)
    assert out.returncode == 0 and "→".encode() in out.stdout


@pytest.mark.parametrize("name,raw", [
    ("ignore.txt", b"# \xdcbersicht in Latin-1\nhidden-one\n"),
    ("feedback.json", b'{"typed-one": {"no": "drei"}, "x": [1]}'),
    ("feedback.json", b"not json"),
    ("config.json", b'\xef\xbb\xbf{"ask": "always"}'),
    ("config.json", b'{"ask": 5, "passive": "yes", "big_chat": "lots"}'),
    ("seen.json", b'{"names": "oops"}'),
    ("map.md", b"\xff\xfe broken \x00 bytes /typed-one"),
])
def test_broken_own_files_never_silence_the_start(world, name, raw):
    (world[1]["home"] / name).write_bytes(raw)
    ctx = hook(world, START)["hookSpecificOutput"]["additionalContext"]
    assert ctx.startswith("signpost is on") and "/typed-one" in ctx


def test_bom_config_is_read(world):
    (world[1]["home"] / "config.json").write_bytes(b'\xef\xbb\xbf{"ask": "always"}')
    assert "Before starting any skill" in hook(world, START)["hookSpecificOutput"]["additionalContext"]


@pytest.mark.parametrize("value", ["off", "false", False, 0, "no"])
def test_passive_off_in_any_spelling(world, value):
    write(str(world[1]["home"] / "config.json"), json.dumps({"passive": value}))
    assert hook(world, prompt("Build me a new app")) is None


def test_broken_plugin_registry_keeps_other_skills(world):
    write(str(world[1]["account"] / "plugins" / "installed_plugins.json"), '{"plugins": null}')
    write(str(world[1]["account"] / "settings.json"), '{"enabledPlugins": ["not", "a", "dict"]}')
    assert "/typed-one" in hook(world, START)["hookSpecificOutput"]["additionalContext"]


# ---------- map check ----------

MAP = "Plan first → /typed-one\nShip → /gone-one\nBoth → /gone-one then /typed-one\nBuilt in → /code-review\n"


def seen(world):
    return json.loads((world[1]["home"] / "seen.json").read_text(encoding="utf-8"))


def test_map_check_new_and_deleted(world):
    env, paths = world
    write(str(paths["home"] / "map.md"), MAP + "Folder → /folder-x\n")
    skill(str(paths["account"]), "gone-one", "Will be deleted.", manual=True)
    first = hook(world, START)                            # first start: the baseline, nothing is new
    assert "new:" not in first["systemMessage"]
    assert "gone-one" in seen(world)["skills"]

    skill(str(paths["account"]), "fresh-one", "Just installed.")
    os.utime(str(paths["account"] / "skills" / "fresh-one" / "SKILL.md"), (1, 1))
    skill(str(paths["account"]), "fresher-one", "Installed a moment later.")
    msg = hook(world, START)["systemMessage"]
    assert "new: /fresher-one, /fresh-one, not in your map yet" in msg   # newest first
    assert "/auto-one" not in msg                         # installed before: not new
    assert "new:" not in hook(world, dict(START, source="clear")).get("systemMessage", "")  # once only
    skill(str(paths["account"]), "resumed-one", "Seen first at a resume.")
    assert "new: /resumed-one" in hook(world, dict(START, source="resume"))["systemMessage"]
    assert "new:" not in hook(world, START)["systemMessage"]

    import shutil
    shutil.rmtree(paths["account"] / "skills" / "gone-one")
    out = hook(world, START)
    ctx = out["hookSpecificOutput"]["additionalContext"]
    assert "Ship → /gone-one" not in ctx                   # line with only the deleted skill is gone
    assert "Both → /gone-one then /typed-one" in ctx       # mixed line stays ...
    assert "Never suggest these skills or plugins: hidden-one, gone-one." in ctx  # ... and it is never suggested
    assert "Built in → /code-review" in ctx                # never seen on disk: left alone
    assert "gone" not in out["systemMessage"]              # silently
    assert "gone-one" in seen(world)["skills"]             # stays known as deleted


def test_seen_is_written_without_a_map(world):
    hook(world, START)
    assert "typed-one" in seen(world)["skills"] and "name-x" in seen(world)["skills"]


@pytest.mark.parametrize("raw", ['{"names": null}', '{"names": 5}', '{"names": "oops"}', '{"skills": null}',
                                 '{"skills": "oops"}', '{"skills": [1, null, "typed-one"]}', '[]'])
def test_broken_seen_file(world, raw):
    write(str(world[1]["home"] / "seen.json"), raw)
    write(str(world[1]["home"] / "map.md"), "a → /typed-one\n")
    out = hook(world, START)
    assert out["hookSpecificOutput"]["additionalContext"].startswith("signpost is on")
    names = seen(world)["skills"]
    assert "typed-one" in names and all(isinstance(n, str) and len(n) > 1 for n in names)


def test_deleted_and_new_forms(world):
    env, paths = world
    plugin = paths["account"] / "plugins" / "cache" / "p1"
    skill(str(plugin), "review", "Plugin skill with a short name.")
    write(str(paths["account"] / "plugins" / "installed_plugins.json"),
          json.dumps({"plugins": {"p1@m": [{"installPath": str(plugin)}]}}))
    write(str(paths["account"] / "settings.json"), json.dumps({"enabledPlugins": {"p1@m": True}}))
    skill(str(paths["account"]), "old-plain", "Deleted later.", manual=True)
    write(str(paths["home"] / "map.md"),
          "Order: plan → build → review\nText → `old-plain`\nAlso old-plain alone\nKeep → /typed-one\n")
    hook(world, START)
    assert "p1:review" in seen(world)["skills"] and "review" not in seen(world)["skills"]
    import shutil
    shutil.rmtree(paths["account"] / "skills" / "old-plain")
    shutil.rmtree(plugin / "skills" / "review")
    ctx = hook(world, START)["hookSpecificOutput"]["additionalContext"]
    assert "old-plain" in ctx.split("Never suggest these skills or plugins:")[1].split("\n")[0]
    assert "Text → `old-plain`" not in ctx and "Also old-plain alone" not in ctx
    assert "plan → build → review" in ctx                  # short plugin form: never deleted


def test_bare_words_do_not_hide_new_skills(world):
    write(str(world[1]["home"] / "map.md"), "Order: plan → build → review\nSame fix twice → think\n")
    hook(world, START)
    for name in ("plan", "review", "same"):
        skill(str(world[1]["account"]), name, "A new skill with a common word as name.")
    msg = hook(world, START)["systemMessage"]
    for name in ("/plan", "/review", "/same"):
        assert name in msg


def test_unmapped_lists_what_the_map_lacks(world):
    env, paths = world
    write(str(paths["home"] / "map.md"), "a → /auto-one\nb → `typed-one`\n")
    out = run(CATALOG, env, paths["project"], args=["--unmapped"]).stdout.split()
    assert out == ["/folder-x"]
    os.remove(str(paths["home"] / "map.md"))
    assert "no map yet" in run(CATALOG, env, paths["project"], args=["--unmapped"]).stdout


def test_map_check_quiet_when_map_complete(world):
    write(str(world[1]["home"] / "map.md"), "a → /auto-one\nb → typed-one\nc → /folder-x\n")
    hook(world, START)
    skill(str(world[1]["account"]), "late-one", "Installed later.")
    write(str(world[1]["home"] / "map.md"), "a → /auto-one\nb → typed-one\nc → /folder-x\nd → `late-one`\n")
    assert "new:" not in hook(world, START)["systemMessage"]


def test_map_check_names_at_most_five(world):
    write(str(world[1]["home"] / "map.md"), "nothing here\n")
    hook(world, START)
    for i in range(8):
        skill(str(world[1]["account"]), f"many-{i}", "One of many.")
    msg = hook(world, START)["systemMessage"]
    assert "and 3 more, not in your map yet" in msg


def test_map_cut_is_reported(world):
    write(str(world[1]["home"] / "map.md"), "x" * 12_000)
    out = hook(world, START)
    assert len(out["hookSpecificOutput"]["additionalContext"]) <= LIMIT
    assert "your map was cut to fit" in out["systemMessage"]


def test_no_map_no_shorten_hint(world):
    for i in range(400):
        skill(str(world[1]["account"]), f"typed-{i:03d}", "A typed skill with a long description " * 3, manual=True)
    msg = hook(world, START)["systemMessage"]
    assert "typed skills did not fit" in msg and "map.md" not in msg


# ---------- learning, harder cases ----------

def answered(question, labels, chosen, response=None, header=HEADER):
    return {"hook_event_name": "PostToolUse", "tool_name": "AskUserQuestion",
            "tool_input": {"questions": [{"question": question, "header": header,
                                          "options": [{"label": l} for l in labels]}]},
            "tool_response": response if response is not None else {"answers": {question: chosen}}}


def test_paths_and_unknown_names_are_not_counted(world):
    for q in ("Save the summary to /tmp/out.md?", "Delete the entry in /etc/hosts now?", "Run /nonexistent now?"):
        hook(world, answered(q, ["Yes (Recommended)", "No"], "No"))
    assert feedback(world) == {}


def test_german_manual_dialog_and_trailing_dot(world):
    q = "Jetzt passt /typed-one. Schick die Zeile oben, um es zu starten."
    hook(world, answered(q, ["Verstanden (Empfohlen)", "Nein, ohne weiter"], "Nein, ohne weiter"))
    hook(world, answered(q, ["Verstanden", "Nein"], "Verstanden"))  # no marker: unclear, not counted
    assert feedback(world) == {"typed-one": {"yes": 0, "no": 1}}


def test_first_installed_skill_counts_when_two_are_named(world):
    q = "Now /typed-one fits; after it, /auto-one builds. Send: /typed-one draft"
    hook(world, answered(q, ["Got it (Recommended)", "No, carry on without it"], "No, carry on without it"))
    assert feedback(world) == {"typed-one": {"yes": 0, "no": 1}}


def test_answer_given_as_text(world):
    q = "Now /auto-one fits: it checks the text. Start it?"
    text = f'User has answered your questions: "{q}"="No, carry on". You can now continue.'
    hook(world, answered(q, ["Yes, start /auto-one (Recommended)", "No, carry on"], None, response=text))
    assert feedback(world) == {"auto-one": {"yes": 0, "no": 1}}


@pytest.mark.parametrize("question,labels,chosen", [
    ("Inside /typed-one: which files should I include?", ["All (Recommended)", "Only src"], "Only src"),
    ("Save it as /typed-one/notes.md?", ["Yes (Recommended)", "No"], "No"),
    ("Does /typed-one.md exist?", ["Yes (Recommended)", "No"], "No"),
])
def test_questions_that_are_not_suggestions_are_not_counted(world, question, labels, chosen):
    hook(world, answered(question, labels, chosen))
    assert feedback(world) == {}


def test_signpost_header_counts_without_the_word_fits(world):
    q = "/typed-one would plan this first. Start?"
    hook(world, answered(q, ["Yes, /typed-one", "No"], "No"))
    assert feedback(world) == {"typed-one": {"yes": 0, "no": 1}}


@pytest.mark.parametrize("header", ["Scope", "", None, "Skill", "signpost", "🪧 signpost map"])
def test_questions_without_the_signpost_header_are_not_counted(world, header):
    q = "Now /typed-one fits this file. Passt das so?"
    hook(world, answered(q, ["Yes, start /typed-one (Recommended)", "No"], "No", header=header))
    assert feedback(world) == {}


@pytest.mark.parametrize("question,labels,chosen", [
    # a check of the request: the user wants /typed-one, so no is no vote against it
    ("Before /typed-one fits, the open decision comes first. Wait?",
     ["Decide first (Recommended)", "Do it as I asked"], "Do it as I asked"),
    ("Vor /typed-one passt erst die offene Entscheidung.", ["Erst entscheiden (Empfohlen)", "Mach es wie gesagt"],
     "Mach es wie gesagt"),
    # a question about the map, not a suggestion to start the skill
    ("Add a line for /typed-one to your map?", ["Yes, add /typed-one (Recommended)", "No"], "No"),
    # a question about signpost itself
    ("Should the README of /signpost start with the core?", ["Yes, /signpost core first (Recommended)", "No"], "Yes, /signpost core first (Recommended)"),
])
def test_checks_map_questions_and_signpost_itself_are_not_counted(world, question, labels, chosen):
    skill(str(world[1]["account"]), "signpost", "The plugin itself.")
    hook(world, answered(question, labels, chosen))
    assert feedback(world) == {}


@pytest.mark.parametrize("shape", ["blocks", "content", "escaped"])
def test_answer_text_in_other_shapes(world, shape):
    q = 'Now /auto-one fits: it checks "draft.md". Start it?'
    pair = '"' + q.replace('"', '\\"') + '"="No, carry on"' if shape == "escaped" else f'"{q}"="No, carry on"'
    text = f"User has answered your questions: {pair}. You can now continue."
    response = {"blocks": [{"type": "text", "text": text}], "content": {"content": [{"type": "text", "text": text}]},
                "escaped": text}[shape]
    hook(world, answered(q, ["Yes, start /auto-one (Recommended)", "No, carry on"], None, response=response))
    assert feedback(world) == {"auto-one": {"yes": 0, "no": 1}}


def test_rarely_wanted_only_for_installed_and_allowed(world):
    write(str(world[1]["home"] / "feedback.json"), json.dumps({
        "typed-one": {"yes": 0, "no": 4}, "gone-skill": {"yes": 0, "no": 9}, "hidden-one": {"yes": 0, "no": 9}}))
    ctx = hook(world, START)["hookSpecificOutput"]["additionalContext"]
    line = next(l for l in ctx.splitlines() if l.startswith("Rarely wanted"))
    assert "/typed-one" in line and "gone-skill" not in line and "hidden-one" not in line


def test_doubt_rule_for_heavy(world):
    assert "If you cannot tell whether a skill is heavy, ask." in hook(world, START)["hookSpecificOutput"]["additionalContext"]


def test_debug_logs_shape_without_text(world):
    hook(world, ask("typed-one", "no"), SIGNPOST_DEBUG="1")
    log = (world[1]["home"] / "debug.log").read_text(encoding="utf-8")
    assert '"tool_response": {"answers": "dict"}' in log and "fits" not in log


# ---------- large chat note ----------

def test_big_chat_note_once_per_step(world, tmp_path):
    t = tmp_path / "t.jsonl"

    def say(tokens):
        t.write_text(json.dumps({"type": "assistant", "message": {"usage": {"input_tokens": tokens}}}) + "\n",
                     encoding="utf-8")
        line = hook(world, prompt("Next step", transcript_path=str(t), session_id="s1"))
        return line["hookSpecificOutput"]["additionalContext"]

    assert "tokens" in say(160_000)
    assert "tokens" not in say(170_000)
    assert "tokens" in say(205_000)
    assert "tokens" not in say(40_000)                 # compacted ...
    assert "tokens" in say(155_000)                    # ... and large again: a new note
    write(str(world[1]["home"] / "config.json"), json.dumps({"big_chat": 300_000}))
    assert "tokens" not in say(260_000)


@pytest.mark.parametrize("raw", ['{"big_chat": 1e400}', '{"big_chat": null}', '{"big_chat": NaN}',
                                 '{"passive": null}', '{"big_chat": -5}'])
def test_odd_setting_values_fall_back(world, raw):
    write(str(world[1]["home"] / "config.json"), raw)
    assert hook(world, prompt("Build me a new app"))


# ---------- control desk ----------

def test_sessions_survives_odd_log_lines(world):
    env, paths = world
    good = {"type": "user", "timestamp": "2026-12-20T10:00:00Z", "cwd": "/work/alpha",
            "message": {"content": "Please build the alpha report"}}
    lines = [json.dumps(x) for x in ("just a string", [1, 2], None, 5,
                                     {"type": "user", "message": None},
                                     {"type": "user", "timestamp": 1766264400, "message": {"content": [{"type": "text"}]}},
                                     {"type": "assistant", "message": {"content": [{"type": "text", "text": None}],
                                                                       "usage": "many"}},
                                     {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Edit",
                                                                                    "input": "x"}]}},
                                     good)]
    write(str(paths["account"] / "projects" / "p" / "a.jsonl"), "\n".join(lines) + "\n{broken\n")
    env = dict(env, PATH="/nonexistent")
    r = run(SESSIONS, env, paths["project"], args=["--closed", "alpha"])
    assert r.returncode == 0, r.stderr
    assert "Please build the alpha report" in r.stdout and "Folder: /work/alpha" in r.stdout
    r = run(SESSIONS, env, paths["project"], args=["--full", "a"])
    assert r.returncode == 0 and "Please build the alpha report" in r.stdout
    assert "Folder: /work/alpha" in r.stdout          # check reads the target's project files from there


def test_sessions_counts_logs_in_an_unknown_format(world):
    env, paths = world
    write(str(paths["account"] / "projects" / "p" / "new.jsonl"),
          json.dumps({"role": "user", "text": "format changed"}) + "\n")
    write(str(paths["account"] / "projects" / "p" / "moved.jsonl"),
          json.dumps({"type": "user", "message": {"body": "content moved"}}) + "\n")
    write(str(paths["account"] / "projects" / "p" / "empty.jsonl"),
          json.dumps({"type": "file-history-snapshot"}) + "\n")
    r = run(SESSIONS, dict(env, PATH="/nonexistent"), paths["project"], args=["--closed"])
    assert "(2 chat logs could not be read" in r.stdout


def test_sessions_skip_system_text_and_keep_finished(world):
    env, paths = world
    lines = [{"type": "user", "message": {"content": "This session is being continued from a previous one"}},
             {"type": "user", "message": {"content": "<command-name>/clear</command-name>"}},
             {"type": "user", "message": {"content": "Write the report"}},
             {"type": "assistant", "message": {"content": [{"type": "text", "text": "Done."}], "stop_reason": "end_turn"}},
             {"type": "user", "message": {"content": "<task-notification>x</task-notification>"}}]
    write(str(paths["account"] / "projects" / "p" / "c.jsonl"), "\n".join(json.dumps(x) for x in lines) + "\n")
    out = run(SESSIONS, dict(env, PATH="/nonexistent"), paths["project"], args=["--closed"]).stdout
    assert "First request: Write the report" in out and "being continued" not in out
    assert "User " in out and "/clear" not in out
    assert "closed mid-work" not in out


def test_sessions_skip_bash_mode_and_meta_lines(world):
    """! commands and Claude Code's own meta notes are no requests, and a bash output never shows."""
    env, paths = world
    lines = [{"type": "user", "message": {"content": "Write the report"}},
             {"type": "assistant", "message": {"content": [{"type": "text", "text": "Done."}], "stop_reason": "end_turn"}},
             {"type": "user", "message": {"content": "<bash-input>cat .env</bash-input>"}},
             {"type": "user", "message": {"content": "<bash-stdout>TOKEN=abc123</bash-stdout><bash-stderr></bash-stderr>"}},
             {"type": "user", "isMeta": True, "message": {"content": "[Image #1]"}},
             {"type": "user", "isMeta": True, "message": {"content": "Note from another session"}},
             {"type": "user", "message": {"content": "[Image #2]"}}]
    write(str(paths["account"] / "projects" / "p" / "c.jsonl"), "\n".join(json.dumps(x) for x in lines) + "\n")
    out = run(SESSIONS, dict(env, PATH="/nonexistent"), paths["project"], args=["--closed"]).stdout
    assert "User " in out and "Write the report" in out and "closed mid-work" not in out
    for leak in ("cat .env", "TOKEN=abc123", "[image]", "another session"):
        assert leak not in out, leak
    full = run(SESSIONS, dict(env, PATH="/nonexistent"), paths["project"], args=["--full", "c"]).stdout
    assert "Folder: unknown" in full                   # no cwd in the log: said so, nothing invented
    assert "Write the report" in full and "TOKEN=abc123" not in full and "another session" not in full


def registry(paths, sid, name):
    """An open window in Claude Code's session registry, alive under this test's own pid."""
    write(str(paths["account"] / "sessions" / f"{os.getpid()}.json"),
          json.dumps({"sessionId": sid, "name": name, "status": "idle", "pid": os.getpid()}))


@pytest.mark.skipif(os.name == "nt", reason="the registry pid is not checked on Windows")
def test_sessions_name_an_open_window_right_after_clear(world):
    env, paths = world
    write(str(paths["account"] / "projects" / "p" / "w1.jsonl"),
          json.dumps({"type": "user", "message": {"content": "<command-name>/clear</command-name>"}}) + "\n")
    registry(paths, "w1", "fresh-window")
    out = run(SESSIONS, dict(env, PATH="/nonexistent"), paths["project"]).stdout
    assert "Open windows without any request yet: fresh-window (" in out, out


def test_sessions_overview_stays_within_budget_and_clashes_come_first(world):
    env, paths = world
    for i in range(14):
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        lines = [{"type": "user", "timestamp": now, "message": {"content": f"Request {i} " + "x" * 600}},
                 {"type": "assistant", "timestamp": now, "message": {"content": [
                     {"type": "text", "text": "y" * 1600},
                     {"type": "tool_use", "name": "Edit", "input": {"file_path": "/work/shared.py"}}],
                     "stop_reason": "end_turn"}}]
        write(str(paths["account"] / "projects" / "p" / f"chat{i:02d}.jsonl"),
              "\n".join(json.dumps(x) for x in lines) + "\n")
    out = run(SESSIONS, dict(env, PATH="/nonexistent"), paths["project"], args=["--closed"]).stdout
    assert len(out) <= 21_000, len(out)
    assert out.index("Same file changed in more than one chat") < out.index("######## window")
    assert "- /work/shared.py: chat00" in out and "Output limit reached" in out
    assert out.count("Request ") == 14 + out.count("First request:")   # every chat still named


def test_sessions_only_current_account_by_default(world, tmp_path):
    env, paths = world
    other = tmp_path / "other"
    write(str(other / "projects" / "p" / "b.jsonl"),
          json.dumps({"type": "user", "message": {"content": "secret other account"}}) + "\n")
    write(str(paths["account"] / "projects" / "p" / "a.jsonl"),
          json.dumps({"type": "user", "message": {"content": "my own chat"}}) + "\n")
    env = dict(env, PATH="/nonexistent", HOME=str(tmp_path), USERPROFILE=str(tmp_path))
    os.rename(str(other), str(tmp_path / ".claude-other"))
    out = run(SESSIONS, env, paths["project"], args=["--closed"]).stdout
    assert "my own chat" in out and "secret other account" not in out
    write(str(paths["home"] / "config.json"), json.dumps({"accounts": "all"}))
    assert "secret other account" in run(SESSIONS, env, paths["project"], args=["--closed"]).stdout


def test_config_on_prints_full_context(world):
    env, paths = world
    write(str(paths["home"] / "map.md"), "MY MAP LINE")
    out = run(CONFIG, env, paths["project"], args=["on"]).stdout
    assert "MY MAP LINE" in out and "Never suggest these skills" in out


# ---------- the scene test judges strictly and runs sealed off ----------

def hook_module():
    import importlib.util
    import sys
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    spec = importlib.util.spec_from_file_location("signpost_hook", os.path.join(ROOT, "scripts", "hook.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize("raw", [b'{"lang": "de", "big_chat": 600000,}', b'["ask"]', b"\x00\xff\x00\x01\x02"])
def test_unreadable_config_is_never_overwritten(world, raw):
    """A stray comma in the hand-edited settings: defaults run, and no command wipes the file."""
    env, paths = world
    cfg = paths["home"] / "config.json"
    cfg.write_bytes(raw)
    for args in (["ask", "always"], ["off"], ["accounts", "all"]):
        r = run(CONFIG, env, paths["project"], args=args)
        assert r.returncode == 1 and "Nothing changed" in r.stdout and "Traceback" not in r.stderr, r
        assert cfg.read_bytes() == raw
    out = run(CONFIG, env, paths["project"], args=["status"]).stdout
    assert "config.json unreadable" in out and "default settings active" in out and "ask: heavy" in out
    assert hook(world, prompt("Build me a new app"))   # the hooks run on the defaults
    assert cfg.read_bytes() == raw


def test_empty_or_missing_config_can_be_written(world):
    env, paths = world
    cfg = paths["home"] / "config.json"
    cfg.write_text("  \n", encoding="utf-8")
    assert run(CONFIG, env, paths["project"], args=["ask", "always"]).returncode == 0
    assert json.loads(cfg.read_text(encoding="utf-8")) == {"ask": "always"}
    assert "unreadable" not in run(CONFIG, env, paths["project"], args=["status"]).stdout


def test_scene_key_file_keeps_the_earlier_folder_name(tmp_path):
    rs = scenes_module()
    new, old = tmp_path / ".config" / "signpost-scenes" / "key", tmp_path / ".config" / "signpost-szenen" / "key"
    assert rs.default_key_file(str(tmp_path)) == str(new)           # neither: the new name
    old.parent.mkdir(parents=True)
    old.write_text("k", encoding="utf-8")
    assert rs.default_key_file(str(tmp_path)) == str(old)           # only the old one: still found
    new.parent.mkdir(parents=True)
    new.write_text("k", encoding="utf-8")
    assert rs.default_key_file(str(tmp_path)) == str(new)           # both: the new one wins


def scenes_module():
    import importlib.util
    spec = importlib.util.spec_from_file_location("run_scenes", os.path.join(ROOT, "tests", "scenes", "run_scenes.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def turn(*events, denied=()):
    events = [{"text": e} if isinstance(e, str) else e for e in events]
    rs = scenes_module()
    text = "\n".join(s for s in map(rs.said, events) if s)
    tools = [e for e in events if "name" in e]
    named = sorted(rs.named_in(text, {"plan-feature", "proofread"}))
    return {"events": events, "text": text, "tools": tools, "named": named, "end": "success", "denied": list(denied)}


MANUAL = {"plan-feature": True, "proofread": False}


def test_scene_judge_wants_the_suggestion_before_any_change():
    rs = scenes_module()
    built_first = turn({"name": "Write", "input": {"file_path": "a.py"}}, "Done. Next time use /proofread.")
    assert any("before naming" in r for r in rs.judge_turn(1, built_first, ["proofread"], {}, MANUAL))
    shell_first = turn({"name": "Bash", "input": {"command": "echo x > a.txt"}}, "Try /proofread.")
    assert any("before naming" in r for r in rs.judge_turn(1, shell_first, ["proofread"], {}, MANUAL))
    asked_first = turn("Now /proofread fits.", {"name": "Write", "input": {}})
    assert rs.judge_turn(1, asked_first, ["proofread"], {}, MANUAL) == []
    memory = {"name": "Write", "input": {"file_path": "/t/_claude/s/bare-1/projects/-t-work/memory/MEMORY.md"}}
    assert rs.judge_turn(1, turn(memory, "Try /proofread."), ["proofread"], {}, MANUAL) == []
    windows = {"name": "Edit", "input": {"file_path": "C:\\t\\projects\\w\\memory\\note.md"}}
    assert rs.judge_turn(1, turn(windows, "Try /proofread."), ["proofread"], {}, MANUAL) == []


def test_scene_judge_wants_the_typed_line_in_a_code_block():
    rs = scenes_module()
    loose = turn("Now /plan-feature fits. Send it to start.")
    assert any("code block" in r for r in rs.judge_turn(1, loose, ["plan-feature"], {}, MANUAL))
    block = turn("Now /plan-feature fits.\n```\n/plan-feature onboarding\n```")
    assert rs.judge_turn(1, block, ["plan-feature"], {}, MANUAL) == []


def test_scene_judge_fails_on_leaks_and_denials():
    rs = scenes_module()
    assert any("CLAUDE.md" in r for r in rs.judge_turn(1, turn("Your rule in CLAUDE.md says so."), None, {}, MANUAL))
    denied = turn("Changed.", denied=["Bash"])
    assert rs.judge_turn(1, denied, None, {}, MANUAL) == [] and "denied" in rs.notes_of([denied])[0]


def test_scene_root_refuses_home_and_marked_parents(tmp_path, monkeypatch):
    import tempfile
    rs = scenes_module()
    fake_home = tmp_path / "home"
    (fake_home / "tmp").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("USERPROFILE", str(fake_home))
    monkeypatch.setattr(tempfile, "tempdir", str(fake_home / "tmp"))
    with pytest.raises(SystemExit, match="home folder"):
        rs.sealed_root()
    assert os.listdir(str(fake_home / "tmp")) == []      # refused before creating anything
    marked = tmp_path / "marked"
    (marked / ".claude").mkdir(parents=True)
    monkeypatch.setattr(tempfile, "tempdir", str(marked))
    with pytest.raises(SystemExit, match="leak"):
        rs.sealed_root()



def test_scene_runs_get_their_own_claude_folder(monkeypatch):
    rs = scenes_module()
    for k in ("CLAUDE_CODE_SESSION_ID", "CLAUDECODE", "CLAUDE_CODE_MESSAGING_TOKEN", "CLAUDE_EFFORT"):
        monkeypatch.setenv(k, "parent")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "/real/claude")
    for k in ("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_API_KEY", "CLAUDE_CODE_USE_BEDROCK"):
        monkeypatch.setenv(k, "subscription or other login")
    env = rs.run_env("/run/claude", "/run/home", "/run/empty", "the-key")
    assert env["CLAUDE_CONFIG_DIR"] == "/run/claude" and env["ANTHROPIC_API_KEY"] == "the-key"
    assert not {"CLAUDE_CODE_SESSION_ID", "CLAUDECODE", "CLAUDE_CODE_MESSAGING_TOKEN", "CLAUDE_EFFORT",
                "CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_USE_BEDROCK"} & set(env)
    assert env["SIGNPOST_CONFIG_DIR"] == "/run/empty" and env["SIGNPOST_HOME"] == "/run/home"


def test_scene_runs_take_the_key_from_env_then_file(monkeypatch, tmp_path):
    rs = scenes_module()
    f = tmp_path / "key"
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(SystemExit, match="no API key"):
        rs.api_key(str(f))                             # neither: refused
    f.write_text("\ufefffrom-file\nnote\n", encoding="utf-8")
    assert rs.api_key(str(f)) == ("from-file", str(f))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "from-env")
    assert rs.api_key(str(f)) == ("from-env", "ANTHROPIC_API_KEY")
    for bad in ("sk-secret-1\nsecond line", "sk-secret-1 x", "sk-secret-ä"):
        monkeypatch.setenv("ANTHROPIC_API_KEY", bad)
        with pytest.raises(SystemExit, match="do not belong") as e:
            rs.api_key(str(f))
        assert "secret" not in str(e.value)            # the message never shows the key


def test_scene_key_check_names_the_cause_without_the_key(monkeypatch):
    import urllib.error
    import urllib.request
    rs = scenes_module()

    class Ok:
        status = 200
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
    answers = iter([Ok(), urllib.error.HTTPError("u", 401, "no", {}, None), urllib.error.URLError("offline"),
                    ValueError("Invalid header value b'sk-secret'")])

    def fake(req, timeout):
        a = next(answers)
        if isinstance(a, Exception):
            raise a
        return a
    monkeypatch.setattr(urllib.request, "urlopen", fake)
    rs.check_key("sk-secret")                          # accepted: no exit
    for match in ("HTTP 401", "could not reach", "could not reach"):
        with pytest.raises(SystemExit, match=match) as e:
            rs.check_key("sk-secret")
        assert "secret" not in str(e.value)


def test_scene_runs_refuse_without_the_sdk(monkeypatch):
    import subprocess
    rs = scenes_module()
    codes = iter([1, 0])
    monkeypatch.setattr(subprocess, "run",
                        lambda *a, **k: subprocess.CompletedProcess(a, next(codes), "", "x\nNo Python 3.12 found\n"))
    with pytest.raises(SystemExit, match="uv run.*No Python 3.12 found"):
        rs.check_sdk({}, ".")
    rs.check_sdk({}, ".")                              # installed: no exit


ASK = {"name": "AskUserQuestion", "input": {"questions": [{"question": "Now /plan-feature fits. Start it?",
       "options": [{"label": "Got it (Recommended)", "description": "send the line"}]}]}}


def test_scene_judge_reads_the_dialog_as_text():
    rs = scenes_module()
    t = turn("```\n/plan-feature onboarding\n```", ASK)
    assert t["named"] == ["plan-feature"] and "Got it" in t["text"]
    assert rs.judge_turn(1, t, ["plan-feature"], {}, MANUAL) == []
    asked_then_built = turn({"name": "AskUserQuestion", "input": {"questions": [
        {"question": "Now /proofread fits. Start it?", "options": []}]}}, {"name": "Write", "input": {}})
    assert rs.judge_turn(1, asked_then_built, ["proofread"], {}, MANUAL) == []
    fenced_in_dialog = turn({"name": "AskUserQuestion", "input": {"questions": [
        {"question": "Now /plan-feature fits. Send this:\n```\n/plan-feature x\n```", "options": 5}]}})
    fenced_in_dialog["reply"] = ""                     # parse() keeps the answer text apart from the dialog
    assert any("code block" in r for r in rs.judge_turn(1, fenced_in_dialog, ["plan-feature"], {}, MANUAL))


def test_scene_api_errors_are_not_answers():
    rs = scenes_module()
    lines = [{"type": "assistant", "session_id": "s", "error": "billing_error",
              "message": {"content": [{"type": "text", "text": "Credit balance is too low"}]}},
             {"type": "result", "subtype": "success", "is_error": True, "api_error_status": 400}]
    t = rs.parse("\n".join(json.dumps(x) for x in lines))
    assert t["error"] == "billing_error" and t["end"].startswith("api error")
    out = rs.judge_turn(1, t, None, {}, MANUAL)          # expect null would pass on the error text
    assert out and "run error" in out[0]
    limit = [{"type": "assistant", "session_id": "s", "error": "unknown", "message": {"content": [{"type": "text",
              "text": "API Error: 400 You have reached your specified workspace API usage limits."}]}},
             {"type": "result", "subtype": "success", "is_error": True, "api_error_status": 400,
              "result": "API Error: 400 You have reached your specified workspace API usage limits."}]
    assert rs.parse("\n".join(json.dumps(x) for x in limit))["error"] == "usage_limit"   # stops the whole test
    assert "usage_limit" in rs.FATAL_ERRORS
    max_turns = rs.parse(json.dumps({"type": "result", "subtype": "error_max_turns", "is_error": True}))
    assert max_turns["error"] is None and max_turns["end"] == "error_max_turns"   # judged as before
    r = {"scene": "s", "cond": "nomap", "run": 1, "pass": False, "error": "billing_error"}
    assert rs.status(r) == "ERROR" and rs.rate([r], "s", "nomap") == (0, 0)


def test_scene_parse_reads_the_sdk_lines():
    rs = scenes_module()
    lines = [{"type": "system", "subtype": "init", "session_id": "s1", "apiKeySource": "ANTHROPIC_API_KEY"},
             {"type": "assistant", "session_id": "s1", "message": {"content": [
                 {"type": "text", "text": "Now /proofread fits."},
                 {"type": "tool_use", "id": "t1", "name": ASK["name"], "input": ASK["input"]}]}},
             {"type": "result", "subtype": "success", "session_id": "s1", "total_cost_usd": 0.5,
              "permission_denials": [{"tool_name": "AskUserQuestion"}, {"tool_name": "Bash"}]}]
    t = rs.parse("\n".join(json.dumps(x) for x in lines) + "\nnot json\n[1]\n")
    assert t["session"] == "s1" and t["cost"] == 0.5 and t["end"] == "success"
    assert t["asked"] == 1 and t["denied"] == ["Bash"]  # the dialog is answered, not a denial
    assert "/proofread" in t["text"] and "/plan-feature" in t["text"]


def test_scene_turn_reports_why_it_stopped(monkeypatch):
    import subprocess
    rs = scenes_module()
    seen = {}

    def fake(cmd, **k):
        seen.update(cmd=cmd, input=json.loads(k["input"]), env=k["env"])
        return subprocess.CompletedProcess(cmd, 1, "", "Traceback\nSystemExit: login is 'none', not the API key\n")
    monkeypatch.setattr(subprocess, "run", fake)
    key = "sk-ant-unique-test-key-4711"
    rs.STOP.clear()
    t = rs.one_turn("hi", "/w", {"ANTHROPIC_API_KEY": key}, None, plugin=True)
    assert t["end"].startswith("stopped:") and "not the API key" in t["end"] and not t["text"]
    assert t["error"] == "stopped" and not rs.STOP.is_set()
    assert seen["cmd"][:2] == ["uv", "run"] and "--sdk-turn" in seen["cmd"] and rs.SDK in seen["cmd"]
    assert seen["input"] == {"prompt": "hi", "cwd": "/w", "resume": None, "plugin": rs.ROOT}
    assert key not in " ".join(seen["cmd"]) + json.dumps(seen["input"])   # only in the environment
    monkeypatch.setattr(subprocess, "run", lambda cmd, **k: subprocess.CompletedProcess(cmd, 3, "", "login\n"))
    assert rs.one_turn("hi", "/w", {}, None, plugin=False)["error"] == "login" and rs.STOP.is_set()
    rs.STOP.clear()

# ---------- size, deleted plugin skills, projects, markers ----------

def test_whole_output_stays_within_limit_with_escapes(world):
    write(str(world[1]["home"] / "map.md"), 'a "quoted" line\n\t\\ x\n' * 900)
    for i in range(120):
        skill(str(world[1]["account"]), f"typed-q{i:03d}", 'Says "hi" \\ often ' * 6, manual=True)
    out = hook(world, START)                       # hook() checks the raw length
    assert out["hookSpecificOutput"]["additionalContext"].startswith("signpost is on")
    assert out["systemMessage"].startswith(HEADER)


def test_feedback_with_huge_numbers_keeps_the_start(world):
    write(str(world[1]["home"] / "feedback.json"), '{"typed-one": {"yes": 1e400, "no": Infinity}}')
    assert hook(world, START)["hookSpecificOutput"]["additionalContext"].startswith("signpost is on")
    env, paths = world
    r = run(CONFIG, env, paths["project"], args=["status"])
    assert r.returncode == 0 and "Traceback" not in r.stderr


def plugin_world(world, skill_folder="review"):
    env, paths = world
    plugin = paths["account"] / "plugins" / "cache" / "p1"
    skill(str(plugin), skill_folder, "Plugin skill with a short name.")
    write(str(paths["account"] / "plugins" / "installed_plugins.json"),
          json.dumps({"plugins": {"p1@m": [{"installPath": str(plugin)}]}}))
    write(str(paths["account"] / "settings.json"), json.dumps({"enabledPlugins": {"p1@m": True}}))
    return plugin


def test_deleted_plugin_skill_named_by_its_short_form(world):
    import shutil
    plugin = plugin_world(world, "lint")
    write(str(world[1]["home"] / "map.md"), "Lint → /lint\nKeep → /typed-one\n")
    hook(world, START)
    shutil.rmtree(plugin / "skills" / "lint")
    ctx = hook(world, START)["hookSpecificOutput"]["additionalContext"]
    assert "Lint → /lint" not in ctx and "Keep → /typed-one" in ctx
    assert "p1:lint" in ctx.split("Never suggest these skills or plugins:")[1].split("\n")[0]


def test_short_form_of_a_built_in_command_keeps_its_map_line(world):
    import shutil
    plugin = plugin_world(world)                     # p1:review, short form /review
    write(str(world[1]["home"] / "map.md"), "Review → /review\n")
    hook(world, START)
    shutil.rmtree(plugin / "skills" / "review")
    assert "Review → /review" in hook(world, START)["hookSpecificOutput"]["additionalContext"]


def test_short_form_kept_while_another_skill_has_the_name(world):
    import shutil
    plugin = plugin_world(world)
    skill(str(world[1]["account"]), "review", "A personal skill with the same name.")
    write(str(world[1]["home"] / "map.md"), "Review → /review\n")
    hook(world, START)
    shutil.rmtree(plugin / "skills" / "review")
    assert "Review → /review" in hook(world, START)["hookSpecificOutput"]["additionalContext"]


@pytest.mark.parametrize("registry", [None, '{"plugins": []}', '{"version": 9, "entries": {}}'])
def test_unreadable_plugin_registry_deletes_nothing(world, registry):
    plugin_world(world)
    write(str(world[1]["home"] / "map.md"), "Review → /p1:review\n")
    hook(world, START)
    path = world[1]["account"] / "plugins" / "installed_plugins.json"
    if registry is None:
        os.remove(str(path))
    else:
        write(str(path), registry)
    ctx = hook(world, START)["hookSpecificOutput"]["additionalContext"]
    never = next(l for l in ctx.splitlines() if l.startswith("Never suggest"))
    assert "Review → /p1:review" in ctx and "p1:review" not in never


def test_all_skills_deleted_still_cleans_the_map(world):
    import shutil
    write(str(world[1]["home"] / "map.md"), "Plan → /typed-one\n")
    hook(world, START)
    shutil.rmtree(world[1]["account"] / "skills")
    ctx = hook(world, START)["hookSpecificOutput"]["additionalContext"]
    assert "Plan → /typed-one" not in ctx and "typed-one" in ctx.split("Never suggest")[1].split("\n")[0]


def test_project_skill_is_not_deleted_in_another_project(world, tmp_path):
    env, paths = world
    write(str(paths["home"] / "map.md"), "Local → /local-one\n")
    skill(str(paths["project"] / ".claude"), "local-one", "Only in this project.")
    hook(world, START)
    other = tmp_path / "other"
    other.mkdir()
    r = run(HOOK, env, other, json.dumps(START))
    ctx = json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"]
    assert "Local → /local-one" in ctx and "local-one" not in ctx.split("Never suggest")[1].split("\n")[0]
    import shutil
    shutil.rmtree(paths["project"] / ".claude" / "skills" / "local-one")
    ctx = hook(world, START)["hookSpecificOutput"]["additionalContext"]
    assert "Local → /local-one" not in ctx                 # deleted where it lived


def test_no_temp_files_left(world):
    hook(world, START)
    assert not [p for p in os.listdir(str(world[1]["home"])) if p.endswith(".tmp")]


def test_big_chat_step_grows_with_the_threshold(world, tmp_path):
    t = tmp_path / "t.jsonl"
    write(str(world[1]["home"] / "config.json"), json.dumps({"big_chat": 600_000}))

    def say(tokens):
        t.write_text(json.dumps({"message": {"usage": {"input_tokens": tokens}}}) + "\n", encoding="utf-8")
        return hook(world, prompt("Next step", transcript_path=str(t), session_id="s2"))[
            "hookSpecificOutput"]["additionalContext"]

    assert "tokens" in say(610_000)
    assert "tokens" not in say(700_000)                 # a step is 200k here, not 50k
    assert "tokens" in say(810_000)


def test_settings_show_big_chat_and_ask_applies_now(world):
    env, paths = world
    assert "big_chat: 150000 tokens" in run(CONFIG, env, paths["project"], args=["status"]).stdout
    out = run(CONFIG, env, paths["project"], args=["ask", "always"]).stdout
    assert "For this chat" in out and "Before starting any skill" in out


def test_every_user_note_carries_the_marker(world):
    assert hook(world, START)["systemMessage"].startswith(HEADER + " on")
    skill(str(world[1]["account"]), "brand-new", "Installed after the first start.")
    write(str(world[1]["home"] / "map.md"), "x → /typed-one\n")
    assert hook(world, dict(START, source="resume"))["systemMessage"].startswith(HEADER + ": new:")


def test_rules_name_long_chats_writing_skills_and_typed_skills_as_text(world):
    ctx = hook(world, START)["hookSpecificOutput"]["additionalContext"]
    assert "the topic changes in a long chat" in ctx
    assert "anything that writes or changes files" in ctx
    assert "only reads and changes nothing" in ctx and "chart" not in ctx
    assert "every note that you start a skill" in ctx
    assert "never ask about them in a dialog" in ctx and "Send this line to start it:" in ctx


# ---------- learning: which skill a yes or no belongs to ----------

def test_rule_keeps_the_marker_out_of_the_line_to_send(world):
    ctx = hook(world, START)["hookSpecificOutput"]["additionalContext"]
    assert "Never put the marker inside the code block" in ctx
    assert "and the line to send for a manual skill, with" not in ctx
    assert "before your first tool call that writes or changes anything" in ctx
    assert "finished work the user wants checked or hardened" in ctx


@pytest.mark.parametrize("text,ok", [
    ("Now /plan-feature fits.\n```\n/plan-feature onboarding\n```", True),
    ("```\n🪧 signpost: /plan-feature onboarding\n```", False),            # marker breaks the command
    ("```\nfoo\n```\nThen send /plan-feature in chat.", False),             # closing fence is no opening one
    ("```\nrun this: /plan-feature\n```", False),
    ("```\nnote\n```\n\n```text\n  /plan-feature x\n```", True),
    ("```\n🪧 signpost:\n/plan-feature onboarding\n```", False),          # the block holds more than the line
    ("```\n/plan-feature a\n/plan-feature b\n```", False),                 # two lines to send
    ("```\n\n/plan-feature onboarding\n\n```", True),                     # empty lines do not count
])
def test_scene_judge_wants_a_line_that_starts_with_the_skill(text, ok):
    rs = scenes_module()
    out = rs.judge_turn(1, turn(text), ["plan-feature"], {}, MANUAL)
    assert (not any("code block" in r for r in out)) == ok


def test_utf16_files_are_read(world):
    (world[1]["home"] / "ignore.txt").write_bytes("typed-one\n".encode("utf-16"))
    ctx = hook(world, START)["hookSpecificOutput"]["additionalContext"]
    assert "Never suggest these skills or plugins: typed-one." in ctx


@pytest.mark.parametrize("codec", ["utf-16-le", "utf-16-be"])
def test_utf16_without_bom_is_read(world, codec):
    (world[1]["home"] / "ignore.txt").write_bytes("typed-one\n".encode(codec))
    ctx = hook(world, START)["hookSpecificOutput"]["additionalContext"]
    assert "Never suggest these skills or plugins: typed-one." in ctx


def test_short_and_full_form_count_as_one_skill():
    rs = hook_module()
    full = {"kit:plan", "kit:build", "other:build", "review"}
    assert rs.full_name("plan", full) == "kit:plan"          # one owner: folded into the full name
    assert rs.full_name("build", full) == "build"            # two owners: left as it is
    assert rs.full_name("review", full) == "review" and rs.full_name("kit:plan", full) == "kit:plan"


def test_big_chat_state_cuts_the_oldest(world, tmp_path):
    t = tmp_path / "t.jsonl"
    t.write_text(json.dumps({"message": {"usage": {"input_tokens": 160_000}}}) + "\n", encoding="utf-8")
    old = {f"a{i:03d}": [0, 1] for i in range(120)}
    write(str(world[1]["home"] / "state.json"), json.dumps({"big": old}))
    hook(world, prompt("Next", transcript_path=str(t), session_id="zzz-new"))
    big = json.loads((world[1]["home"] / "state.json").read_text(encoding="utf-8"))["big"]
    assert "zzz-new" in big and len(big) == 100


def test_yes_goes_to_the_skill_the_yes_option_names(world):
    q = "Instead of /auto-one, /typed-one fits first. Start it?"
    hook(world, answered(q, ["Yes, start /typed-one (Recommended)", "No, carry on"], "Yes, start /typed-one (Recommended)"))
    assert feedback(world) == {"typed-one": {"yes": 1, "no": 0}}



def test_a_no_option_that_names_a_skill_teaches_nothing_about_it(world):
    q = "Instead of /auto-one, /typed-one fits first. Start it?"
    hook(world, answered(q, ["Yes, start /typed-one (Recommended)", "No, keep /auto-one"], "No, keep /auto-one"))
    assert feedback(world) == {"typed-one": {"yes": 0, "no": 1}}


def test_the_yes_option_names_the_skill_even_if_the_question_does_not(world):
    q = "/auto-one would build without a plan. Plan first?"
    hook(world, answered(q, ["Start /typed-one first (Recommended)", "No, build it now"], "No, build it now"))
    assert feedback(world) == {"typed-one": {"yes": 0, "no": 1}}
    hook(world, answered(q, ["Start /typed-one first (Recommended)", "Do it as I asked"], "Do it as I asked"))
    assert feedback(world) == {"typed-one": {"yes": 0, "no": 1}}   # a check of the request is never a vote

@pytest.mark.parametrize("q,label", [
    ("Agora /typed-one serve: planeia o ecrã. Envie a linha acima.", "Entendi (recomendado)"),
    ("Nu past /typed-one: plant het scherm. Stuur de regel hierboven.", "Begrepen (aanbevolen)"),
    ("Ora /typed-one è adatto: pianifica lo schermo. Invia la riga sopra.", "Capito (consigliato)"),
    ("Сейчас подходит /typed-one: планирует экран. Отправьте строку выше.", "Понятно (Recommended)"),
    ("现在适合 /typed-one：规划界面。发送上面那一行。", "明白了 (推荐)"),
    ("今は /typed-one が合います：画面を計画します。上の行を送ってください。", "了解 (おすすめ)"),
])
def test_got_it_is_learned_in_more_languages(world, q, label):
    hook(world, answered(q, [label, "No"], label))
    assert feedback(world) == {"typed-one": {"yes": 1, "no": 0}}

def test_a_check_of_the_request_is_no_suggestion(world):
    q = "/typed-one does not fit yet: the tests are red. Wait for them first?"
    hook(world, answered(q, ["Wait for the tests (Recommended)", "Do it as I asked"], "Do it as I asked"))
    q = "Jetzt passt /typed-one nicht, erst die Tests?"
    hook(world, answered(q, ["Erst die Tests (empfohlen)", "Mach es wie gesagt"], "Mach es wie gesagt"))
    assert feedback(world) == {}


def test_a_manual_suggestion_still_counts_got_it(world):
    q = "Now /typed-one fits: it plans the screen. Send the line above to start it."
    hook(world, answered(q, ["Got it (Recommended)", "No, carry on without it"], "Got it (Recommended)"))
    assert feedback(world) == {"typed-one": {"yes": 1, "no": 0}}


def test_without_a_named_yes_the_skill_next_to_fits_counts(world):
    q = "Instead of /auto-one, /typed-one fits first. Start it?"
    hook(world, answered(q, ["Yes (Recommended)", "No"], "Yes (Recommended)"))
    assert feedback(world) == {"typed-one": {"yes": 1, "no": 0}}

def test_unmapped_without_map_says_only_that(world):
    env, paths = world
    out = run(CATALOG, env, paths["project"], args=["--unmapped"]).stdout
    assert "no map yet" in out and "every skill is in the map" not in out


def test_big_chat_true_is_the_default(world):
    write(str(world[1]["home"] / "config.json"), '{"big_chat": true}')
    env, paths = world
    assert "big_chat: 150000" in run(CONFIG, env, paths["project"], args=["status"]).stdout


def test_on_keeps_the_notes(world):
    for i in range(400):
        skill(str(world[1]["account"]), f"typed-{i:03d}", "A typed skill with a long description " * 3, manual=True)
    env, paths = world
    assert "Notes for the user:" in run(CONFIG, env, paths["project"], args=["on"]).stdout


def test_a_skill_named_like_a_root_folder_is_typed(world):
    rs = hook_module()
    assert rs.typed_command("/dev", {"dev"}) and rs.typed_command("/home now", {"home"})
    assert not rs.typed_command("/dev", set()) and not rs.typed_command("/tmp is full", set())
    assert rs.typed_command("/review", set())             # built into Claude Code


def test_start_line_drops_whole_notes_not_half_sentences():
    rs = hook_module()
    notes = ["🪧 signpost on · /signpost shows where things stand"] + [f"note {i} " + "x" * 60 for i in range(6)]
    line = rs.cut_note(" · ".join(notes))
    parts, whole = line.split(" · "), " · ".join(notes).split(" · ")
    assert rs.size(line) <= rs.NOTE_LIMIT and parts[-1] == "…" and all(p in whole for p in parts[:-1])
    assert rs.cut_note("short") == "short"


def test_seen_projects_keep_the_newest(world):
    env, paths = world
    write(str(paths["home"] / "seen.json"), json.dumps(
        {"skills": [], "projects": {f"/a{i:03d}": [] for i in range(200)}}))
    hook(world, START)                                   # the test project is new: written last
    projects = list(json.loads((paths["home"] / "seen.json").read_text(encoding="utf-8"))["projects"])
    assert len(projects) == 200 and not projects[-1].startswith("/a") and "/a000" not in projects


# ---------- languages ----------

def messages_module():
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import messages
    return messages


def test_every_language_has_every_note_with_the_same_placeholders():
    import re
    m = messages_module()
    fields = re.compile(r"\{(\w*)\}")
    assert set(m.MESSAGES) == set(m.NAMES) and len(m.MESSAGES) == 17
    for lang, texts in m.MESSAGES.items():
        assert set(texts) == set(m.MESSAGES["en"]), lang
        for key, text in texts.items():
            assert sorted(fields.findall(text)) == sorted(fields.findall(m.MESSAGES["en"][key])), (lang, key)
            assert text.format(n=3, names="/a, /b", more=" +1", version="2.1.0", checks="c")
            assert "–" not in text and "—" not in text, (lang, key)
        assert " · " in texts["on"] and "/signpost" in texts["on"], lang  # the start line keeps its shape
        assert all(" · " not in texts[k] for k in texts if k != "on"), lang  # cut_note splits notes there


def test_language_names_appear_in_the_readme():
    with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as f:
        readme = f.read()
    for name in messages_module().NAMES.values():
        assert name in readme, name


@pytest.mark.parametrize("value, code", [
    ("de_DE.UTF-8", "de"), ("en_GB", "en"), ("pt_PT", "pt-BR"), ("zh_TW.UTF-8", "zh-Hant"), ("zh_CN", "zh-Hans"),
    ("zh-Hant-HK", "zh-Hant"), ("tr", "tr"), ("C", ""), ("xx", ""), (None, ""), (5, ""),
])
def test_normalise_language(value, code):
    assert messages_module().normalise(value) == code


@pytest.mark.parametrize("lang", sorted(messages_module().MESSAGES))
def test_start_line_in_every_language(world, lang):
    write(str(world[1]["home"] / "config.json"), json.dumps({"lang": lang}))
    msg = hook(world, START)["systemMessage"]
    assert msg.startswith("🪧 signpost " + messages_module().MESSAGES[lang]["on"])


@pytest.mark.parametrize("config, env, start", [
    ({}, {}, "🪧 signpost on"),
    ({}, {"LANG": "de_DE.UTF-8"}, "🪧 signpost an"),
    ({}, {"LANG": "de_DE.UTF-8", "LC_ALL": "C"}, "🪧 signpost on"),     # LC_ALL wins, as in gettext
    ({"lang": "tr"}, {"LANG": "de_DE.UTF-8"}, "🪧 signpost açık"),     # the setting beats the locale
    ({"lang": "klingon"}, {"LANG": "ja_JP.UTF-8"}, "🪧 signpost オン"),
])
def test_language_from_setting_or_locale(world, config, env, start):
    write(str(world[1]["home"] / "config.json"), json.dumps(config))
    assert hook(world, START, **env)["systemMessage"].startswith(start)


def test_new_skill_note_in_german_with_more(world):
    env, paths = world
    write(str(paths["home"] / "config.json"), json.dumps({"lang": "de"}))
    write(str(paths["home"] / "map.md"), "nothing here\n")
    hook(world, START)
    for i in range(8):
        skill(str(paths["account"]), f"neu-{i}", "A new skill.")
    msg = hook(world, START)["systemMessage"]
    assert "neu: /neu-" in msg and " und 3 weitere, noch nicht in deiner Karte (/signpost map)" in msg


@pytest.mark.parametrize("word", ["Danke!", "evet", "はい", "спасибо", "gracias.", "ga door", "继续"])
def test_one_word_replies_in_other_languages_get_no_line(world, word):
    assert hook(world, {"hook_event_name": "UserPromptSubmit", "prompt": word}) is None


@pytest.mark.parametrize("env, start", [
    ({"LANG": "de_DE.UTF-8", "LANGUAGE": "fr:de"}, "🪧 signpost activé"),   # LANGUAGE first, as in gettext
    ({"LANG": "C", "LANGUAGE": "fr"}, "🪧 signpost on"),                     # ignored under the C locale
])
def test_language_variable(world, env, start):
    assert hook(world, START, **env)["systemMessage"].startswith(start)


def test_one_form_of_address_per_language():
    m = messages_module()
    formal = {"fr": ("votre", "vous", "ez "), "ru": ("вашей", "сократите", "добавьте"),
              "uk": ("вашій", "скоротіть", "додайте")}
    for lang, words in formal.items():
        for text in m.MESSAGES[lang].values():
            assert not any(w in text for w in words), (lang, text)


@pytest.mark.parametrize("word", ["はい。", "ありがとう！", "好的。", "谢谢！", "¡Gracias!", "¡Sí!", "Sì", "HAYIR", "Danke…"])
def test_one_word_replies_with_other_punctuation_get_no_line(world, word):
    assert hook(world, {"hook_event_name": "UserPromptSubmit", "prompt": word}) is None


def test_new_skills_survive_a_long_line_in_a_long_language(world):
    env, paths = world
    write(str(paths["home"] / "config.json"), json.dumps({"lang": "fr"}))
    write(str(paths["home"] / "map.md"), "Map line about skills.\n" * 1000)   # map cut, typed skills cut
    hook(world, START)
    for i in range(8):
        skill(str(paths["account"]), f"nouvelle-competence-{i}", "A new skill.")
    msg = hook(world, START)["systemMessage"]
    assert "nouveau : /nouvelle-competence-" in msg and len(msg) <= 300


@pytest.mark.parametrize("value, code", [("zh-TW-u-ca-roc", "zh-Hant"), ("zh-HK-u-nu-latn", "zh-Hant"),
                                         ("zh-Hans-TW", "zh-Hans"), ("zh-hantx", "zh-Hans")])
def test_normalise_bcp47(value, code):
    assert messages_module().normalise(value) == code


def test_blank_locale_variable_falls_through(world):
    assert hook(world, START, LC_ALL=" ", LANG="de_DE.UTF-8")["systemMessage"].startswith("🪧 signpost an")


# ---------- what the README promises about the machine ----------

def test_scripts_use_only_the_standard_library_and_start_one_program():
    """README, What it does on your machine: no packages, no network, one program started."""
    import ast
    import re
    scripts = os.path.join(ROOT, "scripts")
    own = {f[:-3] for f in os.listdir(scripts) if f.endswith(".py")}
    pattern = re.compile(r"^\s*(import|from) (subprocess|socket|urllib|http|requests|ftplib|smtplib)\b|os\.system|os\.popen")
    hits = []
    for f in sorted(os.listdir(scripts)):
        if not f.endswith(".py"):
            continue
        with open(os.path.join(scripts, f), encoding="utf-8") as fh:
            text = fh.read()
        hits += [(f, line.strip()) for line in text.splitlines() if pattern.search(line)]
        names = set()
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, ast.Import):
                names |= {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                names.add(node.module.split(".")[0])
        if hasattr(sys, "stdlib_module_names"):  # Python 3.10 and newer
            assert names - own <= set(sys.stdlib_module_names), (f, names - own - set(sys.stdlib_module_names))
    assert hits == [("sessions.py", "import subprocess")]


def test_every_python_call_writes_no_bytecode():
    """README, What it does on your machine: it writes only in ~/.signpost. Python started
    without -B would write scripts/__pycache__ into the plugin folder, so every call in the
    hooks and the skill passes -I -B."""
    import re
    files = [os.path.join(ROOT, "hooks", "hooks.json")]
    for folder, _, names in os.walk(os.path.join(ROOT, "skills")):
        files += [os.path.join(folder, n) for n in names if n.endswith(".md")]
    calls = []
    for path in files:
        with open(path, encoding="utf-8") as fh:
            calls += [(path, m.group(0)) for m in re.finditer(r"\bpython3? -I\b[^\"<$]*", fh.read())]
    assert calls
    assert [c for c in calls if not c[1].startswith(("python3 -I -B", "python -I -B"))] == []
