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


def language(text, fallback):
    if fallback in WORDS and (
        yes(text)
        or re.fullmatch(r"\d{4}-\d{2}-\d{2} (morning|afternoon|evening)", text.lower())
    ):
        return fallback
    if re.search("[஀-௿]", text):
        return "ta"
    if re.search("[ऀ-ॿ]", text):
        return "hi"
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


def reply(lang, index, payload=None):
    if not payload:
        return TEXT[lang][index]
    return TEXT[lang][index].format(
        day=payload["date"], slot=WORDS[lang][SLOTS.index(payload["slot"])]
    )
