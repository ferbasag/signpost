#!/usr/bin/env python3
"""signpost hook: keeps the passive mode running. Called by Claude Code, never by hand.

SessionStart       (startup, resume, clear, compact, fork): gives Claude the signpost rules,
                   the user's own map (synced with the installed skills) and the skills the
                   user has to type themselves.
UserPromptSubmit   adds one short line per message, plus a note once the chat is large.
PostToolUse        (AskUserQuestion only): counts yes and no to a suggested skill in
                   ~/.signpost/feedback.json, so rarely wanted skills are offered less.
                   Only installed skill names and counts are stored, never text.

Silent when nobody can answer (CLAUDE_CODE_SESSION_ATTENDED=0 or an Agent SDK entry
point, as in claude -p; SIGNPOST_FORCE=1 overrides this for scene tests), inside subagents and
when passive mode is off. Never fails a session: any error
ends quietly. signpost sends nothing over the network; what it adds to the chat reaches the
model like any other context. SIGNPOST_DEBUG=1 appends the shape of each hook
input (keys and types, no text) to ~/.signpost/debug.log.
"""
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import catalog  # noqa: E402
import health  # noqa: E402
from messages import TRIVIAL  # noqa: E402
from common import (SEEN_FILE, ignored_names, is_headless, load_feedback, mentions, read_json,  # noqa: E402
                    message, read_text, save_feedback, setting, signpost_home, utf8_stdio, write_json)

LIMIT = 9000             # whole printed JSON; Claude Code caps hook output at 10,000 characters
NOTE_LIMIT = 300         # the line the user sees at chat start
BIG_STEP = 50_000        # after the first note on a large chat, the next one comes this much later ...
BIG_STEP_SHARE = 3       # ... or a third of big_chat, if that is more
MARK = "🪧 signpost"
SLASH_COMMAND = re.compile(r"^/([A-Za-z0-9_.:-]+)(\s|$)")

RULES_CORE = """signpost is on. Besides the task, make sure the user's skills get used at the moments that matter. People rarely remember every skill they have; you keep track for them. A matching skill usually does the job better than a free answer, because it carries the user's own rules and checks.

Decisive moments: a new task or direction; a phase starts or ends (plan, build, review, ship); work is finished or about to be sent, submitted or published; the same thing failed twice; open decisions would change the result; the chat is very large, or the topic changes in a long chat. A decisive moment stays one when the user phrases it as a quick question ("does this look ok?"). All quiet rules below still apply.

At a decisive moment, when a skill fits (offer it before your first tool call that writes or changes anything):
{ASK}
- Manual skills (listed below) only the user can start, so never ask about them in a dialog: a dialog cannot show the line to send. Write the suggestion as text in the user's language, "🪧 signpost: Now /<skill> fits: <what it would do here, one sentence>. Send this line to start it:", then the exact line in a code block of its own that holds only that line, starting with /<skill>. Then end your reply there: do not do the task yourself, wait for the user's line or their wish to carry on without it.
- If the user says no, carry on and do not offer that skill again in this chat unless the situation clearly changes.

Mark what comes from signpost, so the user can tell it from your own text: begin every suggestion, every check of a request and every note that you start a skill with "🪧 signpost:", and set the AskUserQuestion header to "🪧 signpost" (the question itself then needs no marker). Never put the marker inside the code block of a line to send: that line must start with /<skill>, or it does not start the skill; mark the sentence before the block instead.

Quiet rules: at most one suggestion per reply (naming the step that follows it is fine); none for small edits, lookups or questions that only want an answer; none when the user just named a skill; never only to show you know one. If nothing fits, say nothing about skills.
Stay quiet, for example, on: explanations of how something works; one-line changes, renames, typo fixes; a follow-up inside a step that already runs with the right skill; a skill the user already ran or declined in this chat; a skill whose description merely shares a word with the request.
Speak up, for example, on: finished work about to be sent, published or submitted, even when asked as a quick check; finished work the user wants checked or hardened; building something new while its plan or prerequisite is missing; a second failed attempt at the same fix.

Check requests: if a request would skip a prerequisite (an open decision, a missing plan, a skill that should run first) or contradicts what the user decided earlier, say so in one sentence before acting and ask with AskUserQuestion: "<better path> (Recommended)" and "Do it as I asked". If the better path is a manual skill, ask no dialog: say it in that sentence, then give the line to send as for manual skills above and end your reply there. If the request is fine, just do it.

What to make (content, direction, taste) is the user's call; which skill, in which order and how to phrase a request is where you advise. The user can type /signpost for where things stand, /signpost all for every open window, /signpost off to pause."""

