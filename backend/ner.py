"""Script-aware local Multilingual NER for PII masking.

Runs in-process (zero external API calls). Uses:
- ai4bharat/IndicNER for native Indic scripts (Hindi, Tamil, Telugu)
- Davlan/xlm-roberta-base-wikiann-ner for Latin-script names/locations
  (English, Hinglish, Romanized Tamil, Romanized Telugu)
- shiprocket-ai/open-tinybert-indian-address-ner for Romanized Indian addresses

Lazy-loaded and configurable via environment variables so unit tests and
lightweight local runs work without downloading multi-hundred-MB weights.
"""

import logging
import os
import re
from threading import Lock

log = logging.getLogger(__name__)

_INDIC_SCRIPT = re.compile(r"[\u0900-\u097f\u0b80-\u0bff\u0c00-\u0c7f]")
_PROTECTED_SPAN = re.compile(r"\[(?:NAME|PHONE|EMAIL|ADDRESS|TIME:[^\]]+|DATE:[^\]]+)\]")

_lock = Lock()
_pipelines = {}
_load_failed = set()

_PERSON_LABELS = {"PER", "PERSON", "B-PER", "I-PER"}
_ADDRESS_LABELS = {
    "LOC", "GPE", "ADDR", "ADDRESS", "B-LOC", "I-LOC",
    "HOUSE_NO", "BUILDING", "FLOOR", "STREET", "ROAD", "LANE",
    "LANDMARK", "LOCALITY", "SUB_LOCALITY", "AREA", "COLONY",
    "SECTOR", "CITY", "TOWN", "VILLAGE", "DISTRICT", "STATE", "PINCODE",
}


def enabled():
    return os.getenv("ENABLE_LOCAL_NER", "").strip().lower() == "true"


def detect_script(text):
    """Return 'indic' if Devanagari, Tamil, or Telugu characters are present, else 'latin'."""
    return "indic" if _INDIC_SCRIPT.search(text or "") else "latin"


def _model_name(kind):
    defaults = {
        "indic": "ai4bharat/IndicNER",
        "latin": "Davlan/xlm-roberta-base-wikiann-ner",
        "address": "shiprocket-ai/open-tinybert-indian-address-ner",
    }
    env_keys = {
        "indic": "INDIC_NER_MODEL",
        "latin": "LATIN_NER_MODEL",
        "address": "ADDRESS_NER_MODEL",
    }
    return os.getenv(env_keys[kind], defaults[kind]).strip()


def _get_pipeline(kind):
    if kind in _pipelines:
        return _pipelines[kind]
    if kind in _load_failed:
        return None
    with _lock:
        if kind in _pipelines:
            return _pipelines[kind]
        if kind in _load_failed:
            return None
        try:
            from transformers import pipeline

            name = _model_name(kind)
            if not name:
                _load_failed.add(kind)
                return None
            pipe = pipeline(
                "token-classification",
                model=name,
                aggregation_strategy="simple",
            )
            _pipelines[kind] = pipe
            return pipe
        except Exception as exc:
            log.warning("Local NER model '%s' unavailable: %s", kind, exc)
            _load_failed.add(kind)
            return None


def _normalize_tag(raw_tag):
    tag = str(raw_tag or "").upper().strip()
    if tag.startswith(("B-", "I-")):
        tag = tag[2:]
    if tag in _PERSON_LABELS:
        return "[NAME]"
    if tag in _ADDRESS_LABELS:
        return "[ADDRESS]"
    return None


def _overlaps_protected(start, end, protected_ranges):
    return any(not (end <= p_start or start >= p_end) for p_start, p_end in protected_ranges)


def mask_entities(text, *, runners=None, min_score=0.65):
    """Mask person names and address/location entities using script-aware local NER.

    Returns (masked_text, uncertain):
    - masked_text: text with detected spans replaced by [NAME] / [ADDRESS]
    - uncertain: True if NER was enabled but failed/low-confidence on suspicious spans
    """
    if not text or (not enabled() and runners is None):
        return text, False

    script = detect_script(text)
    kinds = ["indic"] if script == "indic" else ["latin", "address"]

    protected_ranges = [(m.start(), m.end()) for m in _PROTECTED_SPAN.finditer(text)]
    replacements = []
    uncertain = False
    any_runner = False

    for kind in kinds:
        pipe = runners.get(kind) if runners is not None else _get_pipeline(kind)
        if pipe is None:
            continue
        any_runner = True
        try:
            entities = pipe(text) or []
        except Exception as exc:
            log.warning("Local NER inference failed (%s): %s", kind, exc)
            return text, True

        for ent in entities:
            label = _normalize_tag(ent.get("entity_group") or ent.get("entity"))
            if not label:
                continue
            score = float(ent.get("score", 1.0))
            start = int(ent.get("start", -1))
            end = int(ent.get("end", -1))
            if start < 0 or end <= start or end > len(text):
                continue
            if _overlaps_protected(start, end, protected_ranges):
                continue
            if score < min_score:
                uncertain = True
                continue
            replacements.append((start, end, score, label))

    if enabled() and not any_runner and runners is None:
        return text, True

    if not replacements:
        return text, uncertain

    # Resolve overlapping spans by preferring higher confidence and longer span.
    replacements.sort(key=lambda item: (-item[2], -(item[1] - item[0]), item[0]))
    chosen = []
    for start, end, score, label in replacements:
        if any(not (end <= c_start or start >= c_end) for c_start, c_end, _ in chosen):
            continue
        chosen.append((start, end, label))

    chosen.sort(key=lambda item: item[0], reverse=True)
    result = text
    for start, end, label in chosen:
        result = result[:start] + label + result[end:]
    return result, uncertain
