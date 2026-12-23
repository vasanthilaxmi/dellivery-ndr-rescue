"""Conservative staff display. Never send chat text to application logs."""

import re

from . import dialogue, slots


def safe_message(body, actor, address_case):
    if actor == "customer":
        # Free-form customer input may contain names, addresses or contact numbers.
        if dialogue.stop(body):
            return "STOP"
        if slots.yes(body):
            return "✓ Confirmed"
        if address_case or dialogue.intent(body) == "address":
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
