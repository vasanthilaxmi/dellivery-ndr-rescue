"""Apply Dellivery DATE-01 (when missing), DATE-02 and DATE-04 locally.

Run beside backend with Python 3.11+. Default mode reads and validates only.
Use --diff for a preview, --apply for backups and edits.
Only backend/main.py and backend/slots.py can be edited. No database or network
is used by this tool. Run the separate project checklist for API verification.
"""
import argparse
import ast
import difflib
import os
import shutil
import tempfile
from pathlib import Path

SUNDAY = r'''
def available_days(current):
    """Use the same dates for chat and quick buttons. Default to the next delivery day."""
    candidates = (current + timedelta(days=i) for i in (1, 2, 3, 0))
    return [day for day in candidates if allowed(day, current)]


def sunday_reply(lang, current):
    dates = sorted(available_days(current))
    options = ", ".join(
        f"{day:%A} {day.isoformat()}" if lang in ("en", "hinglish") else day.isoformat()
        for day in dates
    )
    templates = {
        "en": "We don’t deliver on Sundays. Available dates are {days}. Which date and time slot would you like?",
        "hinglish": "Sunday ko delivery nahi hoti. Inmein se ek din chunein — {days}. Saath mein subah, dopahar ya shaam batayein.",
        "hi": "रविवार को डिलीवरी नहीं होती। इन तारीखों में से एक चुनें — {days}। साथ में सुबह, दोपहर या शाम बताएं।",
        "ta": "ஞாயிற்றுக்கிழமை டெலிவரி இல்லை. {days} ஆகிய தேதிகளில் ஒன்றைத் தேர்ந்தெடுத்து காலை, மதியம் அல்லது மாலை என நேரத்தையும் சொல்லுங்கள்.",
    }
    return templates[lang].format(days=options)
'''.strip('\n')

QUESTION = r'''
def date_question(text, day, window, current, lang):
    """Ask for clarification without proposing or writing a substitute date."""
    if day and day.weekday() == 6:
        return sunday_reply(lang, current)

    next_week = re.search(r"\bnext\s+week\b", text, re.I)
    vague = re.search(
        r"\b(?:any\s*time|any day|whenever|kabhi bhi|kisi bhi din)\b"
        r"|कभी भी|எப்போது வேண்டுமானாலும்",
        text, re.I,
    )
    outside = day and not allowed(day, current)
    if outside or (next_week and not day):
        latest = max(available_days(current)).isoformat()
        limits = {
            "en": "The latest available delivery date is {last}. Which day and slot would you like? Sundays are unavailable.",
            "hinglish": "Aakhri delivery date {last} hai. Sunday chhodkar kaunsa din aur slot chahiye?",
            "hi": "आखिरी उपलब्ध तारीख {last} है। रविवार छोड़कर कौन सा दिन और समय चाहिए?",
            "ta": "கடைசி டெலிவரி தேதி {last}. ஞாயிறு தவிர எந்த நாள் மற்றும் நேரம் வேண்டும்?",
        }
        return limits[lang].format(last=latest)
    if (vague or next_week) and not (day and window):
        return reply(lang, 6)
    return None
'''.strip('\n')

