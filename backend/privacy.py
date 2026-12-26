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
    r"(?:\b(?:zero|one|two|three|four|five|six|seven|eight|nine)\b[\s,-]*){3}",
    re.I,
)
_PHONE = re.compile(r"(?<![\w+])(?:\+?91[ .-]?)?[6-9](?:[ .-]?[0-9]){9}(?!\w)")
_EMAIL = re.compile(r"(?<!\S)[\w.+-]+@[\w.-]+\.[a-z]{2,}(?=[\s,!?]|$)", re.I)
_NAME = re.compile(
    r"^(?:my name is|myself|mera naam|i am called)\s+[^\W\d_]+(?:[ '-][^\W\d_]+){0,3}(?=\s*[,;])",
    re.I,
)


def redact_for_model(text):
    """Extract only bounded contact fields. Never infer where a free-form address ends."""
    if len(text) > 350 or re.search(r"[\[\]<>]", text):
        return ""
    value = " ".join(text.replace("’", "'").split())
    if _LOCAL_ONLY.search(value):
        return ""
    value = _NAME.sub("[NAME]", value)
    value = _EMAIL.sub("[EMAIL]", value)
    value = _PHONE.sub("[PHONE]", value)
    value = re.sub(r"\b(?:my )?(?:phone|mobile|contact)(?: number)?(?: is)?\s+(?=\[PHONE\])",
                   "", value, flags=re.I)
    value = re.sub(r"\b(?:my )?email(?: is)?\s+(?=\[EMAIL\])", "", value, flags=re.I)
    remainder = re.sub(r"\[(?:NAME|EMAIL|PHONE)\]", " ", value)
    if re.search(r"\d|[@:/\\#_=]|[\u200b-\u200f\u202a-\u202e]|"
                 r"\b(?:phone|mobile|number|name|naam|email)\b", remainder, re.I):
        return ""
    return value