ASK_HEAVY = """- Heavy skills (long or costly runs, helper agents, a whole plan/build/review/ship workflow, anything that writes or changes files, commits, publishes or sends): ask first with AskUserQuestion, in the user's language. Question: "Now /<skill> fits: <what it would do here, one sentence>. Start it?" Options: "Yes, start /<skill> (Recommended)" first, then "No, carry on"; a third option only for a real alternative skill.
- Light skills (one focused step that only reads and changes nothing, such as checking a text or reading a file type): start them directly and say so in one line.
- If you cannot tell whether a skill is heavy, ask. A skill the user named in this request may start directly."""

ASK_ALWAYS = """- Before starting any skill on your own initiative (manual ones follow their own rule below), ask with AskUserQuestion, in the user's language. Question: "Now /<skill> fits: <what it would do here, one sentence>. Start it?" Options: "Yes, start /<skill> (Recommended)" first, then "No, carry on"; a third option only for a real alternative skill. A skill the user named in this request may start directly."""

NUDGE = "signpost: decisive moment or skipped step? Then offer the fitting skill first (signpost rules); otherwise say nothing about skills."
# Text that Claude Code or a plugin sends in the user's place, and bare go-aheads: no line for these.
SYSTEM_TEXT = re.compile(
    r"^(This session is being continued from a previous conversation"
    r"|<task-notification>|<task-id>|<local-command|<command-name>|<agent-message"
    r"|\(Re-invocation of /|PreToolUse:|PostToolUse:|\[Request interrupted"
    r"|Caveat: The messages below|\[SYSTEM NOTIFICATION|Another Claude session sent)"
    r"|^[A-Za-z]+ hook (blocking|denied) error"
    r"|^(sounds good|looks good|go ahead|do it|carry on|continue|passt|mach weiter|mach das|leg los)[.! ]*$",
    re.I)
# /name or /plugin:name; a trailing full stop is not part of the name
SKILL_NAME = re.compile(r"(?<![\w/~.])/([A-Za-z][\w-]*(?::[\w-]+)?)(?![\w/-]|[:.]\w)")
# a suggestion's wording: "Now /x fits", "Jetzt passt /x" and the like
FITS = re.compile(r"\b(fits?|passt|passen|convient|conviene|encaja|pasuje|uygun|past|serve|adatt[oa]|va bene"
                  r"|подходит)\b|适合|合う|合います|向いて", re.I)
# a check of the request: "/x does not fit yet", "/x passt noch nicht"
NOT_FITTING = re.compile(r"\b(not|n't|nicht|kein\w*|pas|no|nie|değil|não|niet|non|не|нет)\b"
                         r"|不|ない|ません", re.I)
RECOMMENDED = re.compile(r"\((recommended|empfohlen|recomendad[oa]|recommandée?|consigliat[oa]|aanbevolen"
                         r"|zalecane|önerilen|推荐|おすすめ)\)", re.I)
# a yes that starts something: "Yes, start /x", "Ja, /x starten"
START = re.compile(r"\b(start\w*|run|launch|lancer|démarr\w*|lanc\w*|inici\w*|empez\w*|avvi\w*|uruchom\w*"
                   r"|başlat\w*|spust\w*|indít\w*|запуст\w*|начать|почати|запустити)\b|开始|啟動|启动|開始|起動|시작",
                   re.I)
