"""Shared helpers for the signpost scripts. Standard library only, Python 3.8+.

Every reader here is forgiving: a missing or broken file of the user's counts as empty,
and stray bytes are read as replacement characters, so one bad file never silences
signpost as a whole.
"""
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # messages.py lies beside this file
from messages import MESSAGES, normalise  # noqa: E402

HOME = os.path.expanduser("~")
DEFAULTS = {"passive": True, "ask": "heavy", "accounts": "current", "big_chat": 150_000,
            "lang": ""}  # lang "" means the system locale, else English
BIG_CHAT_RANGE = (10_000, 10_000_000)  # big_chat outside this range is clamped to it
CHOICES = {"ask": ("heavy", "always"), "accounts": ("current", "all")}
FEEDBACK_FILE = "feedback.json"
SEEN_FILE = "seen.json"


def utf8_stdio():
    """Read and write UTF-8 whatever the console code page (python -I ignores PYTHONUTF8)."""
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


def signpost_home():
    """Where signpost keeps its own files. SIGNPOST_HOME overrides it (used by the tests)."""
    return os.environ.get("SIGNPOST_HOME") or os.path.join(HOME, ".signpost")


def read_text(path):
    """A user file as text: BOM and stray bytes tolerated, UTF-16 (as PowerShell 5.1 writes
    with >, also without BOM when mostly ASCII) read as such; '' when missing or unreadable."""
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError:
        return ""
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16", errors="replace")
    if b"\x00" in raw:  # UTF-16 without BOM: ASCII text has a zero byte in every pair
        for codec, zeros in (("utf-16-le", raw[1::2]), ("utf-16-be", raw[0::2])):
            if len(raw) % 2 == 0 and zeros.count(0) * 2 >= len(zeros):
                return raw.decode(codec, errors="replace")
        return ""  # neither text nor UTF-8: counts as empty
    return raw.decode("utf-8-sig", errors="replace")


def read_json(path, default):
    try:
        data = json.loads(read_text(path) or "null")
    except ValueError:
        return default
    return data if isinstance(data, type(default)) else default


def write_json(name, data, sort_keys=True):
    """sort_keys=False keeps the order of the dicts, such as oldest first."""
    os.makedirs(signpost_home(), exist_ok=True)
    path = os.path.join(signpost_home(), name)
    tmp = f"{path}.{os.getpid()}.tmp"  # one per process: two windows may write at once
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1, sort_keys=sort_keys)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def load_config():
    return read_json(os.path.join(signpost_home(), "config.json"), {})


def config_problem():
    """Why config.json cannot be read, or "" when it is fine, empty or missing. Then
    signpost runs on the defaults, and the file must not be overwritten: edits by hand
    (lang, big_chat) would be lost to one stray comma."""
    path = os.path.join(signpost_home(), "config.json")
    try:
        size = os.path.getsize(path)
    except OSError:
        return ""
    text = read_text(path)
    if size and not text:
        return "it cannot be read as text"
    if not text.strip():
        return ""
    try:
        data = json.loads(text)
    except ValueError as e:
        where = f" (line {e.lineno}, column {e.colno})" if hasattr(e, "lineno") else ""
        return f"it is not valid JSON{where}"
    return "" if isinstance(data, dict) else "it is not a JSON object ({...})"


def as_bool(value, default):
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in ("on", "true", "yes", "1"):
        return True
    if text in ("off", "false", "no", "0", "none", ""):
        return False
    return default


def locale_lang():
    """The language of the system locale, read as gettext reads it, or "": LC_ALL, LC_MESSAGES or
    LANG, and before them the first known entry of LANGUAGE unless the locale is C or unset.
    Windows sets none of them, so there only the lang setting helps."""
    locale = next((os.environ[n].strip() for n in ("LC_ALL", "LC_MESSAGES", "LANG") if os.environ.get(n, "").strip()), "")
    if locale.split(".")[0] in ("", "C", "POSIX"):
        return ""
    for entry in os.environ.get("LANGUAGE", "").split(":"):
        if normalise(entry):
            return normalise(entry)
    return normalise(locale)


def message(key, **values):
    """A note for the user in signpost's language (messages.py)."""
    return MESSAGES[setting("lang")][key].format(**values)


