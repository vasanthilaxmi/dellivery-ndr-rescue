"""Deterministic conversation rules and verified follow-up proposals."""

import re
from datetime import date
from urllib.parse import quote

import httpx
from psycopg.types.json import Jsonb

from . import address, brand_policy, dialogue, followup, slots


REPLIES = {
    "window": (
        "For {day}, which slot works for you — morning, afternoon or evening?",
        "{day} ke liye kaunsa slot chahiye — subah, dopahar ya shaam?",
        "{day} के लिए सुबह, दोपहर या शाम में से एक समय चुनें।",
        "{day} அன்று காலை, மதியம் அல்லது மாலை எது வசதி?",
        "{day} కోసం ఏ సమయం అనుకూలంగా ఉంటుంది — ఉదయం, మధ్యాహ్నం లేదా సాయంత్రం?",
    ),
    "correct": (
        "I haven’t applied that change. What should I correct?",
        "Abhi woh badlav nahi kiya. Kya sahi karna hai?",
        "अभी वह बदलाव नहीं किया है। क्या ठीक करना है?",
        "அந்த மாற்றம் செய்யப்படவில்லை. எதைத் திருத்த வேண்டும்?",
        "ఆ మార్పు ఇంకా చేయలేదు. ఏమి సరిచేయాలి?",
    ),
    "complaint": (
        "I’m sorry about the missed delivery. I’ve flagged it for our team. Which day and slot would you prefer for another attempt?",
        "Delivery na hone ke liye maaf karein. Maine team ko bata diya hai. Dobara delivery ke liye kaunsa din aur slot chahiye?",
        "असुविधा के लिए माफ़ करें। टीम को बता दिया है। दोबारा डिलीवरी के लिए कौन सा दिन और समय चाहिए?",
        "சிரமத்திற்கு மன்னிக்கவும். குழுவிடம் தெரிவித்துள்ளேன். மீண்டும் டெலிவரி செய்ய எந்த நாள் மற்றும் நேரம் வசதி?",
        "డెలివరీ జరగనందుకు క్షమించండి. మా బృందానికి తెలియజేశాను. మరో ప్రయత్నం కోసం ఏ రోజు మరియు సమయం కావాలి?",
    ),
    "received": (
        "Sorry for the confusion. Our team will verify the delivery. I haven’t scheduled another attempt.",
        "Pareshani ke liye maaf karein. Team delivery check karegi. Dobara booking nahi ki hai.",
        "भ्रम के लिए माफ़ करें। टीम डिलीवरी जाँचेगी। नई बुकिंग नहीं की है।",
        "குழப்பத்திற்கு மன்னிக்கவும். குழு சரிபார்க்கும். புதிய டெலிவரி பதிவு செய்யவில்லை.",
        "గందరగోళానికి క్షమించండి. మా బృందం డెలివరీని పరిశీలిస్తుంది. కొత్త డెలివరీ బుక్ చేయలేదు.",
    ),
    "closed": (
        "This shipment is already closed. I can’t change it. Our delivery team will review it.",
        "Yeh shipment band ho chuki hai. Delivery team check karegi.",
        "यह शिपमेंट बंद है। हमारी टीम जाँच करेगी।",
        "இந்த டெலிவரி முடிந்துவிட்டது. எங்கள் குழு சரிபார்க்கும்.",
        "ఈ షిప్‌మెంట్ ఇప్పటికే మూసివేయబడింది. నేను మార్చలేను. మా డెలివరీ బృందం పరిశీలిస్తుంది.",
    ),
    "separate": (
        "I’ll ask you to confirm the delivery slot separately after the address update.",
        "Pata badalne ke baad delivery slot alag se confirm karenge.",
        "पता बदलने के बाद डिलीवरी के समय की अलग से पुष्टि करेंगे।",
        "முகவரி மாற்றியபின் டெலிவரி நேரத்தைத் தனியே உறுதிப்படுத்தலாம்.",
        "చిరునామా అప్‌డేట్ తర్వాత డెలివరీ సమయాన్ని విడిగా నిర్ధారించమని అడుగుతాను.",
    ),
}