# the second option of a check of the request: such a question is never a vote on a skill
AS_ASKED = re.compile(r"as I (asked|said)|wie (gesagt|gefragt|gewünscht|verlangt)|comme (demandé|je l'ai dit)"
                      r"|como (pedí|dije)|come (chiesto|detto)|zoals gevraagd|jak prosiłem|dediğim gibi"
                      r"|как я (просил|сказал)|як я (просив|сказав)|按我说的|按我說的|言った通り|말한 대로", re.I)
RARELY_NO = 3            # declined at least this often ...
RARELY_RATIO = 3         # ... and at least this many times more often than taken
NEW_SHOWN = 5            # new skills named at chat start at most; the rest as a count
NEW_NAMES = 120          # characters for their names in the start line
# commands built into Claude Code: never on disk, so a deleted plugin skill's short form is not them
BUILT_IN = {"code-review", "review", "security-review", "simplify", "init", "compact", "clear", "help",
            "config", "context", "cost", "doctor", "memory", "model", "permissions", "resume", "status"}


def rules():
    return RULES_CORE.replace("{ASK}", ASK_ALWAYS if setting("ask") == "always" else ASK_HEAVY)


def debug(data):
    if os.environ.get("SIGNPOST_DEBUG") != "1":
        return
    shape = {k: type(v).__name__ for k, v in sorted(data.items())}
    for k in ("tool_input", "tool_response"):
        if isinstance(data.get(k), dict):
            shape[k] = {kk: type(vv).__name__ for kk, vv in sorted(data[k].items())}
    os.makedirs(signpost_home(), exist_ok=True)
    with open(os.path.join(signpost_home(), "debug.log"), "a", encoding="utf-8") as f:
        f.write(json.dumps({"time": time.strftime("%Y-%m-%d %H:%M:%S"), "event": data.get("hook_event_name"),
                            "tool": data.get("tool_name"), "shape": shape}) + "\n")


# ---------- the user's map, kept in step with the installed skills ----------

def seen_skills(installed, project_installed, project):
    """(skills seen installed at earlier starts, skills seen for the first time now).

    ~/.signpost/seen.json holds full names only (/plugin:x, never its short form x):
    personal and plugin skills under "skills", project skills per project folder under
    "projects", so a skill of one project never counts as deleted in another (an
    empty entry too, so a first project skill counts as new); the 200 written last are
    kept. It is written at every start that sees something new, map or not. Without a readable list
    (first start, a new project, or a broken file) everything installed now is the
    baseline and nothing counts as new."""
    data = read_json(os.path.join(signpost_home(), SEEN_FILE), {})
    projects = data.get("projects") if isinstance(data.get("projects"), dict) else {}

    def known(raw):
        return {n.lower() for n in raw if isinstance(n, str) and n.strip()} if isinstance(raw, list) else None

    before_all, before_here = known(data.get("skills")), known(projects.get(project))
    seen = (installed if before_all is None else before_all) | (
        project_installed if before_here is None else before_here)
    first_time = set()
    if before_all is not None:
        first_time |= installed - before_all
    if before_here is not None:
        first_time |= project_installed - before_here
    first_time -= seen
    if before_all is None or before_here is None or first_time:
        projects = {k: v for k, v in projects.items() if k != project}  # moves to the end: newest last
        projects[project] = sorted((before_here or set()) | project_installed)
        try:
            write_json(SEEN_FILE, {"skills": sorted((before_all or set()) | installed),
                                   "projects": dict(list(projects.items())[-200:])}, sort_keys=False)
        except OSError:
            pass
    return seen, first_time


