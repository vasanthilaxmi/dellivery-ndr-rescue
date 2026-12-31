"""Collect one draft across turns. A serviceability result applies only to the exact PIN checked."""

import re


def pin(text):
    pins = re.findall(r"(?<!\d)\d{5,6}(?!\d)", text)
    return pins[0] if len(pins) == 1 else ""


def serviceable(client, code):
    if not re.fullmatch(r"[0-9]{6}", code):
        return False
    result = client.get("/v1/pincodes/" + code).raise_for_status().json()
    return (
        str(result.get("pincode")) == code
        and result.get("valid") is True
        and result.get("serviceable") is True
    )


def plausible_place(s):
    return not re.search(
        r"[?@]|https?://|\b(?:you|youre|already|provided|told|saying|understand|"
        r"getting|why|what|which|dont|won't|don't|won’t|nahi|nhi|bhejungi|bhejunga|kyun|kya)\b",
        s, re.I,
    )


_PREFIX = ("I still need ", "Abhi yeh chahiye — ", "अभी ये जानकारी चाहिए — ", "இன்னும் தேவை — ", "ఇంకా ఇవి కావాలి — ")
_PLACE = (
    "Is that the city or the locality? Reply “city” or “locality”.",
    "Yeh city hai ya locality? “City” ya “locality” likhein.",
    "यह शहर है या इलाका? “शहर” या “इलाका” लिखें।",
    "இது நகரமா அல்லது பகுதியா? “நகரம்” அல்லது “பகுதி” என எழுதவும்.",
    "అది నగరమా లేదా ప్రాంతమా? “city” లేదా “locality” అని పంపండి.",
)


def collecting(body):
    """Only call with a server-authored prompt, never a customer message."""
    from .dialogue import LINES
    return bool(body and (body.startswith(_PREFIX + _PLACE) or body in LINES["address"]
                          or body in LINES["pin"]))


def missing(data, language):
    index = ("en", "hinglish", "hi", "ta", "te").index(language)
    labels = {
        "line1": ("house number and street", "ghar number aur gali", "घर नंबर और गली", "வீட்டு எண் மற்றும் தெரு", "ఇంటి నంబర్ మరియు వీధి"),
        "landmark": ("landmark (e.g. near a school)", "landmark (jaise near school)", "पहचान (जैसे स्कूल के पास)", "அடையாளம் (பள்ளி அருகில்)", "ల్యాండ్‌మార్క్ (ఉదా. స్కూల్ దగ్గర)"),
        "city": ("city (City: your town)", "shehar (City: naam)", "शहर (City: नाम)", "நகரம் (City: பெயர்)", "నగరం (City: పేరు)"),
        "pincode": ("six-digit pincode", "6 digit PIN", "छह अंकों का पिनकोड", "ஆறு இலக்க அஞ்சல் குறியீடு", "ఆరు అంకెల పిన్‌కోడ్"),
    }
    missing_fields = [v[index] for key,v in labels.items() if not data.get(key, "").strip()]
    if data.get("_locality") and not data.get("line1"):
        missing_fields[0] = ("house number", "ghar number", "घर नंबर", "வீட்டு எண்", "ఇంటి నంబర్")[index]
    ask = _PLACE[index] if data.get("_place") else ""
    if "line1" in data and re.fullmatch(r"[\d/ -]+[a-z]?", data["line1"], re.I):
        missing_fields.insert(0, ("street or locality", "gali ya locality", "गली या इलाका", "தெரு அல்லது பகுதி", "వీధి లేదా ప్రాంతం")[index])
    remaining = _PREFIX[index] + ", ".join(missing_fields) + "." if missing_fields else ""
    return " ".join(part for part in (ask, remaining) if part)


