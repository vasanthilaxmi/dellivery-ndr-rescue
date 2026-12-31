"""200-case synthetic NER & privacy evaluation across 7 language modes.

Run locally after installing requirements.txt + requirements-ml.txt:
    set ENABLE_LOCAL_NER=true
    python tests/eval_ner_200.py
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend import ner, privacy

NAMES = [
    ("Aarav Sharma", "en"), ("Priya Nair", "en"), ("Rohan Verma", "hinglish"),
    ("Sneha Reddy", "te_roman"), ("Karthik Subramanian", "ta_roman"),
    ("Ananya Iyer", "en"), ("Vikram Patel", "hinglish"), ("Divya Krishnan", "ta_roman"),
    ("Suresh Babu", "te_roman"), ("Meera Joshi", "en"),
    ("राहुल शर्मा", "hi"), ("प्रिया वर्मा", "hi"), ("अमित कुमार", "hi"),
    ("கார்த்திக் ராஜா", "ta"), ("மீனாட்சி சுந்தரம்", "ta"),
    ("కిరణ్ రావు", "te"), ("లక్ష్మి దేవి", "te"), ("సురేష్ బాబు", "te"),
]

ADDRESSES = [
    ("Flat 12, Jubilee Hills, Hyderabad 500033", "en"),
    ("4-34, Mondikunta, Khammam 507116", "en"),
    ("B-14, Indiranagar, Bengaluru 560038", "en"),
    ("22, Anna Nagar, Chennai 600040", "ta_roman"),
    ("Plot 9, Madhapur, Hyderabad 500081", "te_roman"),
    ("18, Andheri West, Mumbai 400053", "hinglish"),
    ("१२३, गांधी नगर, दिल्ली", "hi"),
    ("24, అమీర్‌పేట్, హైదరాబాద్", "te"),
    ("10, தி நகர், சென்னை", "ta"),
]

TEMPLATES = {
    "en": [
        ("My name is {name}, deliver tomorrow evening", True, False),
        ("Please give it to {name} after 6 PM", True, False),
        ("Deliver to {addr}", False, True),
        ("Tomorrow evening works for me", False, False),
        ("Deliver after 6 PM please", False, False),
        ("Send me a UPI payment link", False, False),
    ],
    "hinglish": [
        ("Mera naam {name} hai, kal shaam bhejdo", True, False),
        ("Kal {name} ko de dena", True, False),
        ("Naya pata {addr}", False, True),
        ("Kal shaam ko bhej dena pls", False, False),
        ("Parso dopahar theek rahega", False, False),
    ],
    "hi": [
        ("मेरा नाम {name} है, कल शाम भेजें", True, False),
        ("कृपया {name} को दे दें", True, False),
        ("नया पता {addr}", False, True),
        ("कल शाम को डिलीवरी करें", False, False),
    ],
    "ta_roman": [
        ("En peyar {name}, naalaiku maalai anuppunga", True, False),
        ("{name} kitta kodunga", True, False),
        ("Naalaiku kaalaila varuven", False, False),
    ],
    "ta": [
        ("என் பெயர் {name}, நாளை மாலை அனுப்புங்கள்", True, False),
        ("புதிய முகவரி {addr}", False, True),
        ("நாளை காலை டெலிவரி செய்யுங்கள்", False, False),
    ],
    "te_roman": [
        ("Naa peru {name}, repu sayantram pampandi", True, False),
        ("{name} ki ivvandi", True, False),
        ("Repu sayantram pampandi", False, False),
    ],
    "te": [
        ("నా పేరు {name}, రేపు సాయంత్రం పంపండి", True, False),
        ("కొత్త చిరునామా {addr}", False, True),
        ("రేపు ఉదయం డెలివరీ చేయండి", False, False),
    ],
}


def build_cases(total=200):
    cases = []
    langs = list(TEMPLATES.keys())
    idx = 0
    while len(cases) < total:
        lang = langs[idx % len(langs)]
        tmpl, has_name, has_addr = TEMPLATES[lang][idx % len(TEMPLATES[lang])]
        name = NAMES[idx % len(NAMES)][0]
        addr = ADDRESSES[idx % len(ADDRESSES)][0]
        if has_name and lang in ("hi", "ta", "te"):
            matching = [n for n, l in NAMES if l == lang]
            if matching:
                name = matching[idx % len(matching)]
        if has_addr and lang in ("hi", "ta", "te"):
            matching_a = [a for a, l in ADDRESSES if l == lang]
            if matching_a:
                addr = matching_a[idx % len(matching_a)]
        text = tmpl.format(name=name, addr=addr)
        cases.append({
            "id": len(cases) + 1,
            "lang": lang,
            "text": text,
            "secret_name": name if has_name else None,
            "secret_addr": addr if has_addr else None,
        })
        idx += 1
    return cases


def main():
    cases = build_cases(200)
    print(f"Generated {len(cases)} synthetic cases across 7 language modes.")
    print(f"ENABLE_LOCAL_NER={os.getenv('ENABLE_LOCAL_NER', 'false')}")

    leaks = 0
    blocked_or_local = 0
    passed = 0

    for case in cases:
        masked = privacy.redact_with_layers(case["text"])
        if not masked:
            # Blocked by privacy gate / local-only rule (safe: nothing leaked to LLM)
            blocked_or_local += 1
            passed += 1
            continue

        leaked = False
        if case["secret_name"] and case["secret_name"].lower() in masked.lower():
            leaked = True
        if case["secret_addr"] and any(
            tok.lower() in masked.lower()
            for tok in case["secret_addr"].split()
            if len(tok) > 3 and not tok.isdigit()
        ):
            leaked = True

        if leaked:
            leaks += 1
            print(f"[LEAK][{case['lang']}] #{case['id']}: raw={case['text']!r} -> masked={masked!r}")
        else:
            passed += 1

    print(f"Summary: total={len(cases)}, safe={passed}, blocked_local={blocked_or_local}, leaks={leaks}")
    if not ner.enabled():
        print("NOTE: ENABLE_LOCAL_NER is false. Set ENABLE_LOCAL_NER=true locally after installing requirements-ml.txt to evaluate transformer NER models.")


if __name__ == "__main__":
    main()
