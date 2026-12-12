from __future__ import annotations

import re

# Fixed support replies exist in French and English. The text language is guessed from the
# user's own message: accents and very common French words. Anything else gets English.
_FRENCH_WORDS = frozenset(
    {
        "je", "j", "tu", "il", "elle", "nous", "vous", "ils", "mon", "ma", "mes", "le", "la", "les", "un", "une",
        "des", "du", "de", "et", "est", "pas", "pour", "avec", "sur", "dans", "que", "qui", "ne", "ai", "suis",
        "bonjour", "salut", "merci", "svp", "paiement", "commande", "livraison", "course", "chauffeur", "livreur",
        "probleme", "problème", "aide", "compte", "rembours", "remboursement", "ça", "ca", "c", "n", "m", "veux",
        "voudrais", "peux", "pouvez", "fait", "mais", "ou", "où", "quand", "comment", "pourquoi", "votre",
    }
)
_WORD = re.compile(r"[\w']+", re.UNICODE)
_ACCENTS = re.compile(r"[àâçéèêëîïôùûüœ]", re.IGNORECASE)

REPLIES: dict[str, dict[str, str]] = {
    "fallback": {
        "en": "Your message has been sent to our support team. They will review it and get back to you.",
        "fr": "Votre message a été transmis à notre équipe support. Elle l'examinera et reviendra vers vous.",
    },
    "needs_human": {
        "en": "I can help with Diddi support questions. Your message has been sent to our support team.",
        "fr": (
            "Je peux vous aider pour les questions de support Diddi. "
            "Votre message a été transmis à notre équipe support."
        ),
    },
    "out_of_scope": {
        "en": "I can only help with Diddi support questions. Please describe the issue you are experiencing.",
        "fr": (
            "Je peux seulement vous aider pour les questions de support Diddi. "
            "Décrivez le problème que vous rencontrez."
        ),
    },
}


def detect_language(text: str) -> str:
    """Return ``"fr"`` when the text looks French, otherwise ``"en"``."""
    words = [w.lower().replace("'", " ").strip() for w in _WORD.findall(text)]
    hits = sum(1 for w in words if w in _FRENCH_WORDS)
    if _ACCENTS.search(text):
        hits += 1
    return "fr" if hits >= 2 or (hits >= 1 and len(words) <= 3) else "en"


def reply_text(kind: str, user_text: str) -> str:
    return REPLIES[kind][detect_language(user_text)]
