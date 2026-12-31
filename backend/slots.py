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
    "te": ("ఉదయం", "మధ్యాహ్నం", "సాయంత్రం"),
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
    "te": (
        "డెలివరీ సమయంలో మిమ్మల్ని సంప్రదించలేకపోయాము. ఏ రోజు మరియు సమయం మీకు అనుకూలంగా ఉంటుంది?",
        "{day} {slot} డెలివరీని నిర్ధారించమంటారా? నిర్ధారించడానికి అవును అని పంపండి లేదా వేరే సమయం చెప్పండి.",
        "{day} {slot} కోసం డెలివరీ రీషెడ్యూల్ చేయబడింది.",
        "ఈరోజు లేదా తర్వాతి మూడు రోజులలో ఆదివారం కాకుండా ఉదయం, మధ్యాహ్నం లేదా సాయంత్రం ఎంచుకోండి.",
        "మీ అభ్యర్థన పరిశీలించబడుతోంది. బుకింగ్ ఇంకా నిర్ధారించబడలేదు.",
        "ఆ స్లాట్ ఇప్పటికే బుక్ అయింది. కొత్త బుకింగ్ చేయబడలేదు.",
        "దయచేసి రోజు మరియు సమయం పంపండి, ఉదాహరణకు “రేపు సాయంత్రం”.",
    ),
}


def today():
    return datetime.now(IST).date()


def allowed(day, current):
    return current <= day <= current + timedelta(days=3) and day.weekday() != 6


# Local pilot windows from clock_window(). These are proposals, not courier capacity.
FLEXIBLE = "any"
WINDOW_STARTS = {"morning": 6, "afternoon": 12, "evening": 17}


def window_started(window):
    return WINDOW_STARTS[window] <= datetime.now(IST).hour


def flexible_window(day, current):
    if not allowed(day, current):
        return None
    return next((slot for slot in SLOTS if day > current or not window_started(slot)), None)


def confirm_flexible(lang, payload):
    template = {
        "en": "To book {day}, {slot}, please reply Yes.",
        "hinglish": "{day} ko {slot} ki booking ke liye Haan likhein.",
        "hi": "{day} को {slot} की बुकिंग के लिए हाँ लिखें।",
        "ta": "{day} {slot} டெலிவரியை உறுதி செய்ய ஆம் என எழுதவும்.",
        "te": "{day} {slot} బుక్ చేయడానికి అవును అని పంపండి.",
    }[lang]
    return template.format(day=payload["date"], slot=WORDS[lang][SLOTS.index(payload["slot"])])


def flexible_question(lang, current, rejected=None):
    options = [day for day in sorted(available_days(current)) if flexible_window(day, current)]
    if rejected == current and allowed(current, current) and current not in options:
        reason = ("All of today’s windows have started.", "Aaj ke sabhi slot shuru ho chuke hain.",
                  "आज के सभी स्लॉट शुरू हो चुके हैं।", "இன்றைய நேரங்கள் அனைத்தும் தொடங்கிவிட்டன.",
                  "ఈరోజు స్లాట్లు అన్నీ ప్రారంభమయ్యాయి.")
    elif rejected and rejected.weekday() == 6:
        reason = ("We don’t deliver on Sundays.", "Sunday ko delivery nahi hoti.",
                  "रविवार को डिलीवरी नहीं होती।", "ஞாயிறு டெலிவரி இல்லை.",
                  "ఆదివారం డెలివరీ ఉండదు.")
    elif rejected:
        reason = ("That date is unavailable.", "Yeh din available nahi hai.",
                  "यह तारीख उपलब्ध नहीं है।", "இந்த நாள் கிடைக்கவில்லை.",
                  "ఆ తేదీ అందుబాటులో లేదు.")
    else:
        reason = ("",) * 5
    index = ("en", "hinglish", "hi", "ta", "te").index(lang)
    question = ("I’ll suggest a time. Which day works for you?", "Koi bhi slot chalega. Kaunsa din chahiye?",
                "कोई भी समय ठीक है। कौन सी तारीख चुनेंगे?", "எந்த நேரமும் சரி. எந்த நாள் வசதி?",
                "ఏ సమయమైనా పర్వాలేదు. ఏ రోజు అనుకూలంగా ఉంటుంది?")[index]
    return " ".join(x for x in (reason[index], question, ", ".join(d.isoformat() for d in options)) if x)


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
        "te": "ఆదివారం డెలివరీ ఉండదు. అందుబాటులో ఉన్న తేదీలు: {days}. ఏ రోజు మరియు సమయం కావాలో చెప్పండి.",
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
_TELUGU_ROMAN = {
    "eeroju": "today", "eroju": "today", "repu": "tomorrow",
    "ellundi": "day after tomorrow", "ellandi": "day after tomorrow",
    "udayam": "morning", "podunna": "morning", "madhyanam": "afternoon",
    "sayantram": "evening", "sayanthram": "evening", "pampandi": "send",
    "pampinchandi": "send", "vaddu": "not", "oddu": "not", "avunu": "yes",
}
_TELUGU_SCRIPT = {
    "ఈరోజు": "today",
    "రేపు": "tomorrow",
    "ఎల్లుండి": "day after tomorrow",
    "ఉదయం": "morning",
    "మధ్యాహ్నం": "afternoon",
    "సాయంత్రం": "evening",
    "పంపండి": "send",
    "పంపించండి": "send",
    "వద్దు": "not",
}
_HINGLISH = {
    "kl": "kal", "prso": "parso", "prson": "parson", "sham": "shaam",
    "nhi": "nahi", "nahin": "nahi", "bhjna": "bhejna", "bjna": "bhejna",
    "bjdo": "bhejdo", "chahiya": "chahiye", "chahie": "chahiye",
    "muje": "mujhe", "kardho": "kardo",
}
_TERMS = {**_TAMIL_ROMAN, **_TELUGU_ROMAN, **_HINGLISH, "tmr": "tomorrow", "tmrw": "tomorrow",
          "evng": "evening", "evg": "evening", "eve": "evening",
          "mrng": "morning", "mng": "morning", "mrn": "morning",
          "aftn": "afternoon", "aft": "afternoon"}

