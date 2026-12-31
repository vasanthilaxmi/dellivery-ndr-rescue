"""Context for short replies. Questions never authorize a shipment write."""
import re

from . import dialogue, slots


def normalized(text):
    return " ".join(text.casefold().replace("’", "'").split()).strip(" .!।")


def flexible(text):
    # Strip only delivery verbs at the edges. The entire remainder must be
    # a time preference, so a condition, negation or address stays intact.
    value = re.sub(r"^(?:please|pls) | (?:please|pls)$", "", normalized(text))
    value = re.sub(r"^(?:(?:deliver|send)(?: it)?|bhej(?: do| dena|o)) ", "", value)
    value = re.sub(r" (?:bhej(?: do| dena|o)|भेज(?: दो| देना|ो)|அனுப்புங்கள்|deliver kar(?: do| dena))$", "", value)
    return bool(re.fullmatch(
        r"(?:any ?time|any (?:time )?(?:slot|window)|anything (?:is fine|works)|"
        r"any of (?:them|those)|whenever|koi bhi(?: slot| time)?|kabhi bhi|कभी भी|कोई भी|எப்போது வேண்டுமானாலும்)"
        r"(?: works| is fine)?(?: for me)?", value
    ))


def status_question(text):
    return bool(re.fullmatch(
        r"(?:(?:is|was|has|did|have) (?:my |the |this )?(?:order|shipment|parcel|it|you|i) "
        r"(?:(?:been|already|get|got|being) )*(?:cancell?ed|returned|cancel(?: the order| it)?|going back)"
        r"|(?:when|where) (?:will|is|can) (?:my |the |this )?(?:order|shipment|parcel|delivery|it)"
        r"(?: (?:come|arrive|reach|be delivered|delivered|now|today|tomorrow))*"
        r"|(?:mera |hamara )?(?:order|parcel|delivery) (?:kab|kahan)(?: (?:aayega|aayegi|milega|hai))?"
        r"|(?:order|delivery|return|cancellation|shipment) status|(?:my |the )?order cancell?ed\?)\??",
        normalized(text),
    ))


def return_question(text):
    """True when a status question specifically asks whether the order was cancelled or returned."""
    return bool(re.search(r"\b(?:cancel(?:l?ed|lation)?|return(?:ed)?|going back)\b", normalized(text)))


def thanks(text):
    """Standalone polite gratitude in English, Hinglish, Hindi or Tamil."""
    return bool(re.fullmatch(
        r"(?:(?:ok(?:ay)?|alright|great|fine|good)[, ]+)?"
        r"(?:thanks?(?: you|u)?|thankyou|thx|tysm|ty|dhanyavaad|dhanyawad|shukriya|bahut shukriya|nandri|धन्यवाद|शुक्रिया|நன்றி)"
        r"(?: (?:so much|a lot|very much|ji|bhai|bro|sir|ma'?am|team))?[.!। ]*",
        normalized(text),
    ))


def switch_to_cod(text):
    """True when the customer asks to switch payment back to cash on delivery."""
    return bool(re.search(
        r"\b(?:switch|change|revert|convert|go\s*back|back)\s+(?:it\s+|payment\s+|mode\s+)?(?:to\s+)?(?:cod|cash\s+on\s+delivery)\b"
        r"|\b(?:pay\s+(?:by|in|with)\s+(?:cod|cash)|cod\s+(?:kar\s*do|kar\s*dena|chahiye|please)|keep\s+(?:it\s+)?cod)\b",
        normalized(text),
    ))