def collect_reply(text, previous):
    """A bare place is a candidate, never silently a city, landmark or street."""
    value = text.strip()
    label = value.casefold().strip(". !")
    data = dict(previous)
    if data.get("_place") and label in ("city", "town", "शहर", "நகரம்"):
        data["city"] = data.pop("_place")
        data["_explicit_city"] = True
    elif data.get("_place") and label in ("locality", "area", "street", "इलाका", "பகுதி"):
        data["_locality"] = data.pop("_place")
    elif match := re.fullmatch(r"(?:locality|area|street|इलाका|பகுதி)\s*:\s*([^,;]+)", value, re.I):
        data["_locality"] = match[1].strip()
        data.pop("_place", None)
    else:
        data = collect(value, previous)
        if previous.get("_explicit_city") and not data.get("city"):
            data["city"] = previous["city"]
        if label.startswith("city:") and data.get("city"):
            data["_explicit_city"] = True
        if data.get("city") != previous.get("city") or (
                data.get("line1") != previous.get("line1") and
                re.search(r"[^\W\d_]{2}", data.get("line1", ""))):
            data.pop("_place", None)
        needs_place = not data.get("line1") or re.fullmatch(r"[\d/ -]+[a-z]?", data["line1"], re.I)
        lm_match = (
            re.fullmatch(
                r"([^\d,;]+?)\s+(?:near|opposite|landmark|behind|beside)\s*:?\s+([^,;]+)",
                value,
                re.I,
            )
            if not re.search(r"[,;\n]", value) and not pin(value)
            else None
        )
        if lm_match and not data.get("landmark"):
            data["landmark"] = lm_match[2].strip(" ,.")
            left = lm_match[1].strip(" ,.")
            if (needs_place and not data.get("_locality") and not data.get("_place")
                    and left and len(left.split()) <= 3):
                data["_place"] = left
        elif (needs_place and not data.get("_locality") and data == previous
                and not re.search(r"\b(?:near|opposite|landmark|behind|beside|ke paas)\b|के पास|அருகில்", value, re.I)
                and label not in {"thanks", "hello", "okay", "fine", "please", "nothing",
                                  "done", "yes", "help", "address", "city", "locality"}
                and re.fullmatch(r"[^\W\d_][\w\u0900-\u097f\u0b80-\u0bff -]{3,48}", value)
                and not re.search(r"\d", value) and len(value.split()) <= 3):
            data["_place"] = value
    if data.get("line1") and data.get("_locality"):
        place = data.pop("_locality")
        if re.fullmatch(r"[\d/ -]+[a-z]?", data["line1"], re.I):
            data["line1"] += ", " + place
    return data


def collect(text, previous):
    data = dict(previous)
    if not plausible_place(text):
        return data
    code = pin(text)
    if code:
        data["pincode"] = code
    s = re.sub(
        r"^.*?(?:गलत है।|தவறு\.|galat hai\.|missing tha\.|full address:|wrong\.\s*(?:it is)?|new address:|address:)\s*",
        "",
        text,
        flags=re.I,
    )
    s = re.sub(
        r"(?:pin(?:\s*code)?|पिनकोड|பின்கோடு)?\s*[:\-]?\s*(?<!\d)\d{5,6}(?!\d)\s*(?:hai)?[.। ]*$",
        "",
        s,
        flags=re.I,
    )
    parts = [p.strip() for p in re.split(r"[,;\n]", s) if p.strip()]
    street = []
    marked = False
    for part in parts:
        if re.match(r"^(near|landmark|opposite)\b", part, re.I):
            marked = True
            data["landmark"] = re.sub(
                r"^(near|landmark|opposite)\s*:?\s*", "", part, flags=re.I
            )
        elif re.search(r" (?:ke paas|के पास|அருகில்)$", part, re.I):
            marked = True
            data["landmark"] = (
                part.rsplit(" ", 1)[0] if part.endswith("அருகில்") else part.rsplit(" ", 2)[0]
            )
        elif part.lower().startswith("city:"):
            data["city"] = part[5:].strip()
        elif marked and (street or data.get("line1")) and len(parts) > 1:
            data["city"] = part
        else:
            street.append(part)
    if street and re.search(r"\d", street[0]):
        if len(street) >= 3 and not marked and "landmark" not in data:
            data["city"] = street.pop()
            data["landmark"] = street.pop()
        if (
            len(street) == 2
            and "landmark" not in data
            and data.get("city")
            and re.search(
                r"school|temple|church|park|mall|mosque|bank|station|hospital|atm",
                street[1],
                re.I,
            )
        ):
            data["landmark"] = street.pop()
        data["line1"] = ", ".join(street)
        if not data.get("landmark") and not any(x.lower().startswith("city:") for x in parts):
            # A new, partial street cannot establish that the old city still applies.
            data.pop("city", None)
    elif len(street) == 1 and not code and data.get("line1") and not data.get("landmark"):
        # A standalone conversational reply is never an implicit landmark.
        if re.fullmatch(
            r"(?:[\w.-]+ ){0,4}(school|temple|church|park|mall|mosque|bank|station|hospital|atm|mandir)",
            street[0], re.I,
        ):
            data["landmark"] = street[0]
    return data


def complete(d):
    return (not d.get("_place")
            and all(d.get(k, "").strip() for k in ("city", "landmark", "line1", "pincode"))
            and any(c.isdigit() for c in d["line1"])
            and not re.fullmatch(r"[\d/ -]+[a-z]?", d["line1"], re.I))
