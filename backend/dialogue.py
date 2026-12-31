"""Local templates. Only validated fields can enter a courier request."""

import re

from . import slots

# Column order follows the supported languages.
LANGS = ("en", "hinglish", "hi", "ta", "te")
LINES = {
    "short_text": (
        "Please send a short text describing what you need for this delivery.",
        "Delivery ke liye kya chahiye? Chhote message mein batayein.",
        "डिलीवरी के लिए क्या चाहिए? छोटा संदेश लिखें।",
        "டெலிவரிக்கு என்ன உதவி வேண்டும்? சுருக்கமாக எழுதுங்கள்.",
        "ఈ డెలివరీ కోసం మీకు ఏ సహాయం కావాలో చిన్న సందేశంలో తెలియజేయండి.",
    ),
    "language_selected": (
        "I’ll reply in English.",
        "Ab main Hinglish mein jawab dunga.",
        "अब मैं हिंदी में जवाब दूँगा।",
        "இனி தமிழில் பதிலளிப்பேன்.",
        "ఇకపై నేను తెలుగులో సమాధానం ఇస్తాను.",
    ),
    "language_auto": (
        "I’ll follow the language you use.",
        "Aap jis language mein likhenge, main usi mein jawab dunga.",
        "आप जिस भाषा में लिखेंगे, मैं उसी में जवाब दूँगा।",
        "நீங்கள் எழுதும் மொழியில் பதிலளிப்பேன்.",
        "మీరు ఏ భాషలో రాస్తే అదే భాషలో సమాధానం ఇస్తాను.",
    ),
    "review": (
        "I’ve sent this to our delivery team for review. You can still reply here.",
        "Delivery team ab is request ko dekhegi. Aap yahin reply kar sakte hain.",
        "हमारी डिलीवरी टीम अनुरोध देखेगी। आप यहीं जवाब दे सकते हैं।",
        "எங்கள் டெலிவரி குழு இதைப் பார்க்கும். இங்கே பதிலளிக்கலாம்.",
        "మీ అభ్యర్థనను మా డెలివరీ బృందానికి పంపాను. మీరు ఇక్కడే రిప్లై ఇవ్వవచ్చు.",
    ),
    "retry": (
        "We couldn’t verify the update. Our delivery team will check it. Please don’t submit it again.",
        "Update verify nahi hua. Delivery team check karegi. Dobara request mat bhejiye.",
        "बदलाव की पुष्टि नहीं हुई। हमारी टीम जाँच करेगी। दोबारा अनुरोध न भेजें।",
        "மாற்றத்தை உறுதிப்படுத்த முடியவில்லை. எங்கள் குழு சரிபார்க்கும். மீண்டும் அனுப்ப வேண்டாம்.",
        "మార్పును నిర్ధారించలేకపోయాము. మా డెలివరీ బృందం పరిశీలిస్తుంది. దయచేసి మళ్లీ పంపవద్దు.",
    ),
    "reminder": (
        "Do you still need help with this delivery? Reply here or send STOP to opt out.",
        "Delivery mein madad chahiye? Yahin reply karein ya STOP bhejein.",
        "डिलीवरी में मदद चाहिए? यहीं जवाब दें या STOP भेजें।",
        "டெலிவரிக்கு உதவி வேண்டுமா? இங்கே பதிலளிக்கவும் அல்லது STOP அனுப்பவும்.",
        "ఈ డెలివరీ కోసం ఇంకా సహాయం కావాలా? ఇక్కడ రిప్లై ఇవ్వండి లేదా ఆపడానికి STOP పంపండి.",
    ),
    "later": (
        "You requested a later delivery. Which day and slot work for you?",
        "Baad mein delivery ke liye kaunsa din aur samay theek hai?",
        "आपको बाद में डिलीवरी चाहिए थी। कौन सा दिन और समय ठीक रहेगा?",
        "பிறகு டெலிவரி கேட்டீர்கள். எந்த நாள், நேரம் வசதி?",
        "మీరు తర్వాత డెలివరీ కోరారు. ఏ రోజు మరియు సమయం మీకు అనుకూలంగా ఉంటుంది?",
    ),
    "address": (
        "We couldn’t locate the address. Send house number and street, landmark, city and six-digit pincode, separated by commas.",
        "Pata nahi mila. Ghar number aur gali, landmark, city, 6 digit pincode comma se alag karke bhejein.",
        "पता नहीं मिला। घर नंबर और गली, लैंडमार्क, शहर और छह अंकों का पिनकोड कॉमा से अलग करके भेजें।",
        "முகவரி கிடைக்கவில்லை. வீட்டு எண் மற்றும் தெரு, அடையாளம், நகரம், ஆறு இலக்க அஞ்சல் குறியீட்டை காற்புள்ளியால் பிரித்து அனுப்பவும்.",
        "చిరునామా కనుగొనలేకపోయాము. ఇంటి నంబర్ మరియు వీధి, ల్యాండ్‌మార్క్, నగరం, ఆరు అంకెల పిన్‌కోడ్‌ను కామాలతో వేరు చేసి పంపండి.",
    ),
    "pin": (
        "Please check the six-digit pincode. We couldn’t verify service there. Send a different pincode.",
        "6 digit pincode check karein. Delivery verify nahi hui. Doosra pincode bhejein.",
        "छह अंकों का पिनकोड जाँचें। वहाँ सेवा की पुष्टि नहीं हुई। दूसरा पिनकोड भेजें।",
        "ஆறு இலக்க அஞ்சல் குறியீட்டைச் சரிபார்க்கவும். அங்கு சேவையை உறுதிசெய்ய முடியவில்லை. வேறு குறியீட்டை அனுப்பவும்.",
        "దయచేసి ఆరు అంకెల పిన్‌కోడ్‌ను తనిఖీ చేయండి. అక్కడ సేవను నిర్ధారించలేకపోయాము. వేరే పిన్‌కోడ్ పంపండి.",
    ),
    "address_confirm": (
        "Use this delivery address? {value}. Reply Yes or send a correction.",
        "Yeh pata confirm karein? {value}. Haan ya sahi pata bhejein.",
        "क्या यह पता सही है? {value}। हाँ लिखें या सही पता भेजें।",
        "இந்த முகவரி சரியா? {value}. ஆம் அல்லது திருத்தம் அனுப்பவும்.",
        "ఈ డెలివరీ చిరునామాను ఉపయోగించమంటారా? {value}. నిర్ధారించడానికి అవును పంపండి లేదా మార్పు పంపండి.",
    ),
    "address_done": (
        "Your delivery address has been updated.",
        "Delivery ka pata update ho gaya.",
        "डिलीवरी का पता बदल दिया गया है।",
        "டெலிவரி முகவரி புதுப்பிக்கப்பட்டது.",
        "మీ డెలివరీ చిరునామా అప్‌డేట్ చేయబడింది.",
    ),
    "online_only": (
        "Cash wasn’t ready. Would you like to switch to online payment?",
        "Cash nahi tha. Online pay karna chahenge?",
        "नकद तैयार नहीं था। क्या आप ऑनलाइन भुगतान करना चाहेंगे?",
        "பணம் தயாராக இல்லை. ஆன்லைனில் செலுத்த விரும்புகிறீர்களா?",
        "నగదు సిద్ధంగా లేదు. ఆన్‌లైన్ చెల్లింపుకు మారాలనుకుంటున్నారా?",
    ),
    "cash": (
        "Cash wasn’t ready. Would you like to switch to online payment or choose another delivery time?",
        "Cash nahi tha. Online pay karna hai ya doosra delivery time chahiye?",
        "नकद तैयार नहीं था। ऑनलाइन भुगतान करेंगे या दूसरा समय चुनेंगे?",
        "பணம் தயாராக இல்லை. ஆன்லைனில் செலுத்த விரும்புகிறீர்களா அல்லது வேறு நேரம் வேண்டுமா?",
        "నగదు సిద్ధంగా లేదు. ఆన్‌లైన్ చెల్లింపుకు మారతారా లేదా వేరే డెలివరీ సమయాన్ని ఎంచుకుంటారా?",
    ),
    "prepaid_confirm": (
        "Switch to prepaid and request a payment link? Reply Yes to confirm.",
        "Prepaid mein badal kar payment link mangvaun? Haan likhein.",
        "प्रीपेड में बदलकर भुगतान लिंक भेजें? हाँ लिखें।",
        "முன்பணமாக மாற்றி கட்டண இணைப்பை அனுப்பவா? ஆம் என எழுதவும்.",
        "ప్రీపెయిడ్‌కు మారి చెల్లింపు లింక్ పంపమంటారా? నిర్ధారించడానికి అవును అని పంపండి.",
    ),
    "prepaid_done": (
        "Payment link requested. Complete payment using the courier link. {value}",
        "Payment link mangvaya hai. Courier link se pay karein. {value}",
        "भुगतान लिंक माँगा गया है। कूरियर के लिंक से भुगतान करें। {value}",
        "கட்டண இணைப்பு கோரப்பட்டது. கூரியர் இணைப்பில் பணம் செலுத்துங்கள். {value}",
        "చెల్లింపు లింక్ అభ్యర్థించబడింది. కొరియర్ లింక్ ద్వారా చెల్లించండి. {value}",
    ),
    "refused": (
        "The courier recorded a refusal. Did someone at home order this, or should we return it?",
        "Courier ne refusal likha hai. Ghar mein kisi ne order kiya tha ya wapas bhejein?",
        "कूरियर ने मना करने की सूचना दी है। क्या घर में किसी ने ऑर्डर किया था या वापस भेजें?",
        "டெலிவரி மறுக்கப்பட்டது. வீட்டில் யாரேனும் ஆர்டர் செய்தார்களா அல்லது திருப்பி அனுப்பவா?",
        "కొరియర్ తిరస్కరించబడినట్లు నమోదు చేశారు. ఇంట్లో ఎవరైనా ఆర్డర్ చేశారా, లేదా వెనక్కి పంపమంటారా?",
    ),
    "rto_confirm": (
        "Please check with your household. Return this parcel to the sender? Reply Yes to confirm.",
        "Ghar par check kar lein. Parcel wapas bhejein? Haan likhein.",
        "घर में पूछ लें। पार्सल वापस भेज दें? हाँ लिखकर पुष्टि करें।",
        "வீட்டில் கேட்டுக்கொள்ளுங்கள். பார்சலைத் திருப்பி அனுப்பவா? ஆம் என உறுதிப்படுத்தவும்.",
        "దయచేసి ఇంట్లో వారిని అడగండి. ఈ పార్శిల్‌ను పంపినవారికి తిరిగి పంపమంటారా? నిర్ధారించడానికి అవును పంపండి.",
    ),
    "rto_done": (
        "Return to sender confirmed. Thank you for letting us know.",
        "Parcel ka return confirm ho gaya. Batane ke liye dhanyavaad.",
        "पार्सल की वापसी की पुष्टि हो गई। धन्यवाद।",
        "பார்சல் திருப்பி அனுப்புவது உறுதிசெய்யப்பட்டது. நன்றி.",
        "పంపినవారికి తిరిగి పంపడం నిర్ధారించబడింది. తెలియజేసినందుకు ధన్యవాదాలు.",
    ),
    "close_politely": (
        "Sorry for the trouble. I’ll close this chat. The delivery desk can help if needed.",
        "Pareshani ke liye maaf karein. Chat band kar raha hoon. Zarurat ho toh delivery team se sampark karein.",
        "परेशानी के लिए क्षमा करें। चैट बंद कर रहा हूँ। ज़रूरत पर डिलीवरी टीम से संपर्क करें।",
        "சிரமத்திற்கு மன்னிக்கவும். இந்த உரையாடலை முடிக்கிறேன். உதவிக்கு டெலிவரி குழுவைத் தொடர்பு கொள்ளலாம்.",
        "కలిగిన అసౌకర్యానికి క్షమించండి. ఈ చాట్‌ను మూసివేస్తున్నాను. అవసరమైతే డెలివరీ బృందం సహాయం చేస్తుంది.",
    ),
    "no_promise": (
        "I can’t offer refunds, discounts or free delivery. Would you like another delivery time or a return?",
        "Refund, discount ya free delivery nahi de sakte. Doosra time ya return chahiye?",
        "रिफंड, छूट या मुफ़्त डिलीवरी नहीं दे सकते। दूसरा समय या वापसी चाहेंगे?",
        "பணம் திரும்ப, தள்ளுபடி அல்லது இலவச டெலிவரி வழங்க முடியாது. வேறு நேரமா அல்லது திருப்பி அனுப்பவா?",
        "నేను రిఫండ్‌లు, డిస్కౌంట్లు లేదా ఉచిత డెలివరీని అందించలేను. వేరే డెలివరీ సమయం కావాలా లేదా రిటర్న్ చేయమంటారా?",
    ),
    "redirect": (
        "I can help with this delivery. Choose a new time, correct the address, pay online or request a return.",
        "Delivery ke liye naya time, pata, online payment ya return chunein.",
        "डिलीवरी के लिए नया समय, पता, ऑनलाइन भुगतान या वापसी चुनें।",
        "டெலிவரிக்கு புதிய நேரம், முகவரி, ஆன்லைன் கட்டணம் அல்லது திருப்பி அனுப்புதல் தேர்வு செய்யவும்.",
        "ఈ డెలివరీలో నేను సహాయం చేయగలను. కొత్త సమయం, చిరునామా మార్పు, ఆన్‌లైన్ చెల్లింపు లేదా రిటర్న్ ఎంచుకోండి.",
    ),
    "already": (
        "This request is already confirmed. No new change was made.",
        "Yeh request pehle se confirm hai. Koi naya badlav nahi hua.",
        "पहले ही पुष्टि हो चुकी है। कोई नया बदलाव नहीं हुआ।",
        "ஏற்கனவே உறுதியானது. புதிய மாற்றம் செய்யவில்லை.",
        "ఈ అభ్యర్థన ఇప్పటికే నిర్ధారించబడింది. కొత్త మార్పు చేయబడలేదు.",
    ),
    "thanks": (
        "You’re welcome! Let us know if you need anything else for this delivery.",
        "Aapka swagat hai! Delivery ke liye kuch aur chahiye toh batayein.",
        "आपका स्वागत है! इस डिलीवरी के लिए कोई और मदद चाहिए तो बताएं।",
        "நன்றி! இந்த டெலிவரிக்கு வேறு உதவி தேவைப்பட்டால் தெரிவிக்கவும்.",
        "ధన్యవాదాలు! ఈ డెలివరీ గురించి ఇంకేమైనా సహాయం కావాలంటే తెలియజేయండి.",
    ),
    "prepaid_locked": (
        "An online payment link has already been requested. To switch back to cash on delivery, please ask for our delivery team.",
        "Online payment link pehle hi manga ja chuka hai. Cash on delivery par wapas jaane ke liye delivery team se baat karein.",
        "ऑनलाइन भुगतान लिंक पहले ही माँगा जा चुका है। नकद पर वापस जाने के लिए हमारी टीम से बात करें।",
        "ஆன்லைன் கட்டண இணைப்பு ஏற்கனவே கோரப்பட்டது. நேரில் பணம் செலுத்த மாற்ற எங்கள் குழுவிடம் கேட்கவும்.",
        "ఆన్‌లైన్ చెల్లింపు లింక్ ఇప్పటికే అభ్యర్థించబడింది. మళ్లీ క్యాష్ ఆన్ డెలివరీకి మారడానికి మా డెలివరీ బృందాన్ని అడగండి.",
    ),
}
GREET = {
    "ADDRESS_ISSUE": "address",
    "FUTURE_DELIVERY_REQUESTED": "later",
    "CUSTOMER_REFUSED": "refused",
    "COD_NOT_READY": "cash",
}


