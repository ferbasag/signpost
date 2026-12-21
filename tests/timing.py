"""How long signpost's hook takes and how much it adds to Claude's context.

Run from the repository folder:

    python3 tests/timing.py             # 50 runs per case, transcripts of about 6 MB and 325 MB
    python3 tests/timing.py --runs 20   # faster, a little less exact
    python3 tests/timing.py --show      # also print every text signpost adds to the context

On Windows use `python` instead of `python3`. Needs about 350 MB of free disk space for a minute.

The hook is started the way Claude Code starts it: its own process with `-I -B`, so Python's start
is part of the time. Everything happens in a throwaway folder with its own HOME, SIGNPOST_HOME and
Claude config, made-up skills, map and transcripts, and a PATH without `claude`; your ~/.signpost,
your skills and your chats are never read or touched. Two skill sets: 20 skills (5 of them typed
by the user) and 100 skills (25 typed), each with descriptions of about 200 characters, with and
without a personal map of about 1,800 characters. The script prints medians (after 3 warm-up runs
that are not counted) and the longest run. Not timed: the extra self-check that runs once at the
first chat start after a Claude Code update.

The context part runs the hook where it speaks and counts the characters of what it hands to
Claude. Tokens are not counted here, since that needs the network: paste the texts from --show
into Anthropic's token counting API (messages/count_tokens) for that.
pytest does not collect this file; it is a measurement, not a test.
"""
import argparse
import json
import os
import platform
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(ROOT, "scripts", "hook.py")
WARMUP = 3
SETS = ((20, 5), (100, 25))  # (skills, of them typed by the user)
WORDS = ("checks", "plans", "builds", "reviews", "writes", "sorts", "drafts", "tests", "explains", "tidies")
clock = [0]


def stamp():
    clock[0] += 1
    return f"2026-12-16T10:{clock[0] // 60 % 60:02d}:{clock[0] % 60:02d}.000Z"


def user(text):
    return {"type": "user", "isSidechain": False, "timestamp": stamp(), "entrypoint": "cli",
            "message": {"role": "user", "content": text}}


def answer(tokens, text="Done."):
    return {"type": "assistant", "isSidechain": False, "timestamp": stamp(), "uuid": f"u{clock[0]}",
            "entrypoint": "cli",
            "message": {"model": "m", "content": [{"type": "text", "text": text}],
                        "usage": {"input_tokens": 2, "cache_read_input_tokens": tokens - 1002,
                                  "cache_creation_input_tokens": 1000, "output_tokens": 77}}}


def line(entry):
    return (json.dumps(entry, separators=(",", ":")) + "\n").encode()


def description(i):
    """About 200 characters, like a real skill description."""
    verb = WORDS[i % len(WORDS)]
    return (f"Skill number {i} {verb} the work at hand: it reads the files you name, {verb} them step by step "
            f"against your own rules and reports what it found. Use it when the task asks for this.")[:200]


class World:
    """A throwaway home: signpost home, Claude config with skills, a project folder, one transcript."""

    def __init__(self, skills=20, typed=5, with_map=False):
        self.tmp = tempfile.mkdtemp(prefix="signpost-timing-")
        self.home = os.path.join(self.tmp, ".signpost")
        self.config = os.path.join(self.tmp, ".claude")
        self.project = os.path.join(self.tmp, "project")
        empty = os.path.join(self.tmp, "bin")  # PATH without claude: nothing here may start it
        for d in (self.home, self.project, empty):
            os.makedirs(d)
        for i in range(skills):
            manual = i < typed
            name = f"{'typed' if manual else 'auto'}-{i:03d}"
            folder = os.path.join(self.config, "skills", name)
            os.makedirs(folder)
            fm = [f"name: {name}", f"description: {description(i)}"]
            if manual:
                fm.append("disable-model-invocation: true")
            with open(os.path.join(folder, "SKILL.md"), "w", encoding="utf-8") as f:
                f.write("---\n" + "\n".join(fm) + "\n---\nBody.\n")
        if with_map:
            with open(os.path.join(self.home, "map.md"), "w", encoding="utf-8") as f:
                f.write(self.map_text(skills, typed))
        projects = os.path.join(self.config, "projects", "p")
        os.makedirs(projects)
        self.transcript = os.path.join(projects, "session.jsonl")
        open(self.transcript, "wb").close()
        self.env = {"HOME": self.tmp, "USERPROFILE": self.tmp, "PATH": empty, "SIGNPOST_HOME": self.home,
                    "CLAUDE_CONFIG_DIR": self.config, "CLAUDE_PID": "424242", "CLAUDE_CODE_ENTRYPOINT": "cli",
                    **{k: os.environ[k] for k in ("SYSTEMROOT",) if k in os.environ}}  # Windows needs it

    @staticmethod
    def map_text(skills, typed):
        """About 1,800 characters of notes on when to use which skill."""
        lines, i = ["My map of when to use which skill."], 0
        while len("\n".join(lines)) < 1750:
            j = i % skills
            name = f"{'typed' if j < typed else 'auto'}-{j:03d}"
            lines.append(f"- When a draft is finished and about to go out, use /{name} before sending it.")
            i += 1
        return "\n".join(lines) + "\n"

    def fill(self, size_mb, last_line_mb, tokens):
        """About size_mb of turns, then an answer with `tokens` and a last line of last_line_mb."""
        block = (line(user("a" * 3000)) + line(answer(100_000))) * 200
        with open(self.transcript, "wb") as f:
            while f.tell() < size_mb * 1e6:
                f.write(block)
            f.write(line(answer(tokens)))
            f.write(line(user("a" * int(last_line_mb * 1e6))))

    def add(self, *entries):
        with open(self.transcript, "ab") as f:
            for e in entries:
                f.write(line(e))

    def call(self, data):
        r = subprocess.run([sys.executable, "-I", "-B", HOOK], input=json.dumps(data).encode(),
                           capture_output=True, env=self.env, cwd=self.project, timeout=60)
        if r.returncode or r.stderr:
            sys.exit(f"hook.py failed: {r.stderr.decode(errors='replace')[:500]}")
        return json.loads(r.stdout) if r.stdout.strip() else {}

    def event(self, name, **more):
        d = {"session_id": "s1", "transcript_path": self.transcript, "cwd": self.project, "hook_event_name": name}
        if name == "UserPromptSubmit":
            d["prompt"] = "Please look at the draft and tell me what is missing."
        d.update(more)
        return d

    def close(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


def question(skill):
    q = f"Now /{skill} fits: it checks the draft. Start it?"
    yes = f"Yes, start /{skill} (Recommended)"
    return {"tool_name": "AskUserQuestion",
            "tool_input": {"questions": [{"question": q, "header": "🪧 signpost", "multiSelect": False,
                                          "options": [{"label": yes, "description": ""},
                                                      {"label": "No, carry on", "description": ""}]}]},
            "tool_response": {"answers": {q: yes}}}


def machine():
    if platform.system() == "Darwin":
        try:
            chip = subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True, text=True).stdout
            return f"macOS {platform.mac_ver()[0]}, {chip.strip()}"
        except OSError:
            pass
    return f"{platform.system()} {platform.release()}, {platform.machine()}"