REPAIR_WORDS = frozenset("""
tomorrow morning afternoon evening today yesterday monday tuesday wednesday
thursday friday saturday sunday delivery deliver reschedule postpone available
unavailable parcel package payment prepaid online please return cancel change
instead prefer schedule courier booking possible shaam subah dopahar bhejna
bhejdo chahiye wapas parso naalaiku naalanniku kaalai madhiyam maalai
anuppunga vendam thiruppi repu ellundi udayam madhyanam sayantram pampandi vaddu
""".split())


def roman_tamil(text):
    return any(w in _TAMIL_ROMAN for w in re.findall(r"\b[a-z]+\b", text.lower()))


def roman_telugu(text):
    return any(w in _TELUGU_ROMAN for w in re.findall(r"\b[a-z]+\b", text.lower()))


def _damerau_distance(a, b, limit):
    la, lb = len(a), len(b)
    if abs(la - lb) > limit:
        return limit + 1
    prev2 = None
    prev = list(range(lb + 1))
    for i in range(1, la + 1):
        curr = [i] + [0] * lb
        row_min = curr[0]
        ai = a[i - 1]
        for j in range(1, lb + 1):
            cost = 0 if ai == b[j - 1] else 1
            best = min(prev[j] + 1, curr[j - 1] + 1, prev[j - 1] + cost)
            if i > 1 and j > 1 and ai == b[j - 2] and a[i - 2] == b[j - 1]:
                best = min(best, prev2[j - 2] + 1)
            curr[j] = best
            if best < row_min:
                row_min = best
        if row_min > limit:
            return limit + 1
        prev2, prev = prev, curr
    return prev[lb]


def repair_delivery_word(word, *, candidates=REPAIR_WORDS, fallback=None):
    """Repair close, unambiguous typos matching non-PII delivery words."""
    if not word.isascii() or not word.isalpha() or len(word) < 5:
        return word if fallback is None else fallback
    max_dist = 1 if len(word) <= 6 else 2
    best_dist = max_dist + 1
    hits = set()
    for target in candidates:
        dist = _damerau_distance(word, target, best_dist if best_dist <= max_dist else max_dist)
        if dist < best_dist:
            best_dist = dist
            hits = {target}
        elif dist == best_dist and dist <= max_dist:
            hits.add(target)
    if len(hits) == 1:
        return next(iter(hits))
    return word if fallback is None else fallback


def repair_window(word):
    """Correct one typo only within the three full slot names. Never infer consent."""
    if word in SLOTS or not word.isascii() or not word.isalpha():
        return word
    candidates = []
    for slot in SLOTS:
        if abs(len(slot) - len(word)) > 1:
            continue
        if len(slot) == len(word):
            errors = [i for i, ch in enumerate(slot) if word[i] != ch]
            if len(errors) == 1 or (len(errors) == 2 and errors[1] == errors[0]+1
                    and word[errors[0]:errors[1]+1] == slot[errors[0]:errors[1]+1][::-1]):
                candidates.append(slot)
        else:
            long, short = sorted((word, slot), key=len, reverse=True)
            if any(long[:i] + long[i+1:] == short for i in range(len(long))):
                candidates.append(slot)
    return candidates[0] if len(candidates) == 1 else word