def line(lang, key, value=""):
    return LINES[key][LANGS.index(lang or "en")].format(value=value)


def opening(lang, reason):
    if reason == "CUSTOMER_NOT_REACHABLE":
        return slots.reply(lang, 0)
    return line(lang, GREET.get(reason, "review"))


def prompt(lang, kind, payload):
    if kind == "reattempt":
        return slots.reply(lang, 1, payload)
    value = ""
    if kind == "address":
        value = ", ".join(payload[k] for k in ("line1", "landmark", "city", "pincode"))
    return line(lang, kind + "_confirm", value)


def schedule_text(db, chat, lang, payload, default, *, completed=False):
    if lang not in ("ta", "te"):
        return default
    # A short yes may follow the slot request. Explicit native script takes priority.
    rows = db.execute(
        """SELECT body FROM messages WHERE conversation_id=%s AND sender='customer'
           ORDER BY id DESC LIMIT 3""", (chat,),
    ).fetchall()
    for (text,) in rows:
        if lang == "ta":
            if re.search("[஀-௿]", text):
                break
            if slots.roman_tamil(text):
                window = ("kaalai", "madhiyam", "maalai")[slots.SLOTS.index(payload["slot"])]
                when = f"{payload['date']} {window}"
                if completed:
                    return f"{when} delivery urudhi seiyyappattadhu."
                return f"{when} delivery seiyalama? Urudhi seiya 'sari' endru sollunga."
        elif lang == "te":
            if re.search("[\u0c00-\u0c7f]", text):
                break
            if slots.roman_telugu(text):
                window = ("udayam", "madhyanam", "sayantram")[slots.SLOTS.index(payload["slot"])]
                when = f"{payload['date']} {window}"
                if completed:
                    return f"{when} delivery confirm ayindi."
                return f"{when} delivery cheyyamantara? Confirm cheyyadaniki 'avunu' ani cheppandi."
        if not slots.yes(text):
            break
    return default


