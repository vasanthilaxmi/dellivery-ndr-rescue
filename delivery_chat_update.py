"""Incremental delivery chat fixes for the direct Groq version.
Preview from your project root with --diff. Use --apply to back up and install.
Only matching backend sections are edited. No database or frontend changes.
"""
import argparse
import difflib
import os
from pathlib import Path
import shutil
import sys
import tempfile


EDITS = {
    'backend/slots.py': [
        (r'''def language(text, fallback):
    if fallback in WORDS and (
        yes(text)
        or re.fullmatch(r"\d{4}-\d{2}-\d{2} (morning|afternoon|evening)", text.lower())
    ):
        return fallback
    if re.search("[஀-௿]", text):
        return "ta"
    if re.search("[ऀ-ॿ]", text):
        return "hi"''',
         r'''# Only normalize delivery vocabulary for local scheduling. Unknown words stay unknown.
_TAMIL_ROMAN = {
    "innaiku": "today", "inniku": "today", "naalai": "tomorrow",
    "naalaiku": "tomorrow", "naalaikku": "tomorrow", "nalaiku": "tomorrow",
    "naalanniku": "day after tomorrow", "naalannikku": "day after tomorrow",
    "naalanniki": "day after tomorrow", "kaalai": "morning", "kaalaila": "morning",
    "madhiyam": "afternoon", "mathiyam": "afternoon", "maalai": "evening",
    "maalaila": "evening", "anuppunga": "send", "vendam": "not", "venam": "not",
}
_HINGLISH = {
    "kl": "kal", "prso": "parso", "prson": "parson", "sham": "shaam",
    "nhi": "nahi", "nahin": "nahi", "bhjna": "bhejna", "bjna": "bhejna",
}
_TERMS = {**_TAMIL_ROMAN, **_HINGLISH}


def roman_tamil(text):
    return any(w in _TAMIL_ROMAN for w in re.findall(r"\b[a-z]+\b", text.lower()))


def scheduling_words(text):
    return re.sub(r"\b[a-z]+\b", lambda m: _TERMS.get(m[0], m[0]), text.casefold())


def language(text, fallback):
    # An explicit script change also applies on the confirmation turn.
    if re.search("[஀-௿]", text):
        return "ta"
    if re.search("[ऀ-ॿ]", text):
        return "hi"
    if fallback in WORDS and (
        yes(text)
        or re.fullmatch(r"\d{4}-\d{2}-\d{2} (morning|afternoon|evening)", text.lower())
    ):
        return fallback
    if roman_tamil(text):
        return "ta"
    if any(w in _HINGLISH for w in re.findall(r"\b[a-z]+\b", text.lower())):
        return "hinglish"'''),
        (r'''    text = text.casefold()
    # Ignore a past absence''',
         r'''    text = scheduling_words(text)
    # A rejected day is not a candidate. Require an explicit replacement day.
    relative = r"(?:day after tomorrow|today|tomorrow|aaj|kal|parson?)"
    text = re.sub(
        rf"^(?:(?:bhai|please)[ ,]+)?{relative}\s+(?:nahi|not)[ ,;:]+(?={relative}\b)",
        "", text, count=1,
    )
    # Ignore a past absence'''),
        (r'''        latest = max(available_days(current)).isoformat()
        limits = {
            "en": "The latest available delivery date is {last}. Which day and slot would you like? Sundays are unavailable.",
            "hinglish": "Aakhri delivery date {last} hai. Sunday chhodkar kaunsa din aur slot chahiye?",
            "hi": "आखिरी उपलब्ध तारीख {last} है। रविवार छोड़कर कौन सा दिन और समय चाहिए?",
            "ta": "கடைசி டெலிவரி தேதி {last}. ஞாயிறு தவிர எந்த நாள் மற்றும் நேரம் வேண்டும்?",
        }
        return limits[lang].format(last=latest)
''',
         r'''        return limit_reply(lang, current)
'''),
        (r'''def reply(lang, index, payload=None):''',
         r'''def limit_reply(lang, current):
    latest = max(available_days(current)).isoformat()
    limits = {
        "en": "The latest available delivery date is {last}. Which day and slot would you like? Sundays are unavailable.",
        "hinglish": "Aakhri delivery date {last} hai. Sunday chhodkar kaunsa din aur slot chahiye?",
        "hi": "आखिरी उपलब्ध तारीख {last} है। रविवार छोड़कर कौन सा दिन और समय चाहिए?",
        "ta": "கடைசி டெலிவரி தேதி {last}. ஞாயிறு தவிர எந்த நாள் மற்றும் நேரம் வேண்டும்?",
    }
    return limits[lang].format(last=latest)


def reply(lang, index, payload=None):'''),
    ],
    'backend/conversation.py': [
        (r'''    value = text.casefold().strip(" .,!?।")''',
         r'''    value = slots.scheduling_words(text).strip(" .,!?।")'''),
        (r'''    if kind in ("no_promise", "close_politely", "review"):''',
         r'''    if kind == "close_politely":
        # Unrelated abuse still closes the chat. Never turn abuse into consent.
        request = re.sub(r"\b(?:idiots?|useless|stupid|pagal|bekaar)\b", " ", value).strip(" ,.!?")
        if (dialogue.intent(request) is None
                and re.search(r"\b(?:deliver|send|reschedule|bhej\w*|anuppunga)\b|भेज|அனுப்ப", request)
                and slots.parse_request(request, slots.today())[0]):
            return None, request
    if kind in ("no_promise", "close_politely", "review"):'''),
    ],
    'backend/dialogue.py': [
        (r'''    return bool(
        re.fullmatch(
            r"(?:stop''',
         r'''    text = " ".join(text.casefold().split())
    if re.fullmatch(
        r"(?:please )?(?:(?:messages?|msgs?) (?:mat bhej(?:o|na|iye)?|bhejna band karo)|"
        r"(?:don['’]?t|do not) (?:message me|send (?:me )?(?:any more )?messages)|"
        r"(?:मैसेज|संदेश) (?:मत भेज(?:ो|ना|ें)|भेजना बंद करो)|"
        r"(?:மெசேஜ்|செய்தி) அனுப்பாதீ(?:ங்க|ர்கள்)|(?:message|msg) anuppatheenga)"
        r"(?: please)?[.!। ]*", text
    ):
        return True
    return bool(
        re.fullmatch(
            r"(?:stop'''),
        (r'''    "review": (''',
         r'''    "short_text": (
        "Please send a short text describing what you need for this delivery.",
        "Delivery ke liye kya chahiye? Chhote message mein batayein.",
        "डिलीवरी के लिए क्या चाहिए? छोटा संदेश लिखें।",
        "டெலிவரிக்கு என்ன உதவி வேண்டும்? சுருக்கமாக எழுதுங்கள்.",
    ),
    "review": ('''),
        (r'''    if re.search(r"refund|discount''',
         r'''    if re.search(r"(?:கேன்சல்|கேன்செல்|ரத்து|திருப்பி|\bcancel\b).*(?:வேண்டாம்|பண்ணாத|செய்யாத|அனுப்பாத)", s):
        return "redirect"
    if re.search(r"refund|discount'''),
        (r'''|திருப்பி|ரத்து|ஆர்டர் செய்யவில்லை''',
         r'''|திருப்பி|ரத்து|கேன்சல்|கேன்செல்|ஆர்டர் செய்யவில்லை'''),
        (r'''def completed(lang, kind, payload, shipment):''',
         r'''def schedule_text(db, chat, lang, payload, default, *, completed=False):
    if lang != "ta":
        return default
    # A short yes may follow the slot request. Explicit Tamil script takes priority.
    rows = db.execute(
        """SELECT body FROM messages WHERE conversation_id=%s AND sender='customer'
           ORDER BY id DESC LIMIT 3""", (chat,),
    ).fetchall()
    for (text,) in rows:
        if re.search("[஀-௿]", text):
            break
        if slots.roman_tamil(text):
            window = ("kaalai", "madhiyam", "maalai")[slots.SLOTS.index(payload["slot"])]
            when = f"{payload['date']} {window}"
            if completed:
                return f"{when} delivery urudhi seiyyappattadhu."
            return f"{when} delivery seiyalama? Urudhi seiya 'sari' endru sollunga."
        if not slots.yes(text):
            break
    return default


def completed(lang, kind, payload, shipment):'''),
    ],
    'backend/main.py': [
        (r'''            prompt = dialogue.prompt(c["language"], kind, payload)
            if followup:''',
         r'''            prompt = dialogue.prompt(c["language"], kind, payload)
            if kind == "reattempt":
                prompt = dialogue.schedule_text(db, c["id"], c["language"], payload, prompt)
            if followup:'''),
        (r'''                return say(db, chat, slots.reply(lang, 3))
            if action == "reschedule"''',
         r'''                return say(db, chat, slots.limit_reply(lang, current))
            if action == "reschedule"'''),
        (r'''                and re.fullmatch(r"(no|nahi|नहीं|இல்லை)[.! ]*", text, re.I)):''',
         r'''                and re.fullmatch(r"(no|nahi|nhi|nahin|vendam|venam|नहीं|இல்லை|வேண்டாம்)[.! ]*", text, re.I)):'''),
        (r'''class Message(BaseModel):
    text: str = Field(min_length=1, max_length=1000)''',
         r'''class Message(BaseModel):
    # Bounded input for a clarification. Only 1–1000 characters reach intent parsing.
    text: str = Field(max_length=8192)'''),
        (r'''        if not text or (msg.external_id is not None and not msg.external_id.strip()):
            raise HTTPException(422, "Enter a message and valid ID.")
        stop = dialogue.stop(text)
        with database() as db:''',
         r'''        if msg.external_id is not None and not msg.external_id.strip():
            raise HTTPException(422, "Enter a valid message ID.")
        stop = dialogue.stop(text)
        unclear = not stop and (
            len(msg.text) > 1000 or "\x00" in text or not any(ch.isalnum() for ch in text)
        )
        if unclear and (not text or len(msg.text) > 1000 or "\x00" in text):
            text = "[Empty or unsupported message]"
        with database() as db, jobs.incoming_reply(db, chat):'''),
        (r'''            code = address.pin(text)
            available = False
            if (
                not stop''',
         r'''            private = not stop and not unclear and delivery_tools.other_shipment(text)
            code = "" if private or unclear else address.pin(text)
            available = False
            if (
                not stop and not unclear and not private'''),
        (r'''                    if suggestion is not None:
                        # The insert trigger''',
         r'''                    if private or unclear:
                        if private:
                            msg_lang = slots.language(text, c["language"])
                            return say(db, chat, delivery_tools.render("private", msg_lang, slots.today()))
                        return say(db, chat, dialogue.line(c["language"], "short_text"))
                    if suggestion is not None:
                        # The insert trigger'''),
        (r'''                    r"\b(no|nahi|change|wrong|cancel|instead|not|different)\b|नहीं|இல்லை|\d",''',
         r'''                    r"\b(no|nahi|nhi|nahin|vendam|venam|change|wrong|cancel|instead|not|different)\b|नहीं|இல்லை|வேண்டாம்|\d",'''),
        (r'''from . import delivery_ai
''',
         r'''from . import delivery_ai, delivery_tools
'''),
    ],
    'backend/recovery.py': [
        (r'''                body = dialogue.completed(row[0], kind, a["payload"], shipment)
                if kind == "address":''',
         r'''                body = dialogue.completed(row[0], kind, a["payload"], shipment)
                if kind == "reattempt":
                    body = dialogue.schedule_text(db, a["conversation_id"], row[0], a["payload"], body, completed=True)
                if kind == "address":'''),
    ],
    'backend/delivery_ai.py': [
        (r'''    kind, _ = conv.classify(text)
    if kind in''',
         r'''    kind, request = conv.classify(text)
    # Keep factual questions on the read-only path, even for an unavailable date.
    day = slots.parse_request(request, today)[0] if kind is None else None
    unavailable = day is not None and not slots.allowed(day, today)
    if unavailable and not (text.endswith("?") or re.match(
            r"^(?:can|could|do|does|is|are|will|when|why|which|what)\b", text, re.I)):
        return None
    if kind in'''),
        (r'''date, or prepaid from lack of cash alone. reject withdraws an outstanding change.''',
         r'''date, or prepaid from lack of cash alone. reject withdraws an outstanding change.
A request to send the parcel back is a return even if a slot was proposed.
Distinguish refusing the parcel from refusing a time. If unclear, ask which one.
For a rejected day followed by a replacement, extract only the replacement.
Treat Tamil written in Latin letters as ta. Preserve the script in questions.'''),
        (r'''    safe = [w if w in _PUBLIC or w in (",", "?", "!") else "[hidden]" for w in words]''',
         r'''    # Canonical spellings still have to pass the same public vocabulary check.
    aliases = {"bjna": "bhejna", "bhjna": "bhejna", "chahiya": "chahiye",
               "chahie": "chahiye", "muje": "mujhe", "kardho": "kardo"}
    words = [aliases.get(w, w) for w in words]
    safe = [w if w in _PUBLIC or w in (",", "?", "!") else "[hidden]" for w in words]'''),
        (r'''    if read_only:
        return local_fallback()
    if "[hidden]" in safe''',
         r'''    if unavailable:
        return None
    if read_only:
        return local_fallback()
    if "[hidden]" in safe'''),
        (r'''    else:
        safe = outbound(text)
    if not safe:''',
         r'''    else:
        # A mild insult is irrelevant to an otherwise clear delivery instruction.
        clean_request = kind is None and dialogue.intent(text) == "close_politely"
        safe = outbound(request if clean_request else text)
    if not safe:'''),
    ],
    'backend/jobs.py': [
        (r'''from contextlib import asynccontextmanager
''',
         r'''from contextlib import asynccontextmanager, contextmanager
'''),
        (r'''def timers(db):''',
         r'''@contextmanager
def incoming_reply(db, chat):
    # Shared session marker, separate from the contact/row locks. The timer
    # never waits on it. No database transaction is held open during HTTP.
    db.execute("SELECT pg_advisory_lock_shared(7319, hashtext(%s::text))", (chat,))
    try:
        yield
    finally:
        db.execute("SELECT pg_advisory_unlock_shared(7319, hashtext(%s::text))", (chat,))


def timers(db):'''),
        (r'''            if db.execute(
                "SELECT 1 FROM reminders_ready WHERE conversation_id=%s", (chat,)''',
         r'''            # A reply may already be queued behind the worker's contact lock.
            if not db.execute(
                "SELECT pg_try_advisory_xact_lock(7319, hashtext(%s::text))", (chat,)
            ).fetchone()[0]:
                continue
            if db.execute(
                "SELECT 1 FROM reminders_ready WHERE conversation_id=%s", (chat,)'''),
    ],
}