def local_intent(text):
    """Narrow standalone requests. Do not infer a return from a rejected slot or payment."""
    s = normalized(text)
    if re.fullmatch(r"(?:i )?(?:do not|don'?t|didn'?t) have (?:any |enough )?(?:money|cash)(?: (?:right )?now)?|"
                    r"(?:no|not enough) (?:money|cash)(?: (?:right )?now)?|(?:paise|cash) (?:nahi|nhi)(?: hai)?", s):
        return "cash_short"
    if status_question(s):
        return "status"
    if re.match(r"(?:please )?dont (?:cancel|return|pay online)\b", s):
        return "correct"
    if re.fullmatch(
        r"(?:please )?(?:(?:cancel|cacel|cacncel|cancle|cncl|return)(?: (?:it|(?:(?:my|the|this) )?(?:order|parcel|package)))?"
        r"|(?:i )?(?:don'?t|do not) want (?:it|(?:(?:the|this|my|your|ur) )?(?:order|parcel|package))"
        r"|no need (?:of |for )?(?:(?:your|ur|the|this|my) )?(?:order|parcel|package))(?: please)?", s
    ):
        return "rto"
    if re.fullmatch(
        r"(?:please )?(?:(?:switch|change|convert)(?: (?:it|payment|payment mode|cod))? (?:to )?)?"
        r"(?:online(?: (?:mode|cash|payment|pay|cash payment|mode cash payment))?|prepaid|pay online|upi)"
        r"(?: (?:kar ?lo|kar ?do|please))?", s
    ):
        return "prepaid"
    if re.fullmatch(r"(?:no|nope|nah|nahi|nhi|nahin|नहीं|இல்லை)", s):
        return "decline"
    if re.fullmatch(
        r"(?:(?:i am |i'm |still )?(?:thinking|thiking|not sure|unsure|undecided)|"
        r"(?:i )?(?:don'?t|do not) know|let me (?:think|check)|give me (?:a minute|some time)|"
        r"soch (?:raha|rahi|rha|rhi) (?:hu|hun|hue|hoon)|pata nahi|malum nahi)", s
    ):
        return "unsure"
    if re.fullmatch(
        r"(?:(?:mai|main) )?(?:nahi|nhi|nahin) (?:bh?ejungi|behungi|bhejunga|dungi|dunga|dena|batana)"
        r"|(?:i )?(?:won'?t|can'?t|cannot|don'?t want to|will not) (?:send|share|give|provide)"
        r"(?: (?:it|that|(?:(?:the|my) )?(?:address|details|location)))?", s
    ):
        return "withhold"
    if re.fullmatch(r"(?:do|will) (?:you|u) (?:need|require|want) (?:the |a )?(?:day|date) and (?:a )?(?:slot|time)\??", s):
        return "requirements"
    return None


def slot_fragment(text):
    """A time alone, or an explicit request to change only the window."""
    s = slots.scheduling_words(normalized(text)).strip(" ,?")
    s = re.sub(
        r"^(?:(?:can|could|ca|would) (?:you|u|we) )?(?:please )?"
        r"(?:(?:change|move|switch|shift|reschedule|make|set)(?: (?:it|my|the|my delivery|the delivery))?"
        r"(?: (?:time|slot|window|delivery))?(?: (?:to|for))? |(?:in the|in|at|for|prefer|please) )",
        "", s,
    )
    s = re.sub(r" (?:please|works|works for me|is fine|slot|instead)$", "", s)
    for words in slots.WORDS.values():
        if s in words:
            return slots.SLOTS[words.index(s)]
    rest, clock = slots.clock_window(s)
    return clock if not rest and clock in slots.SLOTS else None


def preserve_local(text, intent, request):
    # Keep an explicit correction, date fragment or action intact, even if the model
    # would classify a short phrase as generic clarification or an opt-out.
    if intent in ("status", "unsure", "withhold", "requirements", "decline", "correct", "cash_short"):
        return True
    if flexible(text) or slot_fragment(request):
        return True
    if intent is None and any(slots.repair_window(w) != w for w in re.findall("[a-z]+", request.casefold())):
        return False
    if intent in ("prepaid", "rto") and not re.search(
        r"\?|^(?:can|will|how|what|where|is|did|do you|when|why|could|should)\b", normalized(text)
    ):
        return True
    s = slots.scheduling_words(request).strip(" .!।")
    s = re.sub(r"^(?:(?:please )?(?:send|deliver|postpone|reschedule|bring|move)(?: (?:it|delivery|the delivery))?(?: (?:on|to|for))? )", "", s)
    return bool(re.fullmatch(
        r"(?:yesterday|today|tomorrow|day after tomorrow|monday|tuesday|wednesday|thursday|friday|saturday|sunday|"
        r"mon|tue|wed|thu|fri|sat|sun|"
        r"kal|aaj|parso|parson|कल|आज|परसों|நாளை|இன்று|"
        r"\d{4}-\d{2}-\d{2})(?: (?:morning|afternoon|evening|subah|dopahar|shaam|सुबह|दोपहर|शाम|காலை|மாலை|மதியம்))?"
        r"|morning|afternoon|evening|subah|dopahar|shaam|सुबह|दोपहर|शाम|காலை|மாலை|மதியம்", s
    ))


