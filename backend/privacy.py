"""Conservative staff display. Never send chat text to application logs."""

import re

from . import dialogue, followup, slots


def safe_message(body, actor, address_case):
    if actor == "customer":
        # Free-form customer input may contain names, addresses or contact numbers.
        if dialogue.stop(body):
            return "STOP"
        if slots.yes(body):
            return "Affirmative reply"
        if address_case:
            # Display only a safe summary for narrowly recognized requests.
            intent = followup.local_intent(body)
            label = {
                "withhold": "Declined to share details",
                "rto": "Requested a return",
                "decline": "Declined",
                "unsure": "Undecided",
                "prepaid": "Requested online payment",
                "cash_short": "Cash unavailable",
                "status": "Asked about shipment status",
            }.get(intent)
            if label:
                return label
            if (slot := followup.slot_fragment(body)):
                return "Delivery window: " + slot
        if address_case or dialogue.intent(body) == "address" or re.search(
            r"\b(?:near|opposite|landmark|city:|ke paas|mandir|temple|school)\b|के पास|அருகில்|^city\s*:|^\s*\d+[-/,]", body, re.I
        ):
            return "[Address or private reply hidden]"
        if re.search(
            r"\d{5}|\d[ .()-]*\d[ .()-]*\d[ .()-]*\d[ .()-]*\d|@|https?://|street|road|apartment|lane|नगर|தெரு",
            body,
            re.I,
        ):
            return "[Private details hidden]"
    if actor == "ai" and any(
        body.startswith(s.split("{value}")[0]) for s in dialogue.LINES["address_confirm"]
    ):
        return "[Address confirmation hidden]"
    if actor == "ops" and (
        re.search(
            r"\d|@|\b(?:street|road|flat|lane|apartment|house|pin|address)\b",
            body,
            re.I,
        )
        or address_case
    ):
        return "[Private staff message hidden]"
    return re.sub(r"https?://\S+", "[Link hidden]", body)


# Keep address collection, credentials, links and shipment identifiers local.
# A "safe" fragment is still subject to the outbound vocabulary check.
_LOCAL_ONLY = re.compile(
    r"\b(?:awb|waybill|tracking|address|adress|addr|pin(?:code)?|flat|apt|building|"
    r"apartment|street|st|plot|road|rd|lane|nagar|block|floor|landmark|near|opposite|"
    r"city|house|village|colony|sector|society|gali|mandir|behind|beside|"
    r"otp|password|refund|discount|cashback|https?|www)\b|"
    r"पता|पिनकोड|गली|नगर|मकान|के पास|முகவரி|எண்|தெரு|அருகில்|"
    r"చిరునామా|పిన్|వీధి|నగర్|ఇల్లు|దగ్గర|"
    r"(?:\b(?:zero|one|two|three|four|five|six|seven|eight|nine)\b[\s,-]*){3}",
    re.I,
)
_PHONE = re.compile(r"(?<![\w+])(?:\+?91[ .-]?)?[6-9](?:[ .-]?[0-9]){9}(?!\w)")
_EMAIL = re.compile(r"(?<!\S)[\w.+-]+@[\w.-]+\.[a-z]{2,}(?=[\s,!?]|$)", re.I)
_NAME = re.compile(
    r"^(?:my name is|myself|mera naam|i am called)\s+[^\W\d_]+(?:[ '-][^\W\d_]+){0,3}(?=\s*[,;])",
    re.I,
)
_STOP_TOKENS = frozenset({
    "road", "street", "lane", "near", "opposite", "behind", "beside",
    "flat", "house", "plot", "floor", "block", "sector", "colony",
    "nagar", "city", "town", "village", "india", "home", "office",
})


def customer_tokens(shipment):
    """Extract customer-specific PII tokens from an in-memory TMS shipment snapshot."""
    if not isinstance(shipment, dict):
        return {"names": (), "phones": (), "addresses": ()}
    customer = shipment.get("customer") or {}
    address = shipment.get("address") or {}
    names = []
    raw_name = str(customer.get("name") or "").strip()
    if len(raw_name) >= 3:
        names.append(raw_name)
        for part in re.findall(r"[^\W\d_]{3,}", raw_name):
            if part.casefold() not in _STOP_TOKENS:
                names.append(part)

    phones = []
    raw_phone = re.sub(r"\D", "", str(customer.get("phone") or ""))
    if len(raw_phone) >= 10:
        phones.append(raw_phone[-10:])

    addresses = []
    for key in ("line1", "landmark", "city", "pincode"):
        val = str(address.get(key) or "").strip()
        if not val:
            continue
        if key == "pincode" and len(val) >= 5:
            addresses.append(val)
            continue
        for part in re.findall(r"[\w\u0900-\u097f\u0b80-\u0bff\u0c00-\u0c7f]{3,}", val):
            if part.casefold() not in _STOP_TOKENS and not part.isdigit():
                addresses.append(part)

    return {
        "names": tuple(dict.fromkeys(sorted(names, key=len, reverse=True))),
        "phones": tuple(dict.fromkeys(phones)),
        "addresses": tuple(dict.fromkeys(sorted(addresses, key=len, reverse=True))),
    }


