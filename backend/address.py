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


def collect(text, previous):
    data = dict(previous)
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
        elif street and marked and len(parts) > 1:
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
    elif len(street) == 1 and not code and data.get("line1") and not data.get("landmark"):
        data["landmark"] = street[0]
    return data


def complete(d):
    return all(d.get(k, "").strip() for k in ("city", "landmark", "line1", "pincode")) and any(
        c.isdigit() for c in d["line1"]
    )