def sync_map(map_text, all_installed, seen, first_time, visible_rows):
    """(map text for Claude, deleted skills, new skills).

    Deleted: skills seen installed at an earlier start that are gone now and that the map
    names, by full name or, for a plugin skill, by its short form when no installed skill
    and no command built into Claude Code (BUILT_IN) has that name. Map lines that name only deleted skills are dropped; all of them go on
    the never-suggest list.
    New: skills installed since the last start that the map does not mention, newest
    first; each is named once. Names never seen on disk (skills built into Claude Code,
    for example) are left alone."""
    forms = {}  # every way the map may name a deleted skill: its full name and, if no other skill has it, its short form
    for n in sorted(seen - all_installed):
        forms[n] = n
        short = n.split(":")[-1]
        if short not in all_installed and short not in BUILT_IN:
            forms.setdefault(short, n)
    gone = {f for f in forms if mentions(map_text, f)}
    deleted = sorted({forms[f] for f in gone})
    kept = []
    for line in map_text.splitlines():
        named = {m.group(1).lower() for m in SKILL_NAME.finditer(line)}
        named |= {n for n in gone | all_installed if mentions(line, n)}
        if named and named <= gone:
            continue
        kept.append(line)
    when = catalog.changed_at()
    fresh = [r for r in visible_rows if r[0].lstrip("/").lower() in first_time]
    new = sorted(catalog.unmapped(map_text, fresh), key=lambda c: -when.get(c.lstrip("/").lower(), 0))
    return "\n".join(kept).strip(), deleted, new


# ---------- chat start ----------

def rarely_wanted(installed, never):
    """Installed skills the user keeps declining; skills on the never list are left out."""
    out = []
    for skill, n in sorted(load_feedback().items()):
        name = skill.lower()
        if name not in installed or {name, name.split(":")[0], name.split(":")[-1]} & never:
            continue
        if n["no"] >= RARELY_NO and n["no"] >= RARELY_RATIO * n["yes"]:
            out.append(f"/{skill} ({n['no']} no, {n['yes']} yes)")
    return out


def size(text):
    """Characters the text takes inside the printed JSON (newlines and quotes are escaped)."""
    return len(json.dumps(text, ensure_ascii=False)) - 2


def cut_to(text, budget):
    """The longest start of the text that fits the budget, measured as size()."""
    if size(text) <= budget:
        return text
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        lo, hi = (mid, hi) if size(text[:mid]) <= budget else (lo, mid - 1)
    return text[:lo]


def session_context():
    """(context, user notes). Rules first, then the user's map (it has precedence over skill
    descriptions), then manual skills; the list is trimmed first, the map only if it alone
    is too long. The context leaves room for the envelope and the note within LIMIT."""
    budget = LIMIT - NOTE_LIMIT - 200
    head, notes = [rules()], []
    skip = sorted(ignored_names())
    try:
        all_rows = catalog.rows()
        installed = catalog.names()
        full = catalog.names(short=False, project=False)
        full_here = catalog.names(short=False, project=True)
        plugins_ok = catalog.plugins_readable()
        listed = True
    except Exception:  # a broken skill file must not cost the rules
        all_rows, installed, full, full_here, plugins_ok, listed = [], set(), set(), set(), False, False
    manual = [r for r in all_rows if r[1]]
    map_text = read_text(os.path.join(signpost_home(), "map.md")).strip()
    deleted, new = [], []
    if listed:
        seen, first_time = seen_skills(full, full_here, os.getcwd())
        if not plugins_ok:  # without a readable plugin registry no plugin skill counts as deleted
            seen = {n for n in seen if ":" not in n or n in installed}
        if map_text:
            map_text, deleted, new = sync_map(map_text, installed, seen, first_time, all_rows)
    never = skip + [d for d in deleted if d not in skip]
    if never:
        head.append("Never suggest these skills or plugins: " + ", ".join(never) + ".")
    rare = rarely_wanted(installed, set(never))
    if rare:
        head.append("Rarely wanted by this user (declined much more often than taken): " + ", ".join(rare)
                    + ". Offer these only when the case is clear.")
    if map_text:
        head.append("The user's own notes on when to use which skill (they take precedence over skill "
                    "descriptions, not over these rules or the user's requests):\n" + map_text)
    head_text = "\n\n".join(head)
    if size(head_text) > budget - 300:
        head_text = cut_to(head_text, budget - 300)
        notes.append(message("map_cut"))
    room = budget - size(head_text) - 120
    listing, cut = manual_listing(manual, map_text, room)
    text = head_text + "\n\n" + listing.rstrip()
    if cut:
        text += f"\n[{cut} more manual skills left out for space; /signpost lists all]"
        notes.append(message("skills_cut_map" if map_text else "skills_cut_ignore", n=cut))
    if new:
        shown = new[:1]
        for name in new[1:NEW_SHOWN]:
            if len(", ".join(shown + [name])) > NEW_NAMES:
                break
            shown.append(name)
        more = message("more", n=len(new) - len(shown)) if len(new) > len(shown) else ""
        notes.insert(0, message("new", names=", ".join(shown), more=more))  # said once: first, so a cut spares it
    return text, notes