BASE_SLOT = r'''
def parse_slot(text, current):
    text = text.casefold()
    # Ignore a past absence when the customer goes on to request a new slot.
    text = re.sub(r"\bnahi\s+(tha|thi|the)\b", "", text)
    # Only strip a standalone correction. "Nahi, parso shaam" replaces the old slot.
    text = re.sub(r"^(?:no|nahi|nahin|नहीं|இல்லை)\s*[,，:]\s*", "", text)
    if re.search(r"\b(no|not|never|cancel|don't|nahi|mat)\b|नहीं|வேண்டாம்", text):
        return None
    hits = {
        SLOTS[i]
        for words in WORDS.values()
        for i, w in enumerate(words)
        if re.search(r"(?<![a-z])" + w + r"(?![a-z])", text)
    }
    if len(hits) != 1:
        return None
    days = set()
    for i, weekday in enumerate(calendar.day_name):
        if re.search(r"\b(?:" + weekday.lower() + "|" + weekday[:3].lower() + r")\b", text):
            days.add(current + timedelta(days=(i - current.weekday()) % 7))
    months = {
        name.lower(): i
        for seq in (calendar.month_name, calendar.month_abbr)
        for i, name in enumerate(seq)
        if i
    }
    for d, m, y in re.findall(
        r"\b(\d{1,2})(?:st|nd|rd|th)?[ -]+([a-z]{3,9})\b(?:,?\s+(\d{4}))?", text
    ):
        if m in months:
            year = int(y) if y else current.year + int(current.month == 12 and months[m] == 1)
            try:
                days.add(date(year, months[m], int(d)))
            except ValueError:
                return None
    for value in re.findall(r"\b\d{4}-\d{2}-\d{2}\b", text):
        try:
            days.add(date.fromisoformat(value))
        except ValueError:
            return None
    for delta, pattern in [
        (2, r"day after tomorrow|\bparson?\b|परसों|நாளை மறுநாள்"),
        (1, r"\btomorrow\b|\bkal\b|कल|நாளை"),
        (0, r"\btoday\b|\baaj\b|आज|இன்று"),
    ]:
        if re.search(pattern, text):
            days.add(current + timedelta(days=delta))
            text = re.sub(pattern, " ", text)
    if len(days) != 1:
        return None
    return days.pop(), hits.pop()
'''.strip('\n')

DATE_SLOT = r'''
def parse_slot(text, current):
    """Booking callers still require a complete day and time slot."""
    day, window = parse_request(text, current)
    return (day, window) if day and window else None


def parse_request(text, current):
    """Keep a recognized day even when the slot is missing or ambiguous."""
    text = text.casefold()
    # Ignore a past absence when the customer goes on to request a new slot.
    text = re.sub(r"\bnahi\s+(tha|thi|the)\b", "", text)
    # Only strip a standalone correction. "Nahi, parso shaam" replaces the old slot.
    text = re.sub(r"^(?:no|nahi|nahin|नहीं|இல்லை)\s*[,，:]\s*", "", text)
    if re.search(r"\b(no|not|never|cancel|don't|nahi|mat)\b|नहीं|வேண்டாம்", text):
        return None, None
    hits = {
        SLOTS[i]
        for words in WORDS.values()
        for i, w in enumerate(words)
        if re.search(r"(?<![a-z])" + w + r"(?![a-z])", text)
    }
    window = hits.pop() if len(hits) == 1 else None
    days = set()
    sunday = r"\braviva{1,2}r\b|रविवार|इतवार|ஞாயிறு|ஞாயிற்றுக்கிழமை"
    if re.search(sunday, text):
        days.add(current + timedelta(days=(6 - current.weekday()) % 7))
        text = re.sub(sunday, " ", text)
    for i, weekday in enumerate(calendar.day_name):
        pattern = r"\b(?:" + weekday.lower() + "|" + weekday[:3].lower() + r")\b"
        if re.search(pattern, text):
            days.add(current + timedelta(days=(i - current.weekday()) % 7))
            text = re.sub(pattern, " ", text)
    months = {
        name.lower(): i
        for seq in (calendar.month_name, calendar.month_abbr)
        for i, name in enumerate(seq)
        if i
    }
    named_date = r"\b(\d{1,2})(?:st|nd|rd|th)?[ -]+([a-z]{3,9})\b(?:,?\s+(\d{4}))?"
    for match in re.finditer(named_date, text):
        d, m, y = match.groups()
        if m in months:
            year = int(y) if y else current.year + int(current.month == 12 and months[m] == 1)
            try:
                days.add(date(year, months[m], int(d)))
                text = text.replace(match.group(), " ")
            except ValueError:
                return None, None
    for value in re.findall(r"\b\d{4}-\d{2}-\d{2}\b", text):
        try:
            days.add(date.fromisoformat(value))
            text = text.replace(value, " ")
        except ValueError:
            return None, None
    for delta, pattern in [
        (2, r"day after tomorrow|\bparson?\b|परसों|நாளை மறுநாள்"),
        (1, r"\btomorrow\b|\bkal\b|कल|நாளை"),
        (0, r"\btoday\b|\baaj\b|आज|இன்று"),
    ]:
        if re.search(pattern, text):
            days.add(current + timedelta(days=delta))
            text = re.sub(pattern, " ", text)
    if len(days) != 1:
        return None, None
    # A date in an unrelated question is not a scheduling instruction.
    # Date expressions have been removed, so a bare date leaves no words.
    if (
        not hits
        and not window
        and text.strip(" .,!?।")
        not in {
            "",
            "please",
            "on",
            "for",
            "instead",
            "can we do",
            "works for me",
            "ko",
            "को",
            "पर",
        }
        and not re.search(
            r"\b(deliver|delivery|send|bring|reschedule|schedule|book|bhej\w*|chahiye)\b"
            r"|भेज|डिलीवरी|டெலிவரி|அனுப்ப",
            text,
        )
    ):
        return None, None
    return days.pop(), window
'''.strip('\n')