def completed(lang, kind, payload, shipment):
    if kind == "reattempt":
        return slots.reply(lang, 2, payload)
    link = shipment.get("payment_link") or ""
    return line(
        lang,
        kind + "_done",
        link if kind == "prepaid" and link.startswith("https://") else "",
    )


def stop(text):
    """Recognize communication opt-outs without treating a landmark or parcel refusal as STOP."""
    text = " ".join(text.casefold().replace("’", "'").split()).strip(" .!।,?")
    text = re.sub(r"^(?:(?:please|pls|kindly)[, ]+)+", "", text)
    text = re.sub(r"[, ]+(?:please|pls|now|anymore)$", "", text)
    if re.fullmatch(
        r"(?:(?:stop|quit) (?:calling|contacting|texting|messaging|phoning)(?: me)?"
        r"|stop (?:all )?(?:calls|texts|messages|notifications)"
        r"|stop sending (?:me )?(?:any |more )?(?:messages|texts|notifications)"
        r"|(?:do not|don't|dont|never) (?:call|contact|text|message|phone) me(?: again)?"
        r"|(?:(?:messages?|msgs?|calls?|phone|sms|contact) (?:karna |bhejna )?)?band (?:karo|kijiye|kar do)"
        r"|(?:call|phone|message) mat (?:karo|karna)|बंद करो|कॉल मत करो)", text
    ):
        return True
    if re.fullmatch(
        r"(?:please )?(?:(?:messages?|msgs?) (?:mat bhej(?:o|na|iye)?|bhejna band karo)|"
        r"(?:don['’]?t|do not) (?:message me|send (?:me )?(?:any more )?messages)|"
        r"(?:मैसेज|संदेश) (?:मत भेज(?:ो|ना|ें)|भेजना बंद करो)|"
        r"(?:மெசேஜ்|செய்தி) அனுப்பாதீ(?:ங்க|ர்கள்)|(?:message|msg) anuppatheenga|"
        r"(?:మెసేజ్|మెసేజెస్|సందేశం|సందేశాలు) (?:పంపకండి|పంపించకండి|పంపొద్దు|ఆపండి)|"
        r"(?:కాల్|ఫోన్) (?:చేయకండి|చేయొద్దు)|సంప్రదించకండి|"
        r"(?:messages?|msgs?|calls?|sms) (?:pamp(?:a|i|incha)?kandi|pamp(?:o|va)ddu|a?apandi|chey(?:y)?(?:a|o)(?:kandi|ddu)|v?oddu|vaddu)|"
        r"(?:nannu )?(?:contact|call|message) chey(?:y)?(?:a|o)(?:kandi|ddu))"
        r"(?: please)?[.!। ]*", text
    ):
        return True
    return bool(
        re.fullmatch(
            r"(?:stop(?:\s+(?:bhejna band karo|messaging(?: me)?|messages?|sending messages))?|unsubscribe|do not contact me|संदेश बंद करें|நிறுத்து|ఆపండి)[!.। ]*",
            text,
            re.I,
        )
    )