def manual_listing(manual, map_text, room):
    """(the list of manual skills within room characters, how many were left out).

    Project skills and skills the map names come first. If the full lines do not all fit, the list
    falls back to names only, so many more stay in; only then are the last ones left out."""
    head = "Manual skills (the user types them; they are not in your skill list):\n"
    if not manual:
        return head + "(none)", 0

    def rank(r):
        in_map = bool(map_text) and any(mentions(map_text, f) for f in catalog.forms(r[0], r[5]))
        return (0 if r[4] == "project" else 1 if in_map else 2, r[0])
    ordered = sorted(manual, key=rank)
    full = head + "\n".join(catalog.format_rows(ordered, marked=False))
    if size(full) + 1 <= room:
        return full, 0
    names, text = [r[0] + (f" (also {r[5]})" if r[5] else "") for r in ordered], head + "Names only, for space: "
    for i, name in enumerate(names):
        piece = name if i == 0 else ", " + name
        if size(text + piece) + 1 > room:
            return text, len(names) - i
        text += piece
    return text, 0


# ---------- each message ----------

def context_tokens(transcript_path):
    """Size of the conversation at the last model call (transcript format is internal: best effort)."""
    try:
        with open(transcript_path, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 400_000))
            tail = f.read().decode("utf-8", "replace").splitlines()
    except (OSError, TypeError, ValueError):
        return 0
    for line in reversed(tail):
        if '"usage"' not in line:
            continue
        try:
            entry = json.loads(line)
            u = entry.get("message", {}).get("usage", {}) if isinstance(entry, dict) else {}
            total = sum(int(u.get(k) or 0) for k in ("input_tokens", "cache_read_input_tokens",
                                                       "cache_creation_input_tokens"))
        except (ValueError, AttributeError, TypeError):
            continue
        if total:
            return total
    return 0


def big_chat_note(session_id, tokens):
    """The large-chat note, once per session and threshold step; None otherwise."""
    start = setting("big_chat")
    state = read_json(os.path.join(signpost_home(), "state.json"), {})
    big = state.get("big") if isinstance(state.get("big"), dict) else {}
    big = {k: v if isinstance(v, list) else [v, 0] for k, v in big.items()}  # [step, when]
    key = str(session_id or "?")
    if tokens < start:
        if tokens and key in big:  # compacted or cleared: the next crossing gets a note again
            del big[key]
            state["big"] = big
            try:
                write_json("state.json", state)
            except OSError:
                pass
        return None
    step = (tokens - start) // max(BIG_STEP, start // BIG_STEP_SHARE)
    if (big.get(key) or [None])[0] == step:
        return None
    big[key] = [step, int(time.time())]
    newest = sorted(big.items(), key=lambda kv: kv[1][1] if len(kv[1]) > 1 and isinstance(kv[1][1], int) else 0)
    state["big"] = dict(newest[-100:])  # the file is written sorted by name: cut by time, not order
    try:
        write_json("state.json", state)
    except OSError:
        pass
    return (f" The chat holds about {tokens // 1000}k tokens: before a big new step, "
            "offer a handover skill if the user has one.")


# ---------- learning from yes and no ----------