def reply(lang, key, **fields):
    return REPLIES[key][dialogue.LANGS.index(lang or 'en')].format(**fields)


def landmark(text):
    """Reuse the current shipment address only for a specific landmark correction."""
    value = text.strip(" .!।")
    if re.search(r"[,;\n]|\d{5,}|\b(?:flat|house|plot|road|street|address)\b", value, re.I):
        return ""
    match = re.fullmatch(
        r"(?:near|opposite|landmark)\s*:?\s+(.+?)|"
        r"(.+?)\s+ke\s+(?:paas|bagal)(?:\s+(?:wali|wala)\s+(?:gali|ghar|building))?(?:\s+hai)?",
        value, re.I,
    )
    return (match[1] or match[2]).strip() if match else ""


def combined(text, current):
    """Accept a distinct scheduling clause after an address ending in one PIN."""
    parts = re.split(r"(?<=\d)\s*[,;]?\s+(?:aur|and|then)\s+", text, maxsplit=1, flags=re.I)
    if len(parts) != 2:
        parts = re.split(r"(?<=\b\d{6})\s*[,;]+\s+", text, maxsplit=1)
    if len(parts) == 2 and address.pin(parts[0]) and not address.pin(parts[1]):
        if not re.search(r"\b(?:flat|house|road|street|lane|near|landmark|city|nagar|colony|sector|floor|apt)\b", parts[1], re.I):
            choice = slots.parse_slot(parts[1], current)
            if choice and slots.allowed(choice[0], current) and not dialogue.intent(parts[1]):
                return parts[0], slots.booking_payload(choice)
    return text, None


def classify(text):
    """Resolve a correction before interpreting the word 'cancel' as a return."""
    value = " ".join(text.casefold().replace("’", "'").split()).strip(" .!।")
    local = followup.local_intent(text)
    if local:
        return local, text
    kind = dialogue.intent(text)
    # Refusing a time is not a request to return the parcel. The model may
    # extract a replacement. Without one we only withdraw the pending change.
    if kind in (None, "rto") and re.search(
        r"\b(?:don'?t|dnt|do not) want (?:the |a |an )?"
        r"(?:morning|afternoon|evening|mng|mrng|mrn|evng|evg|eve|aftn|aft|today|tomorrow|tmr|tmrw|this slot)\b",
        value,
    ) and not re.search(r"\b(?:return|cancel|wapas|send back)\b", value):
        return "reject_time", text
    if kind == "close_politely":
        # Unrelated abuse still closes the chat. Never turn abuse into consent.
        request = re.sub(r"\b(?:idiots?|useless|stupid|pagal|bekaar)\b", " ", value).strip(" ,.!?")
        if (dialogue.intent(request) is None
                and re.search(r"\b(?:deliver|send|reschedule|bhej\w*|anuppunga)\b|भेज|அனுப்ப", request)
                and slots.parse_request(request, slots.today())[0]):
            return None, request
    if kind in ("no_promise", "close_politely", "review"):
        return kind, text
    if re.search(r"\b(?:already (?:delivered|received|got it)|received (?:it|the parcel)|mil gaya hai)\b", value):
        if not re.search(r"\b(?:not|never|haven't|didn't|nahi)\b", value):
            return "received", text
    if re.search(r"\b(?:aaya (?:hi )?nahi|(?:courier|driver|delivery (?:boy|agent)) (?:never|didn't|did not) (?:come|came|visit|arrive|show up))\b", value):
        return "complaint", text
    if re.fullmatch(r"(?:maine\s+)?(?:kuch\s+|yeh?\s+|koi\s+)?order\s+(?:nahi|nhi)\s+(?:kiya|kia)(?:\s+(?:hai|tha))?", value):
        return "rto", text
    keep = re.match(
        r"^(?:please\s+)?(?:(?:cancel|return) mat (?:karna|karo)|(?:don't|do not) (?:cancel|return)(?: (?:it|the order))?|ruko|wait)\b[, :]*",
        value,
    )
    if keep:
        rest = value[keep.end():]
        if rest and not dialogue.intent(rest) and slots.parse_request(rest, slots.today())[0]:
            return None, rest
        return "correct", text
    if re.fullmatch(r"(?:please )?(?:keep (?:it|my order|the order)|i (?:still )?want (?:it|the parcel|my order)|do not cancel|don't cancel)", value):
        return "correct", text
    if re.search(r"\b(?:don'?t|do not|never)\s+(?:book|reschedule|schedule|send|deliver|confirm|change|proceed)\b", value):
        return "correct", text
    if re.fullmatch(r"(?:no[, ]+)?(?:that(?:'s| is) )?(?:wrong|incorrect|not right)|(?:nahi[, ]+)?galat(?: hai)?|no[, ]+thanks|never mind|nevermind",value):
        return "correct", text
    if kind is None and landmark(text):
        return "address", text
    return kind, text