def _mask_customer_tokens(text, tokens):
    value = text
    for phone in tokens.get("phones", ()):
        value = re.sub(rf"(?<!\d)(?:\+?91[ .-]?)?{re.escape(phone)}(?!\d)", "[PHONE]", value)
    for name in tokens.get("names", ()):
        value = re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", "[NAME]", value, flags=re.I)
    for addr in tokens.get("addresses", ()):
        value = re.sub(rf"(?<!\w){re.escape(addr)}(?!\w)", "[ADDRESS]", value, flags=re.I)
    return value


def redact_for_model(text, *, allow_markers=False):
    """Extract only bounded contact fields. Never infer where a free-form address ends."""
    if len(text) > 350 or (not allow_markers and re.search(r"[\[\]<>]", text)):
        return ""
    value = " ".join(slots.extract_temporal_for_model(text).replace("’", "'").split())
    if _LOCAL_ONLY.search(value):
        return ""
    value = _NAME.sub("[NAME]", value)
    value = _EMAIL.sub("[EMAIL]", value)
    value = _PHONE.sub("[PHONE]", value)
    value = re.sub(r"\b(?:my )?(?:phone|mobile|contact)(?: number)?(?: is)?\s+(?=\[PHONE\])",
                   "", value, flags=re.I)
    value = re.sub(r"\b(?:my )?email(?: is)?\s+(?=\[EMAIL\])", "", value, flags=re.I)
    remainder = re.sub(r"\[(?:NAME|EMAIL|PHONE|TIME_CONSTRAINT)\]", " ", value)
    if re.search(r"\d|[@:/\\#_=]|[\u200b-\u200f\u202a-\u202e]|"
                 r"\b(?:phone|mobile|number|name|naam|email)\b", remainder, re.I):
        return ""
    return value


def redact_with_layers(text, *, shipment=None, ner_runners=None):
    """Multi-layer PII masking on a working copy:

    1. Pre-masking temporal extraction (e.g. 'after 6 PM' -> 'after [TIME_CONSTRAINT]').
    2. Length, bracket, and local-only address/credential checks.
    3. Regex PII masking ([NAME], [EMAIL], [PHONE]).
    4. Live TMS DB customer token matching ([NAME], [PHONE], [ADDRESS]).
    5. Script-aware local Multilingual NER ([NAME], [ADDRESS]).
    6. Residual digit/symbol safety check; returns '' if uncertain.
    """
    from . import ner

    if not text or len(text) > 350 or re.search(r"[\[\]<>]", text):
        return ""
    working = " ".join(slots.extract_temporal_for_model(text).replace("’", "'").split())
    if _LOCAL_ONLY.search(working):
        return ""
    working = _NAME.sub("[NAME]", working)
    working = _EMAIL.sub("[EMAIL]", working)
    working = _PHONE.sub("[PHONE]", working)
    working = re.sub(r"\b(?:my )?(?:phone|mobile|contact)(?: number)?(?: is)?\s+(?=\[PHONE\])",
                     "", working, flags=re.I)
    working = re.sub(r"\b(?:my )?email(?: is)?\s+(?=\[EMAIL\])", "", working, flags=re.I)
    if shipment is not None:
        working = _mask_customer_tokens(working, customer_tokens(shipment))
    working, uncertain = ner.mask_entities(working, runners=ner_runners)
    if uncertain:
        return ""
    remainder = re.sub(r"\[(?:NAME|EMAIL|PHONE|ADDRESS|TIME_CONSTRAINT)\]", " ", working)
    if re.search(r"\d|[@:/\\#_=]|[\u200b-\u200f\u202a-\u202e]|"
                 r"\b(?:phone|mobile|number|name|naam|email)\b", remainder, re.I):
        return ""
    return working