def plan():
    if not Path("backend/delivery_tools.py").is_file():
        raise ValueError("This update needs the direct Groq integration in the project root.")
    changes = []
    for filename, edits in EDITS.items():
        path = Path(filename)
        if not path.is_file() or path.is_symlink() or path.parent.is_symlink():
            raise ValueError(f"Expected a regular file at {filename}. Run from the project root.")
        raw = path.read_bytes()
        codec = "utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8"
        old = raw.decode(codec)
        nl = "\r\n" if "\r\n" in old else "\n"
        if "\n" in old.replace(nl,"") or "\r" in old.replace(nl,""):
            raise ValueError(f"Mixed line endings in {filename}. No changes made.")
        text = old.replace(nl, "\n")
        for before, after in edits:
            if text.count(after) == 1:
                continue
            if text.count(before) != 1 or after in text:
                raise ValueError(f"Unexpected code in {filename} near {before.splitlines()[0].strip()}. No changes made.")
            text = text.replace(before, after, 1)
        if path.suffix == ".py":
            compile(text, filename, "exec")
        result = text.replace("\n", nl).encode(codec)
        if result != raw:
            changes.append((path, raw, result))
    return changes


def install(changes):
    backup = Path(tempfile.mkdtemp(prefix="Dellivery-chat-backup-", dir=Path.cwd().parent))
    print("Backup:", backup)
    saved, staged = [], []
    try:
        for path, before, after in changes:
            dest = backup / path
            dest.parent.mkdir(exist_ok=True)
            dest.write_bytes(before)
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
                staged.append((path, Path(f.name), before, after))
                f.write(after)
            shutil.copymode(path, f.name)
        for path, tmp, before, after in staged:
            if path.is_symlink() or path.read_bytes() != before:
                raise ValueError(f"{path} changed during update. Preview again.")
            os.replace(tmp, path)
            saved.append((path, after))
    except BaseException:
        for path, after in reversed(saved):
            if path.read_bytes() == after:
                shutil.copyfile(backup / path, path)
        raise
    finally:
        for _, tmp, _, _ in staged:
            tmp.unlink(missing_ok=True)
    print("Applied. Restart Uvicorn and refresh your browser.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--diff", action="store_true", help="Print the exact edits.")
    parser.add_argument("--apply", action="store_true", help="Back up and apply changes.")
    opts = parser.parse_args()
    if opts.diff and opts.apply:
        parser.error("Use --diff and --apply separately.")
    changes = plan()
    if not changes:
        print("Already installed. No changes made.")
        return
    for path, before, after in changes:
        print("Edit", path)
        if opts.diff:
            for line in difflib.unified_diff(before.decode("utf-8-sig").splitlines(),
                                             after.decode("utf-8-sig").splitlines(),
                                             str(path), str(path), lineterm=""):
                print(line)
    if opts.apply:
        install(changes)
    else:
        print("Preview only. No changes made.")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
    try:
        main()
    except (ValueError, OSError, SyntaxError) as exc:
        sys.exit("Stopped. " + str(exc))