def malformed_pin(text):
    # A numeric correction should never overwrite line1 while reusing an older PIN.
    match = re.fullmatch(r"(?:pin(?:\s*code)?\s*[:=-]?\s*)?([0-9]{4,})[.! ]*", text, re.I)
    return bool(match and len(match[1]) != 6)


def window_word(text):
    phrase = followup.slot_fragment(text)
    if phrase:
        return phrase
    value = slots.scheduling_words(text).strip(" .,!?।")
    rest, clock = slots.clock_window(value)
    if rest in ("", "at", "around") and clock in slots.SLOTS:
        return clock
    for words in slots.WORDS.values():
        if value in words:
            return slots.SLOTS[words.index(value)]
    return None


def ask_window(db, case, day, event, say, *, prefix=""):
    """Bind the date to this exact question. No relative date is re-parsed later."""
    chat = case["id"]
    prompt_text = reply(case["language"], "window", day=day.isoformat())
    result = say(db, chat, (prefix + " " + prompt_text).strip())
    prompt = db.execute(
        "SELECT max(id) FROM messages WHERE conversation_id=%s AND sender='ai'", (chat,)
    ).fetchone()[0]
    event(db, case, "slot_window_requested", {"day": day.isoformat(), "prompt_id": prompt})
    return result


def ask_day(db, case, window, event, say, rejected=None):
    chat = case["id"]
    result = say(db, chat, slots.day_question(case["language"], window, slots.today(), rejected))
    prompt = db.execute("SELECT max(id) FROM messages WHERE conversation_id=%s AND sender='ai'",
                        (chat,)).fetchone()[0]
    details = {"prompt_id": prompt, "slot": window}
    if window == slots.FLEXIBLE:
        details.update(slot=None, flexible=True)
    event(db, case, "slot_day_requested", details)
    return result


def previous_slot(db, chat):
    row = db.execute(
        """SELECT details->>'slot', details->>'flexible' FROM timeline_events
           WHERE conversation_id=%s AND event_type IN ('slot_day_requested','ai_day_requested')
           AND occurred_at > now()-interval '30 minutes'
           AND details->>'prompt_id' = (
               SELECT m.id::text FROM messages m WHERE m.conversation_id=%s AND m.reply_language IS NULL
               ORDER BY m.id DESC OFFSET 1 LIMIT 1)
           ORDER BY id DESC LIMIT 1""", (chat, chat),
    ).fetchone()
    if row and row[1] == "true":
        return slots.FLEXIBLE
    return row[0] if row and row[0] in slots.SLOTS else None


def last_success(db, chat, kind=None):
    return db.execute(
        """SELECT id,kind,payload,completed_at FROM actions WHERE conversation_id=%s
           AND status='succeeded' AND kind<>'opt_out' AND (%s::text IS NULL OR kind=%s)
           ORDER BY completed_at DESC,id DESC LIMIT 1""", (chat, kind, kind),
    ).fetchone()