def normalize_telugu_script(text):
    """Normalize Telugu script delivery terms on a working copy."""
    working = text
    for src, dst in _TELUGU_SCRIPT.items():
        working = working.replace(src, dst)
    return working


def scheduling_words(text):
    working = normalize_telugu_script(text)

    def word(m):
        raw = m[0]
        canonical = _TERMS.get(raw) or repair_window(raw)
        if canonical == raw and raw not in SLOTS:
            repaired = repair_delivery_word(raw)
            if repaired in ("today", "tomorrow", "yesterday", *SLOTS,
                            "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"):
                canonical = repaired
        # Correct repeated letters only for a known time word, never for consent.
        short = re.sub(r"([a-z])\1+", r"\1", canonical)
        return next((slot for slot in SLOTS if re.sub(r"([a-z])\1+", r"\1", slot) == short), canonical)

    return re.sub(r"\b[a-z]+\b", word, working.casefold())


_LANGUAGE_NAMES = {
    "english": "en", "अंग्रेजी": "en", "अंग्रेज़ी": "en", "ஆங்கிலம்": "en", "ఇంగ్లీష్": "en",
    "hindi": "hi", "हिंदी": "hi", "हिन्दी": "hi", "இந்தி": "hi", "హిందీ": "hi",
    "hinglish": "hinglish", "हिंग्लिश": "hinglish",
    "tamil": "ta", "தமிழ்": "ta", "तमिल": "ta", "తమిళం": "ta",
    "telugu": "te", "తెలుగు": "te", "तेलुगु": "te",
}


def requested_language(text):
    """Only standalone preferences. A language mention in an address is not a command."""
    value = " ".join(text.casefold().replace("’", "'").split()).strip(" .!?,।")
    if value in {"auto", "auto detect", "use automatic language detection",
                 "switch to auto", "follow my language", "match my language"}:
        return "auto"
    value = re.sub(r"^(?:please|kindly)[, ]+", "", value)
    value = re.sub(r"[, ]+(?:please|pls|only|from now on)$", "", value)
    value = re.sub(r"[, ]+only$", "", value)
    value = re.sub(
        r"^(?:(?:i (?:want|need|would like|prefer) to|i'd like to|can we|can you|could you|lets|let's) )?(?:please )?"
        r"(?:talk|speak|chat|reply|respond|answer|continue|communicate|switch|change|use)"
        r"(?: (?:to me|with me|the language|my language|language))? (?:only )?(?:(?:to|in) )?"
        r"|^(?:i (?:prefer|want|need|speak|only speak)(?: it)?(?: in)?|in) ", "", value,
    )
    value = re.sub(r" (?:mein|me|में)(?: (?:baat karo|bolo|reply karo|बात करो|बात करें|बोलो|जवाब दें))?$", "", value)
    if value in {"தமிழில் பேசுங்கள்", "தமிழில் பதில் சொல்லுங்கள்", "தமிழில்"}:
        return "ta"
    if value in {"ஆங்கிலத்தில் பேசுங்கள்", "ஆங்கிலத்தில் பதில் சொல்லுங்கள்", "ஆங்கிலத்தில்"}:
        return "en"
    if value in {"తెలుగులో మాట్లాడండి", "తెలుగులో చెప్పండి", "తెలుగులో"}:
        return "te"
    return _LANGUAGE_NAMES.get(value)


def language(text, fallback):
    # An explicit script change also applies on the confirmation turn.
    if re.search("[\u0c00-\u0c7f]", text):
        return "te"
    if re.search("[஀-௿]", text):
        return "ta"
    if re.search("[ऀ-ॿ]", text):
        return "hi"
    if fallback in WORDS and (
        yes(text)
        or re.fullmatch(r"\d{4}-\d{2}-\d{2} (morning|afternoon|evening)", text.lower())
    ):
        return fallback
    if roman_telugu(text):
        return "te"
    if roman_tamil(text):
        return "ta"
    if any(w in _HINGLISH for w in re.findall(r"\b[a-z]+\b", text.lower())):
        return "hinglish"
    if re.search(
        r"\b(kal|parso[n]?|aaj|haan?|subah|shaam|dopahar|karo|hai|chahiye|nahi|bhej|galat|karlo|soch|raha|bhejungi)\b",
        text.lower(),
    ):
        return "hinglish"
    if re.search(r"\b(tmr|tmrw|evng|mrng|tomorrow|today|morning|evening|afternoon|where is|when will|can you|can i|"
                 r"could you|my parcel|my order|my shipment|i want|i need|please deliver|i provided|i already sent|i dont know|switch to online)\b", text.lower()):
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
        "haa",
        "haaa",
        "haa karlo",
        "haan karlo",
        "han",
        "haan sahi hai",
        "हाँ",
        "हां",
        "हाँ, सही है",
        "ஆம்",
        "ஆமா",
        "ஆம், சரி",
        "avunu",
        "sare",
        "అవును",
        "సరే",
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


