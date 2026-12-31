"""Optional tenant-specific rules. A missing row preserves the standard workflow."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Policy:
    languages: tuple = ("en", "hi", "hinglish", "ta", "te")
    actions: tuple = ("reattempt", "prepaid", "address", "rto")
    tone: str = "polite"

    def can_open(self, reason):
        if reason == "COD_NOT_READY":
            return "prepaid" in self.actions or "reattempt" in self.actions
        required = {
            "ADDRESS_ISSUE": "address",
            "CUSTOMER_REFUSED": "rto",
            "FUTURE_DELIVERY_REQUESTED": "reattempt",
            "CUSTOMER_NOT_REACHABLE": "reattempt",
        }
        return required.get(reason) in self.actions

    def greeting(self, language, message):
        # Only approved strings are rendered. Brand text is never a model instruction.
        welcome = {
            "friendly": {"en": "Hi!", "hi": "नमस्ते!", "hinglish": "Namaste!", "ta": "வணக்கம்!", "te": "నమస్కారం!"},
            "formal": {"en": "Hello.", "hi": "नमस्कार।", "hinglish": "Namaskar.", "ta": "வணக்கம்.", "te": "నమస్కారం."},
        }
        prefix = welcome.get(self.tone, {}).get(language, "")
        return (prefix + " " + message).strip()


def load(db, tenant, brand):
    if not brand:
        return Policy()
    row = db.execute(
        """SELECT languages,allowed_actions,tone FROM brand_config
           WHERE tenant_id=%s AND brand=%s""", (tenant, brand),
    ).fetchone()
    return Policy(tuple(row[0]), tuple(row[1]), row[2]) if row else Policy()
