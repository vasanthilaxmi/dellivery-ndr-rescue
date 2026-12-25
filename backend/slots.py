"""Deterministic pilot vocabulary for re-attempts. No model or external calls."""

import calendar
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
SLOTS = ("morning", "afternoon", "evening")
WORDS = {
    "en": ("morning", "afternoon", "evening"),
    "hinglish": ("subah", "dopahar", "shaam"),
    "hi": ("सुबह", "दोपहर", "शाम"),
    "ta": ("காலை", "மதியம்", "மாலை"),
}
TEXT = {
    "en": (
        "We couldn’t reach you for your delivery. Which day and slot work for you?",
        "Does {day}, {slot} work? Reply Yes to confirm, or send a different day and slot.",
        "Delivery rescheduled for {day}, {slot}.",
        "Please choose today or the next three days, excluding Sundays. Pick morning, afternoon or evening.",
        "Your request is being checked. The booking is not confirmed yet.",
        "That slot is already booked. No new booking was made.",
        "Please send a day and slot, such as “tomorrow evening”.",
    ),
    "hinglish": (
        "Delivery ke waqt aapse baat nahi ho paayi. Kaunsa din aur slot chahiye?",
        "{day} ko {slot} ki delivery confirm karoon? Haan likhein ya naya slot bhejein.",
        "{day} ko {slot} ki delivery reschedule ho gayi hai.",
        "Aaj ya agle 3 din mein se Sunday chhodkar subah, dopahar ya shaam chunein.",
        "Request check ho rahi hai. Abhi booking confirm nahi hui hai.",
        "Slot pehle hi book ho chuka hai. Nayi booking nahi ki gayi.",
        "Din aur slot bhejein, jaise “kal shaam”.",
    ),
    "hi": (
        "डिलीवरी के समय आपसे संपर्क नहीं हो पाया। किस दिन और समय डिलीवरी चाहिए?",
        "{day} को {slot} में डिलीवरी पक्की करूँ? हाँ लिखें या दूसरा समय बताएं।",
        "{day} को {slot} की डिलीवरी तय हो गई है।",
        "आज या अगले तीन दिनों में रविवार छोड़कर सुबह, दोपहर या शाम चुनें।",
        "अनुरोध की जाँच हो रही है। बुकिंग अभी पक्की नहीं हुई है।",
        "यह समय पहले ही बुक है। नई बुकिंग नहीं हुई।",
        "दिन और समय बताएं, जैसे “कल शाम”।",
    ),
    "ta": (
        "டெலிவரி நேரத்தில் உங்களைத் தொடர்பு கொள்ள முடியவில்லை. எந்த நாள், நேரம் வசதி?",
        "{day} {slot} டெலிவரியை உறுதி செய்யலாமா? ஆம் என எழுதவும் அல்லது வேறு நேரம் தெரிவிக்கவும்.",
        "{day} {slot} டெலிவரி உறுதி செய்யப்பட்டது.",
        "இன்று முதல் அடுத்த மூன்று நாட்களுக்குள் ஞாயிறு தவிர காலை, மதியம் அல்லது மாலை தேர்வு செய்யவும்.",
        "கோரிக்கை சரிபார்க்கப்படுகிறது. இன்னும் உறுதி செய்யப்படவில்லை.",
        "ஏற்கனவே பதிவு செய்யப்பட்டது. புதிய பதிவு எதுவும் இல்லை.",
        "நாள் மற்றும் நேரத்தை தெரிவிக்கவும். உதாரணம் “நாளை மாலை”.",
    ),
}


def today():
    return datetime.now(IST).date()


def allowed(day, current):
    return current <= day <= current + timedelta(days=3) and day.weekday() != 6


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


# Only normalize delivery vocabulary for local scheduling. Unknown words stay unknown.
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
        return "hinglish"
    if re.search(
        r"\b(kal|parso[n]?|aaj|haan?|subah|shaam|dopahar|karo|hai|chahiye|nahi|bhej|galat)\b",
        text.lower(),
    ):
        return "hinglish"
    if re.search(r"\b(tomorrow|today|morning|evening|afternoon)\b", text.lower()):
        return "en"
    return fallback if fallback in WORDS else "en"


def yes(text):
    return text.casefold().strip(" .!।,✅👍") in {
        "ok",
        "okay",
        "ok sure",
        "yes ok",
        "go ahead",
        "confirm it",
        "sure",
        "yes confirm",
        "yep",
        "please do",
        "theek hai",
        "thik hai",
        "theek hy",
        "sari",
        "seri",
        "சரி",
        "சரி தான்",
        "ठीक है",
        "जी हाँ",
        "जी हां",
        "ठीक",
        "हाँ जी",
        "ha",
        "ji haan",
        "haan ji",
        "yes",
        "yes, correct",
        "yes correct",
        "yes please",
        "confirm",
        "yes, please",
        "haan",
        "han",
        "haan sahi hai",
        "हाँ",
        "हां",
        "हाँ, सही है",
        "ஆம்",
        "ஆம், சரி",
    }


def explicit_booking(text, current):
    """Only a complete affirmative scheduling instruction can stand on its own."""
    normalized = " ".join(text.casefold().split())
    if not re.fullmatch(
        r"(?:yes|confirm)(?:, *| )(?:today|tomorrow|day after tomorrow|\d{4}-\d{2}-\d{2}) "
        r"(?:morning|afternoon|evening)[.!]?",
        normalized,
    ):
        return None
    return parse_slot(normalized, current)


def booking_payload(choice):
    day, window = choice
    return {"date": day.isoformat(), "slot": window, "note": "Customer confirmed chat slot"}


def parse_slot(text, current):
    """Booking callers still require a complete day and time slot."""
    day, window = parse_request(text, current)
    return (day, window) if day and window else None


def parse_request(text, current):
    """Keep a recognized day even when the slot is missing or ambiguous."""
    text = scheduling_words(text)
    # A rejected day is not a candidate. Require an explicit replacement day.
    relative = r"(?:day after tomorrow|today|tomorrow|aaj|kal|parson?)"
    text = re.sub(
        rf"^(?:(?:bhai|please)[ ,]+)?{relative}\s+(?:nahi|not)[ ,;:]+(?={relative}\b)",
        "", text, count=1,
    )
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
        return limit_reply(lang, current)
    if (vague or next_week) and not (day and window):
        return reply(lang, 6)
    return None


def limit_reply(lang, current):
    latest = max(available_days(current)).isoformat()
    limits = {
        "en": "The latest available delivery date is {last}. Which day and slot would you like? Sundays are unavailable.",
        "hinglish": "Aakhri delivery date {last} hai. Sunday chhodkar kaunsa din aur slot chahiye?",
        "hi": "आखिरी उपलब्ध तारीख {last} है। रविवार छोड़कर कौन सा दिन और समय चाहिए?",
        "ta": "கடைசி டெலிவரி தேதி {last}. ஞாயிறு தவிர எந்த நாள் மற்றும் நேரம் வேண்டும்?",
    }
    return limits[lang].format(last=latest)


def reply(lang, index, payload=None):
    if not payload:
        return TEXT[lang][index]
    return TEXT[lang][index].format(
        day=payload["date"], slot=WORDS[lang][SLOTS.index(payload["slot"])]
    )