_CLOCK = re.compile(
    r"(?<![\d:])(?:(0?[1-9]|1[0-2])(?::([0-5]\d))?\s*([ap])\.?m\.?|"
    r"([01]?\d|2[0-3]):([0-5]\d))(?![a-z\d:])", re.I,
)


def clock_window(text):
    """Propose a broad window for an unambiguous clock time. Never promise a minute."""
    found = list(_CLOCK.finditer(text))
    if not found:
        return text, None
    qualifiers = re.sub(r"\bday after tomorrow\b|\b\d{4}-\d{2}-\d{2}\b", " ", text, flags=re.I)
    if len(found) != 1 or re.search(
        r"\b(?:between|after|before|until|except|only|exactly|by|from|or)\b|\d\s*[-–]\s*\d",
        qualifiers, re.I,
    ):
        return text, "unclear"
    match = found[0]
    hour = int(match[4]) if match[4] else int(match[1]) % 12 + 12 * (match[3].lower() == "p")
    slot = ("morning" if 6 <= hour < 12 else "afternoon" if 12 <= hour < 17
            else "evening" if 17 <= hour < 22 else "unclear")
    return (text[:match.start()] + " " + text[match.end():]).strip(), slot


def extract_temporal_for_model(text):
    """Extract safe temporal tokens on a working copy before digit masking.

    - Unqualified clock times in a valid window (e.g., 'at 7 PM') map to that window.
    - Qualified or constrained clock times (e.g., 'after 6 PM', 'before 11 am') become
      '[TIME_CONSTRAINT]' so exact constraints are never flattened into an unrestricted slot.
    - Phone numbers, PINs, and house numbers remain untouched for PII masking.
    """
    working = normalize_telugu_script(text)
    found = list(_CLOCK.finditer(working))
    if not found:
        return working
    qualifiers = re.sub(r"\bday after tomorrow\b|\b\d{4}-\d{2}-\d{2}\b", " ", working, flags=re.I)
    constrained = len(found) != 1 or bool(re.search(
        r"\b(?:between|after|before|until|except|only|exactly|by|from|or)\b|\d\s*[-–]\s*\d",
        qualifiers, re.I,
    ))

    def _replace_clock(match):
        hour = int(match[4]) if match[4] else int(match[1]) % 12 + 12 * (match[3].lower() == "p")
        if constrained or hour < 6 or hour >= 22:
            return "[TIME_CONSTRAINT]"
        if 6 <= hour < 12:
            return "morning"
        if 12 <= hour < 17:
            return "afternoon"
        return "evening"

    return _CLOCK.sub(_replace_clock, working)


def replacement_day(text):
    # Require both a rejected date and a different, explicit replacement.
    relative = r"(?:day after tomorrow|today|tomorrow|aaj|kal|parson?)"
    m = re.match(
        rf"^(?:please[ ,]+)?(?:not|no) ({relative})[,; ]+(?:but )?({relative})\b",
        text, re.I,
    )
    if m and m[1].lower() != m[2].lower():
        return text[m.start(2):]
    return text


_DMY = re.compile(r"(?<![\d/-])(\d{1,2})([-/])(\d{1,2})\2(\d{4})(?![\d/-])")
_DAY_NUMBER = re.compile(r"(?:on )?([0-9]{1,2})(st|nd|rd|th)?(?: please)?", re.I)


def short_day(text, current):
    """Only call for a requested date. Match the four-day IST calendar across months."""
    match = _DAY_NUMBER.fullmatch(text.strip(" .!").casefold())
    if not match:
        return None
    n = int(match[1])
    suffix = "th" if 11 <= n <= 13 else {1:"st", 2:"nd", 3:"rd"}.get(n % 10, "th")
    if match[2] and match[2] != suffix:
        return None
    for offset in range(4):
        candidate = current + timedelta(days=offset)
        if candidate.day == n:
            return candidate
    return None


