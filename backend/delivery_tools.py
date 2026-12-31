"""Read-only functions for one authorized chat. Model arguments never identify a shipment."""
from datetime import date, timedelta
import re

import httpx

from . import address, conversation, dialogue, slots

TOOLS = {
    "get_shipment_status": "Check current shipment status or where this parcel is.",
    "get_booking_details": "Check whether a reattempt is actually booked, and its date and slot.",
    "get_delivery_failure_reason": "Explain why the previous delivery attempt failed.",
    "get_available_slots": "Explain permitted delivery dates, time windows and Sunday policy.",
    "get_address_policy": "Explain how to correct an address without collecting it here.",
    "check_pincode_serviceability": "Check delivery coverage for the locally supplied postal code.",
}


def calendar(today):
    return [{"offset": i, "date": d.isoformat(), "weekday": d.strftime("%A"),
             "allowed": slots.allowed(d, today)}
            for i in range(4) for d in (today + timedelta(days=i),)]


def pin_query(text):
    code = address.pin(text)
    if (len(code) == 6 and len(re.findall(r"\d", text)) == 6
            and re.search(r"\b(?:serviceable|serviceability|coverage|serve|deliver(?:y)?)\b", text, re.I)
            and re.search(r"\?|\b(?:can|do|does|is|check|available)\b", text, re.I)
            and not re.search(r"[,;]|\b(?:flat|house|road|street|address|change|near|landmark)\b", text, re.I)):
        return code
    return ""


def coverage_question(text):
    """Only standalone coverage questions. Leave addresses and mixed requests to the chat."""
    pin = address.pin(text)
    if not re.fullmatch(r"[0-9]{6}", pin):
        return ""
    question = " ".join(text.lower().split()).rstrip("?.! ").replace(pin, "#")
    area = r"(?:(?:pin(?: ?code)?|postal code) ?)?#"
    if re.fullmatch(
        rf"(?:(?:do|can|will) you (?:deliver|serve)(?: to| in| at)? {area}"
        rf"|is {area} (?:serviceable|covered)"
        rf"|is delivery (?:available|possible) (?:at|to|for|in) {area}"
        rf"|check (?:delivery )?(?:coverage|serviceability)(?: for| at| in)? {area}"
        r"|check pin(?: ?code)? #)", question,
    ):
        return pin
    return ""


def other_shipment(text):
    return bool(re.search(
        r"\b(?:awb|waybill|tracking\s*(?:id|number)|(?:another|other|someone else.s)\s+(?:order|shipment|parcel))\b",
        text, re.I))


def read(name, c, reason, api_factory, code, today):
    if name not in TOOLS:
        raise ValueError("Unknown read")
    if name == "get_delivery_failure_reason":
        return reason if reason in REASONS else "unknown"
    if name == "get_available_slots":
        return "slots"
    if name == "get_address_policy":
        return "address_policy"
    if name == "check_pincode_serviceability":
        if not code:
            return "need_pin"
        try:
            with api_factory() as api:
                data = api.get("/v1/pincodes/" + code).raise_for_status().json()
            if (not isinstance(data, dict) or str(data.get("pincode")) != code
                    or data.get("valid") is not True or type(data.get("serviceable")) is not bool):
                return "unknown"
            return "covered" if data["serviceable"] else "uncovered"
        except (httpx.HTTPError, ValueError):
            return "unknown"
    with api_factory() as api:
        data = conversation.shipment(api, c["awb"])
    if not data:
        return "unknown"
    state = data.get("status")
    if state == "REATTEMPT_SCHEDULED":
        appointment = data.get("next_attempt")
        if isinstance(appointment, dict) and appointment.get("slot") in slots.SLOTS:
            try:
                day = date.fromisoformat(appointment["date"])
                return ("scheduled", day.isoformat(), appointment["slot"])
            except (ValueError, KeyError, TypeError):
                pass
        return "unknown"
    if state == "NDR" and name == "get_booking_details":
        return "not_booked"
    return state if isinstance(state, str) and state in STATUSES else "unknown"