def previous_day(db, chat):
    # The newest row is the inbound message just inserted by turn().
    # Sort on the numeric column. The cast used for JSON comparison would sort 9 ahead of 10.
    row = db.execute(
        """SELECT details->>'day' FROM timeline_events
           WHERE conversation_id=%s AND event_type='slot_window_requested'
           AND occurred_at > now()-interval '30 minutes'
           AND details->>'prompt_id' = (
               SELECT m.id::text FROM messages m WHERE m.conversation_id=%s AND m.reply_language IS NULL
               ORDER BY m.id DESC OFFSET 1 LIMIT 1)
           ORDER BY id DESC LIMIT 1""",
        (chat, chat),
    ).fetchone()
    return date.fromisoformat(row[0]) if row else None


def shipment(client, awb):
    try:
        data = client.get("/v1/shipments/" + quote(awb, safe="")).raise_for_status().json()
        if isinstance(data, dict) and data.get("awb") == awb and data.get("status"):
            return data
    except (httpx.HTTPError, ValueError):
        pass
    return None


def closed(data):
    return bool(data and data.get("status") in (
        "DELIVERED", "RTO_CONFIRMED", "RTO_DELIVERED", "RETURNED",
        "CANCELLED", "CANCELED", "CLOSED",
    ))


def terminal_handoff(db, case, *, notify=True, reason="closed"):
    # Local import avoids the scheduler's import of recovery.
    from .jobs import handoff

    if case["handled_by"] != "bot" or case["state"] in ("closed", "opted_out"):
        return []
    replies = []
    if notify:
        body = reply(case["language"], reason)
        db.execute("INSERT INTO messages(conversation_id,sender,body) VALUES (%s,'ai',%s)",
                   (case["id"], body))
        replies = [{"text":body}]
    handoff(db, case, "shipment_" + reason, notice=False)
    return replies


def stop_closed_write(db, action, notify):
    from .jobs import locked_chat

    with db.transaction():
        case = locked_chat(db, action["conversation_id"])
        changed = db.execute(
            """UPDATE actions SET status='failed', completed_at=clock_timestamp(),
               last_error='SHIPMENT_CLOSED', next_retry_at=NULL
               WHERE id=%s AND status IN ('pending','uncertain') RETURNING id""",
            (action["id"],),
        ).fetchone()
        if changed and case and case["state"] == "processing":
            replies = terminal_handoff(db, case, notify=notify)
            if replies:
                return replies[0]["text"]
    return "skipped"


def after_address(db, action, lang):
    """Queue only a proposal, in the same transaction that verifies the address."""
    chat = action["conversation_id"]
    row = db.execute(
        """SELECT details->'slot' FROM timeline_events
           WHERE conversation_id=%s AND event_type='slot_requested_with_address'
           AND details->>'address_id'=%s ORDER BY id DESC LIMIT 1""",
        (chat, str(action["id"])),
    ).fetchone()
    if not row:
        return ""
    payload = row[0]
    if not slots.allowed(date.fromisoformat(payload["date"]), slots.today()):
        return slots.reply(lang, 3)
    brand = db.execute("SELECT brand FROM ndr_events WHERE tenant_id=%s AND ndr_id=%s",
                       (action["tenant_id"], action["ndr_id"])).fetchone()[0]
    if "reattempt" not in brand_policy.load(db, action["tenant_id"], brand).actions:
        return ""
    args = (action["tenant_id"], action["ndr_id"], action["awb"], chat)
    created = db.execute(
        """INSERT INTO actions(tenant_id,ndr_id,awb,conversation_id,kind,payload)
           VALUES (%s,%s,%s,%s,'reattempt',%s) ON CONFLICT DO NOTHING RETURNING id""",
        (*args, Jsonb(payload)),
    ).fetchone()
    if not created:
        return dialogue.line(lang,"already")
    db.execute("""UPDATE conversations SET state='awaiting_confirmation',
               outcome=NULL,resolved_at=NULL WHERE id=%s""", (chat,))
    db.execute("""INSERT INTO timeline_events(tenant_id,ndr_id,awb,conversation_id,event_type,actor)
               VALUES (%s,%s,%s,%s,'slot_proposed','system')""",args)
    return dialogue.prompt(lang,"reattempt",payload)