def measure(runs, start):
    times = []
    for i in range(runs + WARMUP):
        t = time.perf_counter()
        start()
        if i >= WARMUP:  # the first runs write state and fill the file cache
            times.append(time.perf_counter() - t)
    return f"median {statistics.median(times) * 1000:4.0f} ms, longest {max(times) * 1000:4.0f} ms"


def timing(runs, big_mb):
    empty = [sys.executable, "-I", "-B", "-c", "pass"]
    print(f"  empty Python start, for comparison: {measure(runs, lambda: subprocess.run(empty))}")
    for skills, typed in SETS:
        for with_map in (False, True):
            w = World(skills, typed, with_map)
            try:
                data = w.event("SessionStart", source="startup")
                print(f"  {skills} skills ({typed} typed), {'with' if with_map else 'no'} map:")
                print(f"    SessionStart       {measure(runs, lambda: w.call(data))}")
            finally:
                w.close()
    w = World(*SETS[0])
    try:
        for size, last in ((6, 0.01), (big_mb, 24)):  # 24 MB: the longest transcript line seen in real use
            w.fill(size, last, 80_000)  # below the large-chat note: the usual case
            print(f"  {SETS[0][0]} skills, transcript of {os.path.getsize(w.transcript) / 1e6:.0f} MB, "
                  f"last line {last:g} MB:")
            for label, data in (("UserPromptSubmit", w.event("UserPromptSubmit")),
                                ("PostToolUse", w.event("PostToolUse", **question("auto-005")))):
                print(f"    {label:19}{measure(runs, lambda: w.call(data))}")
    finally:
        w.close()


def context(show):
    texts = []

    def note(label, text):
        texts.append((label, text))
        print(f"  {len(text):5} characters  {label}")

    with open(os.path.join(ROOT, "skills", "signpost", "SKILL.md"), encoding="utf-8") as f:
        note("skill description, in Claude Code's skill list every chat",
             re.search(r"^description: (.*)$", f.read(), re.M).group(1))
    for skills, typed in ((20, 0),) + SETS:
        for with_map in (False, True):
            w = World(skills, typed, with_map)
            try:
                out = w.call(w.event("SessionStart", source="startup"))
                note(f"chat start, {skills} skills ({typed} typed), {'with a 1,800-character' if with_map else 'no'}"
                     f" map", out["hookSpecificOutput"]["additionalContext"])
            finally:
                w.close()
    w = World(*SETS[0])
    try:
        w.add(user("x"), answer(80_000))
        note("a message", w.call(w.event("UserPromptSubmit"))["hookSpecificOutput"]["additionalContext"])
        note("a short reply such as \"ok\"",
             w.call(w.event("UserPromptSubmit", prompt="ok")).get("hookSpecificOutput", {}).get("additionalContext", ""))
        w.add(user("x"), answer(150_010))
        note("a message once the chat passes 150,000 tokens (again every 50,000 more)",
             w.call(w.event("UserPromptSubmit"))["hookSpecificOutput"]["additionalContext"])
        note("an answer in a 🪧 signpost question",
             w.call(w.event("PostToolUse", **question("auto-005"))).get("hookSpecificOutput", {})
             .get("additionalContext", ""))
    finally:
        w.close()
    if show:
        for label, text in texts:
            print(f"\n--- {label}\n{text}")


def main():
    p = argparse.ArgumentParser(description="Time signpost's hook and count what it adds to the context.")
    p.add_argument("--runs", type=int, default=50, help="counted runs per case (default 50)")
    p.add_argument("--big", type=int, default=300, help="size of the big transcript in MB before its 24 MB "
                                                        "last line (default 300)")
    p.add_argument("--show", action="store_true", help="print every text signpost adds to the context")
    a = p.parse_args()
    print(f"Python {platform.python_version()}, {machine()}")
    print(f"\nHook runs, {a.runs} each after {WARMUP} warm-up runs, Python start included:")
    timing(a.runs, a.big)
    print("\nWhat signpost adds to Claude's context:")
    context(a.show)


if __name__ == "__main__":
    main()