REASONS = {
    "CUSTOMER_NOT_REACHABLE": ("The courier could not reach the customer.", "Courier contact nahi kar paya.", "कूरियर संपर्क नहीं कर पाया।", "வாடிக்கையாளரை தொடர்பு கொள்ள முடியவில்லை.", "కొరియర్ కస్టమర్‌ను సంప్రదించలేకపోయారు."),
    "CUSTOMER_REFUSED": ("The courier recorded a refusal on the previous attempt.", "Courier ne delivery refuse hona record kiya.", "कूरियर ने पिछली बार डिलीवरी लेने से इनकार दर्ज किया।", "முந்தைய முறை பார்சல் மறுக்கப்பட்டதாக பதிவு உள்ளது.", "గత ప్రయత్నంలో కస్టమర్ తిరస్కరించినట్లు కొరియర్ నమోదు చేశారు."),
    "FUTURE_DELIVERY_REQUESTED": ("A later delivery was requested.", "Baad mein delivery maangi gayi thi.", "बाद में डिलीवरी का अनुरोध था।", "பிறகு டெலிவரி கேட்கப்பட்டது.", "తర్వాత డెలివరీ చేయమని కోరబడింది."),
    "COD_NOT_READY": ("The courier recorded that cash was unavailable.", "Cash ready nahi tha.", "नकद उपलब्ध नहीं था।", "பணம் தயாராக இல்லை.", "నగదు అందుబాటులో లేదని కొరియర్ నమోదు చేశారు."),
    "ADDRESS_ISSUE": ("The courier could not locate the address.", "Courier ko pata nahi mila.", "कूरियर को पता नहीं मिला।", "முகவரியைக் கண்டுபிடிக்க முடியவில்லை.", "కొరియర్ చిరునామాను కనుగొనలేకపోయారు."),
}
STATUSES = {
    "NDR": ("The last delivery attempt failed. No live location is available.", "Pichhli delivery nahi hui. Live location nahi hai.", "पिछली डिलीवरी नहीं हुई। लाइव लोकेशन उपलब्ध नहीं है।", "முந்தைய டெலிவரி நடக்கவில்லை. நேரடி இருப்பிடம் கிடைக்கவில்லை.", "చివరి డెలివరీ ప్రయత్నం విఫలమైంది. లైవ్ లొకేషన్ అందుబాటులో లేదు."),
    "DELIVERED": ("The courier marked this parcel delivered.", "Courier ne delivered mark kiya hai.", "कूरियर ने डिलीवरी दर्ज की है।", "டெலிவரி செய்யப்பட்டதாகப் பதிவு உள்ளது.", "కొరియర్ ఈ పార్శిల్‌ను డెలివరీ అయినట్లు గుర్తించారు."),
    "OUT_FOR_DELIVERY": ("Your parcel is out for delivery.", "Parcel delivery ke liye nikla hai.", "पार्सल डिलीवरी के लिए निकल चुका है।", "பார்சல் டெலிவரிக்கு புறப்பட்டது.", "మీ పార్శిల్ డెలివరీ కోసం బయలుదేరింది."),
    "IN_TRANSIT": ("Your parcel is in transit.", "Parcel raste mein hai.", "पार्सल रास्ते में है।", "பார்சல் பயணத்தில் உள்ளது.", "మీ పార్శిల్ ప్రయాణంలో ఉంది."),
    "RTO_CONFIRMED": ("The courier confirmed a return to the sender.", "Return confirm ho gaya hai.", "वापसी की पुष्टि हो गई है।", "திருப்பி அனுப்புவது உறுதியானது.", "పంపినవారికి తిరిగి పంపడాన్ని కొరియర్ నిర్ధారించారు."),
}
LINES = {
    **REASONS, **STATUSES,
    "private": ("I can only help with this shipment.", "Sirf is parcel ki madad kar sakta hoon.", "मैं केवल इसी पार्सल की मदद कर सकता हूँ।", "இந்தப் பார்சலுக்கு மட்டுமே உதவ முடியும்.", "నేను ఈ షిప్‌మెంట్‌కు మాత్రమే సహాయం చేయగలను."),
    "unknown": ("I couldn’t verify that. Please try again or ask for an agent.", "Verify nahi hua. Dobara poochhein ya agent se baat karein.", "पुष्टि नहीं हुई। फिर पूछें या एजेंट से बात करें।", "சரிபார்க்க முடியவில்லை. மீண்டும் முயலவும் அல்லது ஊழியரைக் கேட்கவும்.", "దానిని నిర్ధారించలేకపోయాను. దయచేసి మళ్లీ ప్రయత్నించండి లేదా సిబ్బందిని అడగండి."),
    "scheduled": ("The courier has scheduled another attempt for {day}, {slot}.", "Agli delivery {day}, {slot} ke liye book hai.", "अगली डिलीवरी {day}, {slot} के लिए तय है।", "அடுத்த டெலிவரி {day} {slot} எனப் பதிவாகியுள்ளது.", "కొరియర్ {day}, {slot} కోసం మరో ప్రయత్నాన్ని షెడ్యూల్ చేశారు."),
    "not_booked": ("The courier shows no confirmed reattempt yet.", "Abhi nayi delivery confirm nahi hui.", "अभी नई डिलीवरी तय नहीं हुई है।", "புதிய டெலிவரி இன்னும் உறுதியாகவில்லை.", "కొరియర్ ఇంకా నిర్ధారించిన రీ-అటెంప్ట్ చూపడం లేదు."),
    "slots": ("No deliveries on Sundays. Available dates are {day}. Choose morning, afternoon or evening.", "Sunday ko delivery nahi hoti. {day} mein subah, dopahar ya shaam chunein.", "रविवार को डिलीवरी नहीं होती। {day} में सुबह, दोपहर या शाम चुनें।", "ஞாயிறு டெலிவரி இல்லை. {day} காலை, மதியம் அல்லது மாலை தேர்வு செய்யவும்.", "ఆదివారాలు డెలివరీ లేదు. అందుబాటులో ఉన్న తేదీలు {day}. ఉదయం, మధ్యాహ్నం లేదా సాయంత్రం ఎంచుకోండి."),
    "address_policy": ("You can request an address correction. We check the PIN and ask you to confirm before updating.", "Pata badal sakte hain. PIN check karke confirmation lenge.", "पता बदल सकते हैं। पिन जाँचकर आपकी पुष्टि लेंगे।", "முகவரியை மாற்றலாம். அஞ்சல் குறியீட்டைச் சரிபார்த்து உறுதி கேட்போம்.", "మీరు చిరునామా సవరణను అభ్యర్థించవచ్చు. అప్‌డేట్ చేయడానికి ముందు మేము PIN తనిఖీ చేసి నిర్ధారణ అడుగుతాము."),
    "need_pin": ("Please include one six-digit PIN in your coverage question.", "Coverage ke sawal mein 6 digit PIN likhein.", "सेवा पूछते समय छह अंकों का पिन दें।", "சேவையைச் சரிபார்க்க ஆறு இலக்க அஞ்சல் குறியீட்டைச் சேர்க்கவும்.", "మీ కవరేజ్ ప్రశ్నలో ఆరు అంకెల PIN చేర్చండి."),
    "covered": ("The courier serves this PIN code.", "Is PIN par delivery hoti hai.", "इस पिन पर सेवा उपलब्ध है।", "இந்த அஞ்சல் குறியீட்டில் சேவை உள்ளது.", "కొరియర్ ఈ PIN కోడ్‌కు సేవ అందిస్తారు."),
    "uncovered": ("The courier does not serve this PIN code.", "Is PIN par delivery nahi hoti.", "इस पिन पर सेवा उपलब्ध नहीं है।", "இந்த அஞ்சல் குறியீட்டில் சேவை இல்லை.", "కొరియర్ ఈ PIN కోడ్‌కు సేవ అందించరు."),
}


def render(result, lang, today):
    key, day, window = result if isinstance(result, tuple) else (result, "", "")
    if key == "slots":
        day = ", ".join(row["date"] for row in calendar(today) if row["allowed"])
    if window:
        window = slots.WORDS[lang][slots.SLOTS.index(window)]
    return LINES[key][dialogue.LANGS.index(lang)].format(day=day, slot=window)