def setting(key):
    """A setting, normalised: wrong types or unknown values fall back to the default."""
    value = load_config().get(key, DEFAULTS[key])
    if key == "lang":
        return normalise(value) or locale_lang() or "en"
    if key == "passive":
        return as_bool(value, DEFAULTS[key])
    if key in CHOICES:
        value = str(value).strip().lower()
        return value if value in CHOICES[key] else DEFAULTS[key]
    if isinstance(value, bool):  # true is not a number of tokens
        return DEFAULTS[key]
    try:
        return min(BIG_CHAT_RANGE[1], max(BIG_CHAT_RANGE[0], int(value)))
    except (TypeError, ValueError, OverflowError):  # also null, "lots", 1e400 and NaN
        return DEFAULTS[key]


def is_headless(honour_force=True):
    """True for claude -p, the Agent SDK and CI runs: nobody is there to answer a question.

    SIGNPOST_FORCE=1 makes the hook speak anyway, for scene tests through the Agent SDK."""
    if honour_force and os.environ.get("SIGNPOST_FORCE") == "1":
        return False
    return (os.environ.get("CLAUDE_CODE_SESSION_ATTENDED") == "0"
            or os.environ.get("CLAUDE_CODE_ENTRYPOINT", "").startswith("sdk"))


def active_config_dir():
    """The config dir of the running session: CLAUDE_CONFIG_DIR, else ~/.claude.

    SIGNPOST_CONFIG_DIR overrides it, for scene tests that run Claude with project
    settings only (setting_sources ["project"] in the Agent SDK)."""
    return (os.environ.get("SIGNPOST_CONFIG_DIR") or os.environ.get("CLAUDE_CONFIG_DIR")
            or os.path.join(HOME, ".claude"))


def all_config_dirs():
    """Every Claude Code config dir on this machine that holds chats or sessions."""
    dirs = [active_config_dir(), os.path.join(HOME, ".claude")] + sorted(glob.glob(os.path.join(HOME, ".claude-*")))
    seen, out = set(), []
    for d in dirs:
        real = os.path.realpath(d)
        if real in seen or not os.path.isdir(real):
            continue
        if os.path.isdir(os.path.join(real, "projects")) or os.path.isdir(os.path.join(real, "sessions")):
            seen.add(real)
            out.append(d)
    return out


def frontmatter(path):
    """Top-level YAML fields of a SKILL.md or command file, values as plain strings."""
    text = read_text(path)
    m = re.match(r"^---\s*\r?\n(.*?)\r?\n---", text, re.S)
    fields, key = {}, None
    for line in (m.group(1).splitlines() if m else []):
        k = re.match(r"^([A-Za-z_-]+):\s*(.*)$", line)
        if k:
            key, val = k.group(1), k.group(2).strip()
            if not val.startswith(("\"", "'")):
                val = val.split(" #", 1)[0].strip()
            fields[key] = "" if val in (">-", ">", "|", "|-", ">+", "|+") else val.strip("\"'")
        elif key and line[:1] in (" ", "\t"):
            fields[key] = (fields[key] + " " + line.strip()).strip()
    return fields


def is_manual(fields):
    return fields.get("disable-model-invocation", "").strip().lower() in ("true", "yes", "on")


def mentions(text, name):
    """Does the text name this skill? As /name or `name` always; a name with a hyphen or
    colon also as a bare word. A path (/docs/guide.md) or a file (/docs.md) or a plugin prefix (/docs:x) is not
    the skill docs."""
    n = re.escape(name)
    end = r"(?![\w/-]|[:.]\w)"
    pattern = r"(?<![\w/~.-])/" + n + end + r"|`/?" + n + r"`"
    if "-" in name or ":" in name:
        pattern += r"|(?<![\w/~.-])" + n + end
    return re.search(pattern, text, re.I) is not None


def ignored_names():
    lines = read_text(os.path.join(signpost_home(), "ignore.txt")).splitlines()
    return {l.strip().lstrip("/").lower() for l in lines if l.strip() and not l.lstrip().startswith("#")}


def load_feedback():
    """{skill: {"yes": n, "no": n}}: how often the user took or declined a suggestion. No text.

    Entries with anything but whole numbers are dropped, not trusted."""
    out = {}
    for skill, counts in read_json(os.path.join(signpost_home(), FEEDBACK_FILE), {}).items():
        if not isinstance(counts, dict):
            continue
        clean = {}
        for k in ("yes", "no"):
            try:
                clean[k] = max(0, int(counts.get(k) or 0))
            except (TypeError, ValueError, OverflowError):  # also 1e400 and Infinity
                clean[k] = 0
        out[str(skill)] = clean
    return out


def save_feedback(data):
    write_json(FEEDBACK_FILE, data)