WEEKDAY_OLD = r'''
    for i, weekday in enumerate(calendar.day_name):
        pattern = r"\b(?:" + weekday.lower() + "|" + weekday[:3].lower() + r")\b"
        if re.search(pattern, text):
            days.add(current + timedelta(days=(i - current.weekday()) % 7))
            text = re.sub(pattern, " ", text)
'''.strip('\n')

WEEKDAY_NEW = r'''
    # Monday starts the next calendar week, even if the requested day
    # would occur sooner in the current week.
    next_week = bool(re.search(r"\bnext\s+week\b", text))
    if next_week:
        text = re.sub(r"\bnext\s+week\b", " ", text)
        week_start = current + timedelta(days=7 - current.weekday())
    matched_weekday = False
    for i, weekday in enumerate(calendar.day_name):
        pattern = r"\b(?:" + weekday.lower() + "|" + weekday[:3].lower() + r")\b"
        if re.search(pattern, text):
            matched_weekday = True
            if next_week:
                days.add(week_start + timedelta(days=i))
            else:
                days.add(current + timedelta(days=(i - current.weekday()) % 7))
            text = re.sub(pattern, " ", text)
    if next_week and not matched_weekday:
        return None, None
'''.strip('\n')

MAIN_OLD = r'''
        choice = slots.parse_slot(text, slots.today())
'''.strip('\n')

MAIN_DATE = r'''
        current = slots.today()
        day, window = slots.parse_request(text, current)
        choice = (day, window) if day and window else None
'''.strip('\n')

MAIN_NEW = r'''
        current = slots.today()
        day, window = slots.parse_request(text, current)
        choice = (day, window) if day and window else None
        if kind is None and (c["state"] != "resolved" or c["outcome"] == "reattempt"):
            question = slots.date_question(text, day, window, current, lang)
            if question:
                if c["proposal_id"]:
                    cancel_proposal(db, c)
                return say(db, chat, question)
'''.strip('\n')

OLD_GUARD = r'''
            if re.search(r"\bnext week\b", text, re.I):
                return say(db, chat, slots.reply(lang, 3))
'''.strip('\n')

OLD_SUNDAY = r'''
        # A Sunday correction must also invalidate any older unconfirmed action.
        if kind is None and day and day.weekday() == 6:
            return say(db, chat, slots.sunday_reply(lang, current))
'''.strip('\n')

def require(ok, message):
    if not ok:
        raise ValueError(message)


def replace_once(source, old, new, label):
    require(source.count(old) == 1, f"Unrecognized {label}. No edits applied.")
    return source.replace(old, new, 1)


def update_slots(s):
    # Keep custom functions outside the date parser, including existing TMS helpers.
    has_sunday = 'def sunday_reply(' in s
    require(has_sunday == ('def available_days(' in s), "Partial DATE-01 helpers.")
    if not has_sunday:
        s = replace_once(s, 'def language(text, fallback):',
                         SUNDAY+'\n\n\ndef language(text, fallback):', 'language anchor')
    if 'def parse_request(' not in s:
        s = replace_once(s, BASE_SLOT, DATE_SLOT, 'parse_slot()')
    if WEEKDAY_NEW not in s:
        require('next_week' not in s, 'Custom next-week parsing found in slots.py.')
        s = replace_once(s, WEEKDAY_OLD, WEEKDAY_NEW, 'weekday logic')
    if 'def date_question(' not in s:
        s = replace_once(s, 'def reply(lang, index, payload=None):',
                         QUESTION+'\n\n\ndef reply(lang, index, payload=None):', 'reply()')
    require(QUESTION in s, 'Custom date_question() found.')
    return s