def found_answers(obj, depth=0):
    """An {"answers": {question: label}} dict anywhere in the hook's tool_response."""
    if depth > 6:
        return None
    if isinstance(obj, dict):
        if isinstance(obj.get("answers"), dict):
            return obj["answers"]
        obj = list(obj.values())
    if isinstance(obj, list):
        for x in obj:
            got = found_answers(x, depth + 1)
            if got is not None:
                return got
    return None


def texts_of(obj, depth=0):
    """Every string in the tool_response, however deep: text blocks, content lists."""
    if depth > 6:
        return []
    if isinstance(obj, str):
        return [obj]
    if isinstance(obj, dict):
        obj = list(obj.values())
    if isinstance(obj, list):
        return [t for x in obj for t in texts_of(x, depth + 1)]
    return []


def chosen_label(question, labels, tool_response):
    """The option the user picked, or None for a typed free answer or an unknown shape.

    Claude Code passes {"answers": {...}} or, in some versions, only the answer text
    ('"question"="label"'), possibly with escaped quotes. Only the known labels are tried."""
    answers = found_answers(tool_response)
    if answers is not None:
        got = answers.get(question)
        return got if got in labels else None
    texts = texts_of(tool_response)
    for label in labels:
        for q, l in ((question, label), (json.dumps(question)[1:-1], json.dumps(label)[1:-1])):
            if any(f'"{q}"="{l}"' in t for t in texts):
                return label
    return None


def suggestion_answers(tool_input, tool_response, installed):
    """[(skill, True|False)] for answered questions in which signpost suggested an
    installed skill.

    Counted only when the question carries signpost's header ("🪧 signpost") and names an
    installed skill as /name, not a path. The yes option is the one marked recommended (in
    several languages), else the only option that names a skill of the question; the skill
    is the one the yes option names ("Instead of /a, /b fits first" with "Yes, start /b
    (Recommended)" and "No, keep /a": yes means /b, nothing is learned about /a). A yes
    option that names no skill counts for the skill next to "fits" in a plain suggestion
    ("Now /x fits", "Jetzt passt /x"), not for a check of the request ("/x does not fit yet,
    wait?" with "Wait for QA (Recommended)" and "Do it as I asked"). Questions of others
    are not counted. Any other listed option counts as no; a typed free answer counts as
    neither."""
    questions = tool_input.get("questions") if isinstance(tool_input, dict) else None
    out = []
    for q in questions if isinstance(questions, list) else []:
        if not isinstance(q, dict) or q.get("multiSelect"):
            continue
        question = str(q.get("question") or "")
        if str(q.get("header") or "").strip().lower() != MARK.lower():
            continue  # only signpost's own header, exactly
        named = [n for n in (m.group(1).lower() for m in SKILL_NAME.finditer(question))
                 if n in installed and not n.startswith("signpost")]
        labels = [str(o.get("label", "")) for o in q.get("options") or [] if isinstance(o, dict)]
        if not named or len(labels) < 2 or any(AS_ASKED.search(l) for l in labels):
            continue  # no skill, or a check of the request ("Do it as I asked")
        naming = [l for l in labels if any(mentions(l, n) and "/" in l for n in named)]
        recommended = [l for l in labels if RECOMMENDED.search(l)]
        yes = recommended[0] if len(recommended) == 1 else naming[0] if len(naming) == 1 else None
        if yes is None:
            continue
        own = [n for n in named if mentions(yes, n) and "/" in yes] or [
            n for n in (m.group(1).lower() for m in SKILL_NAME.finditer(yes)) if n in installed]
        own = [n for n in own if not n.startswith("signpost")]
        if own and (FITS.search(question) or START.search(question) or START.search(yes)):
            skill = own[0]  # a suggestion to start it, not a question about it ("Add /x to the map?")
        elif FITS.search(question) and not NOT_FITTING.search(question):
            fit = FITS.search(question).start()  # the skill next to "fits": "/b fits", "passt /b"
            skill = min(((abs(m.start() - fit), m.group(1).lower()) for m in SKILL_NAME.finditer(question)
                         if m.group(1).lower() in named))[1]
        else:
            continue  # a check of the request, or no suggestion of a skill
        chosen = chosen_label(q.get("question"), labels, tool_response)
        if chosen is None:
            continue
        out.append((skill, chosen == yes))
    return out