def numeric_date_only(text):
    return bool(_DMY.fullmatch(text.strip(" .!")) or
                re.fullmatch(r"\d{4}-\d{2}-\d{2}", text.strip(" .!")))


def parse_request(text, current):
    """Keep a recognized day even when the slot is missing or ambiguous."""
    text = replacement_day(scheduling_words(text))
    # Convert calendar dates only. IDs, house numbers and unqualified numbers
    # cannot enter the date parser through this path.
    try:
        text = _DMY.sub(lambda m: date(int(m[4]), int(m[3]), int(m[1])).isoformat(), text)
    except ValueError:
        return None, None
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
    text, clock = clock_window(text)
    if clock == "unclear":
        return None, None
    hits = {
        SLOTS[i]
        for words in WORDS.values()
        for i, w in enumerate(words)
        if re.search(r"(?<![a-z])" + w + r"(?![a-z])", text)
    }
    if clock:
        hits.add(clock)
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
        (-1, r"\byesterday\b"),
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
    if day and day < current:
        return past_reply(lang, current)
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


def past_reply(lang, current):
    dates = ", ".join(d.isoformat() for d in sorted(available_days(current)))
    return {
        "en": "That date has passed. Please choose a date from ",
        "hinglish": "Woh din beet gaya. Inmein se din chunein — ",
        "hi": "वह तारीख बीत गई है। इनमें से कोई दिन चुनें — ",
        "ta": "அந்த நாள் முடிந்துவிட்டது. இந்த நாட்களில் ஒன்றைத் தேர்ந்தெடுக்கவும் — ",
        "te": "ఆ తేదీ ముగిసిపోయింది. దయచేసి వీటిలో ఒక తేదీని ఎంచుకోండి — ",
    }[lang] + dates + "."


def day_question(lang, slot, current, rejected=None):
    if slot == FLEXIBLE:
        return flexible_question(lang, current, rejected)
    dates = ", ".join(d.isoformat() for d in sorted(available_days(current)))
    if rejected and rejected < current:
        reason = past_reply(lang, current)
    elif rejected and rejected.weekday() == 6:
        reason = {"en": "We don’t deliver on Sundays.", "hinglish": "Sunday ko delivery nahi hoti.",
                  "hi": "रविवार को डिलीवरी नहीं होती।", "ta": "ஞாயிறு டெலிவரி இல்லை.",
                  "te": "ఆదివారం డెలివరీ ఉండదు."}[lang] + " " + dates
    elif rejected:
        reason = {"en": "That date is outside the delivery window.", "hinglish": "Yeh din available nahi hai.",
                  "hi": "यह तारीख उपलब्ध नहीं है।", "ta": "இந்த நாள் கிடைக்கவில்லை.",
                  "te": "ఆ తేదీ అందుబాటులో లేదు."}[lang] + " " + dates
    else:
        reason = dates
    ask = {
        "en": "Which date works for {slot} delivery?",
        "hinglish": "{slot} ki delivery ke liye kaunsa din chahiye?",
        "hi": "{slot} की डिलीवरी किस दिन चाहिए?",
        "ta": "{slot} டெலிவரிக்கு எந்த நாள் வசதியாக இருக்கும்?",
        "te": "{slot} డెలివరీకి ఏ రోజు అనుకూలంగా ఉంటుంది?",
    }[lang].format(slot=WORDS[lang][SLOTS.index(slot)])
    return reason + " " + ask


def limit_reply(lang, current):
    latest = max(available_days(current)).isoformat()
    limits = {
        "en": "The latest available delivery date is {last}. Which day and slot would you like? Sundays are unavailable.",
        "hinglish": "Aakhri delivery date {last} hai. Sunday chhodkar kaunsa din aur slot chahiye?",
        "hi": "आखिरी उपलब्ध तारीख {last} है। रविवार छोड़कर कौन सा दिन और समय चाहिए?",
        "ta": "கடைசி டெலிவரி தேதி {last}. ஞாயிறு தவிர எந்த நாள் மற்றும் நேரம் வேண்டும்?",
        "te": "అందుబాటులో ఉన్న చివరి డెలివరీ తేదీ {last}. ఆదివారం కాకుండా ఏ రోజు మరియు సమయం కావాలి?",
    }
    return limits[lang].format(last=latest)


def reply(lang, index, payload=None):
    if not payload:
        return TEXT[lang][index]
    return TEXT[lang][index].format(
        day=payload["date"], slot=WORDS[lang][SLOTS.index(payload["slot"])]
    )