def intent(text):
    s = text.casefold()
    if re.search(
        r"\b(idiots?|useless|pagal|bekaar|go to hell|stupid|fuck|shut up|bastard|asshole)\b|बेकार|பயனற்ற",
        s,
    ):
        return "close_politely"
    if re.search(r"(?:கேன்சல்|கேன்செல்|ரத்து|திருப்பி|\bcancel\b).*(?:வேண்டாம்|பண்ணாத|செய்யாத|அனுப்பாத)", s):
        return "redirect"
    if re.search(
        r"refund|discount|free delivery|cashback|छूट|रिफंड|தள்ளுபடி|பணம் திரும்ப|"
        r"\b(?:rupaye|rupees?|rs\.?|price|amount|bill)\s+(?:kam|less|off)\b|"
        r"\b(?:kam\s+(?:karo|kardo|kar\s+do|karna)|lower\s+(?:the\s+)?price|price\s+(?:cut|drop)|waive)\b",
        s,
    ):
        return "no_promise"
    if re.search(
        r"\b(human|operator|talk to someone|staff|speak to an agent)\b|इंसान|ஊழியர்|ఉద్యోగి|మనుషులు",
        s,
    ):
        return "review"
    if re.search(
        r"(?:don.t|do not|never|no|mat) (?:want to )?(?:cancel|return|pay)|वापस मत|रद्द मत|cancel mat|return mat|క్యాన్సిల్ చేయవద్దు",
        s,
    ):
        return "redirect"
    if re.search(
        r"cancel (?:the |my )?(?:slot|reschedule|reattempt)|don.t want (?:to pay|prepaid|online)|don.t return|no return",
        s,
    ):
        return "redirect"
    if re.search(
        r"\b(cancel|return|refuse|wapas|rto|not ordered|never ordered|never placed|didn.t order|did not order|don.t want|do not want|nahi chahiye)\b|वापस|रद्द|नहीं चाहिए|रिटर्न|திருப்பி|ரத்து|கேன்சல்|கேன்செல்|ஆர்டர் செய்யவில்லை|వెనక్కి|క్యాన్సిల్|వద్దు|ఆర్డర్ చేయలేదు",
        s,
    ):
        return "rto"
    if re.search(r"prepaid|pay online|online pay|^online$|\bupi\b|payment link|ऑनलाइन|ஆன்லை|ఆన్‌లైన్|ఆన్లైన్", s):
        return "prepaid"
    if re.search(
        r"address|landmark|pincode|पता|पिनकोड|முகவரி|பின்கோடு|\b\d{5,6}\b|\b(flat|house|plot)\s*\d",
        s,
    ):
        return "address"
    return None