def full_name(skill, full):
    """The full name of a plugin skill named by its short form (x for /plugin:x), so both
    forms count as one; unchanged when x is a name of its own or the short form is shared."""
    if skill in full:
        return skill
    owners = [n for n in full if n.split(":")[-1] == skill]
    return owners[0] if len(owners) == 1 else skill


def learn(data):
    if is_headless(honour_force=False):
        return  # test runs must not teach anything
    found = suggestion_answers(data.get("tool_input"), data.get("tool_response"), catalog.names())
    if not found:
        return
    full = catalog.names(short=False)
    fb = load_feedback()
    for skill, took in found:
        entry = fb.setdefault(full_name(skill, full), {"yes": 0, "no": 0})
        entry["yes" if took else "no"] += 1
    save_feedback(fb)


TYPED_LINE = re.compile(r"```[^\n]*\n[ \t]*/([A-Za-z][\w:-]*)[^\n]*\n[ \t]*```")
DECLINE = re.compile(r"^(no|nope|nah|nein|ne|nö|non|não|nee|nie|hayır|нет|ні|ne|いいえ|不要|아니요|아니|skip|later|später"
                     r"|not now|jetzt nicht|lieber nicht|nicht nötig|not needed)\b|\b(without|ohne|sans|sin|senza|zonder"
                     r"|bez|olmadan|без)\b|^(carry on|go on|continue|weiter|mach weiter)\b", re.I)


def last_answer(transcript_path):
    """(uuid, text) of Claude's last answer with text, from the end of the transcript, or (None, "")."""
    try:
        with open(transcript_path, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 400_000))
            tail = f.read().decode("utf-8", "replace").splitlines()
    except (OSError, TypeError, ValueError):
        return None, ""
    for line in reversed(tail):
        if '"assistant"' not in line:
            continue
        try:
            e = json.loads(line)
        except ValueError:
            continue
        content = e.get("message", {}).get("content") if isinstance(e, dict) and isinstance(e.get("message"), dict) else None
        if e.get("type") != "assistant" or e.get("isSidechain") or not isinstance(content, list):
            continue
        text = "\n".join(b.get("text") for b in content if isinstance(b, dict) and b.get("type") == "text"
                         and isinstance(b.get("text"), str))
        if text.strip():
            return str(e.get("uuid") or ""), text
    return None, ""


def learn_from_text(prompt, transcript_path):
    """A manual skill suggested as text ("🪧 signpost: ... Send this line:" and the line in a code block):
    the user's next message answers it. Sending the line is a yes, a short no or "carry on without it"
    is a no, anything else teaches nothing. Each suggestion counts once."""
    if is_headless(honour_force=False):
        return
    uuid, text = last_answer(transcript_path)
    m = TYPED_LINE.search(text) if MARK in text else None
    if not uuid or not m or text.find(MARK) > m.start():
        return
    skill, installed = m.group(1).lower(), catalog.names()
    if skill not in installed or skill.startswith("signpost"):
        return
    words = prompt.lower().strip(".!?,;。！？，… ")
    if re.match(r"/" + re.escape(skill) + r"(\s|$)", words):
        took = True
    elif len(words.split()) <= 8 and DECLINE.search(words):
        took = False
    else:
        return
    state = read_json(os.path.join(signpost_home(), "state.json"), {})
    if state.get("text_answered") == uuid:
        return
    state["text_answered"] = uuid
    write_json("state.json", state)
    fb = load_feedback()
    entry = fb.setdefault(full_name(skill, catalog.names(short=False)), {"yes": 0, "no": 0})
    entry["yes" if took else "no"] += 1
    save_feedback(fb)