MESSAGES = {
    "withhold": (
        "You can keep your address private. I haven’t changed it. Ask for staff help here if you prefer.",
        "Pata share karna zaroori nahi hai. Maine pata nahi badla. Aap staff se madad maang sakte hain.",
        "पता साझा करना ज़रूरी नहीं है। पता नहीं बदला गया। चाहें तो स्टाफ से मदद माँगें।",
        "முகவரியைப் பகிர வேண்டியதில்லை. முகவரி மாற்றப்படவில்லை. வேண்டுமெனில் ஊழியரின் உதவியைக் கேட்கலாம்.",
        "మీ చిరునామాను గోప్యంగా ఉంచవచ్చు. నేను దానిని మార్చలేదు. కావాలంటే ఇక్కడ సిబ్బంది సహాయం అడగండి.",
    ),
    "unsure": (
        "Take your time. No change has been made.",
        "Aaram se sochiye. Abhi koi badlav nahi hua.",
        "आराम से सोचें। अभी कोई बदलाव नहीं हुआ है।",
        "சிந்தித்துப் பாருங்கள். எந்த மாற்றமும் செய்யப்படவில்லை.",
        "మీ సమయం తీసుకోండి. ఎలాంటి మార్పు చేయబడలేదు.",
    ),
    "check": (
        "Please check with your household. I haven’t requested a return. Let me know if you want delivery or a return.",
        "Ghar par poochh lijiye. Abhi return nahi manga hai. Delivery chahiye ya return, baad mein bata sakte hain.",
        "घर में पूछ लें। अभी वापसी नहीं माँगी गई है। बाद में बताएं कि डिलीवरी चाहिए या वापसी।",
        "வீட்டில் கேட்டுப் பாருங்கள். திருப்பி அனுப்பக் கோரவில்லை. டெலிவரி வேண்டுமா அல்லது திருப்பி அனுப்பவா என்று பிறகு சொல்லுங்கள்.",
        "దయచేసి ఇంట్లో వారిని అడగండి. నేను రిటర్న్ అభ్యర్థించలేదు. డెలివరీ కావాలా లేదా రిటర్న్ కావాలా తెలియజేయండి.",
    ),
    "cash": (
        "Would you like a payment link or another delivery time? You can decide later.",
        "Payment link chahiye ya delivery ka doosra time? Aap baad mein bata sakte hain.",
        "भुगतान का लिंक चाहिए या डिलीवरी का दूसरा समय? आप बाद में बता सकते हैं।",
        "பணம் செலுத்தும் இணைப்பு வேண்டுமா அல்லது வேறு நேரத்தில் டெலிவரி வேண்டுமா? பிறகு சொல்லலாம்.",
        "మీకు చెల్లింపు లింక్ కావాలా లేదా వేరే డెలివరీ సమయం కావాలా? మీరు తర్వాత నిర్ణయించుకోవచ్చు.",
    ),
    "requirements": (
        "For another delivery I need a day and one window. Choose morning, afternoon or evening.",
        "Delivery ke liye din aur ek slot chahiye. Subah, dopahar ya shaam chunein.",
        "डिलीवरी के लिए दिन और एक समय चाहिए। सुबह, दोपहर या शाम चुनें।",
        "டெலிவரிக்கு ஒரு நாளும் நேரமும் தேவை. காலை, மதியம் அல்லது மாலை தேர்ந்தெடுக்கவும்.",
        "మరో డెలివరీ కోసం నాకు ఒక రోజు మరియు సమయం కావాలి. ఉదయం, మధ్యాహ్నం లేదా సాయంత్రం ఎంచుకోండి.",
    ),
    "day": (
        "Which delivery day works for you?", "Kaunsa din theek rahega?",
        "कौन सा दिन ठीक रहेगा?", "எந்த நாள் வசதியாக இருக்கும்?",
        "ఏ డెలివరీ రోజు మీకు అనుకూలంగా ఉంటుంది?",
    ),
    "no_return": (
        "The courier still shows a failed delivery. There’s no confirmed return for this shipment.",
        "Courier ke mutabik delivery nahi hui. Is parcel ka return confirm nahi hai.",
        "कूरियर के अनुसार डिलीवरी नहीं हुई। पार्सल की वापसी की पुष्टि नहीं हुई है।",
        "டெலிவரி தோல்வியடைந்ததாகக் கூரியர் காட்டுகிறது. திருப்பி அனுப்புவது உறுதி செய்யப்படவில்லை.",
        "కొరియర్ ఇంకా డెలివరీ విఫలమైనట్లు చూపుతోంది. ఈ షిప్‌మెంట్‌కు రిటర్న్ నిర్ధారించబడలేదు.",
    ),
}


def line(lang, key):
    return MESSAGES[key][dialogue.LANGS.index(lang)]


def clarify(c, policy, fallback=None):
    lang = c["language"]
    if c.get("state") == "resolved":
        return fallback or dialogue.line(lang, "redirect")
    if c["reason_code"] == "COD_NOT_READY":
        if "prepaid" in policy.actions and "reattempt" in policy.actions:
            return line(lang, "cash")
        if "prepaid" in policy.actions:
            return dialogue.line(lang, "online_only")
        if "reattempt" in policy.actions:
            return slots.reply(lang, 6)
    if c["reason_code"] == "CUSTOMER_REFUSED" and "rto" in policy.actions:
        return fallback or dialogue.line(lang, "refused")
    if c["reason_code"] == "ADDRESS_ISSUE":
        return dialogue.line(lang, "short_text")
    return fallback or dialogue.line(lang, "redirect")