def update_main(s):
    require('    def cancel_proposal(db, c):' in s, 'Missing cancel_proposal() from the TMS update.')
    require(s.count('    def respond(db, c, text, code, available):') == 1,
            'Could not identify respond().')
    start=s.index('    def respond(db, c, text, code, available):')
    end=s.index('    def turn(', start)
    body=s[start:end]
    if MAIN_NEW not in body:
        require('slots.date_question(' not in body, 'Custom date handling found in respond().')
        previous = MAIN_DATE if 'slots.parse_request(' in body else MAIN_OLD
        body=replace_once(body,previous,MAIN_NEW,'date parsing in respond()')
    # These two checks are now made before the pending proposal branch.
    body=body.replace(OLD_GUARD+'\n','').replace(OLD_SUNDAY+'\n','')
    require('next week' not in body and 'slots.sunday_reply(' not in body,
            'Found another date check in respond(). Please review it first.')
    return s[:start]+body+s[end:]


def load(path):
    require(path.is_file() and not path.is_symlink(), f'Missing or linked file {path}.')
    raw=path.read_bytes()
    plain=raw.decode('utf-8-sig')
    nl='\r\n' if '\r\n' in plain else '\n'
    require('\r' not in plain.replace(nl,'') and '\n' not in plain.replace(nl,''),
            f'Mixed line endings in {path}.')
    text=plain.replace(nl,'\n')
    updated = update_main(text) if path.name == 'main.py' else update_slots(text)
    compile(updated,str(path),'exec')
    data=updated.replace('\n',nl).encode('utf-8-sig' if raw.startswith(b'\xef\xbb\xbf') else 'utf-8')
    return raw,data


def validate(s):
    # Parse without executing any project code.
    tree=ast.parse(s)
    for name in ('parse_request','parse_slot','available_days','sunday_reply','date_question'):
        require(sum(isinstance(n,ast.FunctionDef) and n.name==name for n in tree.body)==1,
                'Missing or duplicate function '+name)


def apply(changes):
    backup=Path(tempfile.mkdtemp(prefix='Dellivery-date-backup-',dir=Path.cwd().parent))
    print('Backup:',backup)
    staged=[]
    done=[]
    try:
        for path,raw,data in changes:
            (backup/path.name).write_bytes(raw)
            with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as tmp:
                staged.append((path,Path(tmp.name),raw,data))
                tmp.write(data)
            shutil.copymode(path,tmp.name)
        for path,tmp,raw,data in staged:
            require(path.read_bytes()==raw,'Concurrent edit detected. Run the preview again.')
            os.replace(tmp,path)
            done.append((path, data))
    except BaseException:
        for path,data in done:
            if path.read_bytes()==data:
                shutil.copy2(backup/path.name,path)
        raise
    finally:
        for _,tmp,_,_ in staged:
            tmp.unlink(missing_ok=True)
    print('Date edits saved. Restart the API if it was running.')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply',action='store_true',help='Back up files and save date changes.')
    parser.add_argument('--diff',action='store_true',help='Display only the proposed edits.')
    args=parser.parse_args()
    root=Path('backend')
    require(root.is_dir() and not root.is_symlink(), 'Run from the folder that contains backend.')
    changes=[]
    for name in ('slots.py','main.py'):
        path=root/name
        raw,data=load(path)
        if name=='slots.py':
            validate(data.decode('utf-8-sig'))
            print('DATE-01:', 'present' if b'def sunday_reply(' in raw else 'will add Sunday handling')
        if raw!=data:
            print(path,'date edits pending')
            changes.append((path,raw,data))
            if args.diff:
                print(''.join(difflib.unified_diff(
                    raw.decode('utf-8-sig').splitlines(True),data.decode('utf-8-sig').splitlines(True),
                    str(path),str(path))))
    if not changes:
        print('Date update already present. No files changed.')
    elif args.apply:
        apply(changes)
    else:
        print('Preview only. No files changed. Use --apply to save.')


if __name__=='__main__':
    try:
        main()
    except (ValueError, SyntaxError, OSError) as error:
        raise SystemExit(str(error))