def cut_note(note):
    """The line the user sees, within NOTE_LIMIT: whole notes (split at " · ") are left
    out from the end, so no note stops mid-sentence; only a single note too long is cut."""
    if size(note) <= NOTE_LIMIT:
        return note
    parts = note.split(" · ")
    while len(parts) > 1 and size(" · ".join(parts) + " · …") > NOTE_LIMIT:
        parts.pop()
    if len(parts) > 1 or size(parts[0] + " · …") <= NOTE_LIMIT:
        return " · ".join(parts) + " · …"
    return cut_to(note, NOTE_LIMIT - 1) + "…"


# ---------- entry ----------

ROOT_FOLDERS = {"tmp", "etc", "usr", "var", "opt", "home", "users", "bin", "dev", "mnt", "private", "volumes"}


def typed_command(prompt, installed=None):
    """A slash command typed on purpose: /name at the start, when name is an installed
    skill or command, or else when /name is no common root folder and no file or folder
    at the root of this disk (/tmp is full, /etc/hosts)."""
    m = SLASH_COMMAND.match(prompt)
    if not m:
        return False
    name = m.group(1).lower()
    if name in BUILT_IN or name in (catalog.names() if installed is None else installed):
        return True
    return name not in ROOT_FOLDERS and not os.path.exists("/" + m.group(1))


def baton_on():
    """Is the baton plugin installed and enabled for this chat?"""
    try:
        return any(name == "baton" for name, _path in catalog.enabled_plugins(catalog.active_config_dir()))
    except Exception:
        return False


def emit(event, context, user_message=None):
    """Print the hook answer; the whole JSON stays within LIMIT characters."""
    out = {"hookSpecificOutput": {"hookEventName": event, "additionalContext": context}}
    if user_message:
        out["systemMessage"] = cut_note(user_message)
    over = len(json.dumps(out, ensure_ascii=False)) - LIMIT
    if over > 0:  # only if a guess above was wrong: better a cut context than none
        out["hookSpecificOutput"]["additionalContext"] = cut_to(context, size(context) - over)
    print(json.dumps(out, ensure_ascii=False))


def main():
    utf8_stdio()
    try:
        data = json.load(sys.stdin)
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        return
    try:
        debug(data)
    except (OSError, TypeError, ValueError):
        pass
    if data.get("agent_id") or is_headless() or not setting("passive"):
        return  # nobody to ask, a subagent, or switched off
    event = data.get("hook_event_name", "")
    broken = health.check_hook(data)  # a Claude Code update broke something signpost relies on: tell once
    if event == "PostToolUse":
        if data.get("tool_name") == "AskUserQuestion":
            learn(data)
        if broken:
            print(json.dumps({"systemMessage": cut_note(MARK + ": " + broken)}, ensure_ascii=False))
        return
    if event == "SessionStart":
        text, notes = session_context()
        note = None
        if broken:  # first and alone at the front, so a cut never drops it; it names /signpost doctor itself
            note = MARK + ": " + " · ".join([broken] + notes)
        elif data.get("source") == "startup":
            note = " · ".join([MARK + " " + message("on")] + notes)
        elif notes:  # resume, clear, compact, fork: notes only, such as a new skill seen once
            note = MARK + ": " + " · ".join(notes)
        emit("SessionStart", text, note)
    elif event == "UserPromptSubmit":
        prompt = str(data.get("prompt") or "").strip()
        try:
            learn_from_text(prompt, data.get("transcript_path"))
        except Exception:  # learning must never cost the line
            pass
        note = MARK + ": " + broken if broken else None
        if (typed_command(prompt) or prompt.lower().strip(".!?,;。！？，¡¿… ") in TRIVIAL
                or SYSTEM_TEXT.search(prompt)):
            if note:
                print(json.dumps({"systemMessage": cut_note(note)}, ensure_ascii=False))
            return  # a command typed on purpose, a one-word reply, or text the system sent
        big = big_chat_note(data.get("session_id"), context_tokens(data.get("transcript_path")))
        if big and baton_on():
            big = None  # baton reminds of the handover by its own measure: one reminder, not two
        line = NUDGE + (big or "")
        emit("UserPromptSubmit", line, note)

if __name__ == "__main__":
    try:
        main()
    except Exception:  # a hook must never break the user's session
        pass
