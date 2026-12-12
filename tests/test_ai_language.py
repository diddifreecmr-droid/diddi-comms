import pytest

from app_base.modules.ai.language import REPLIES, detect_language, reply_text


@pytest.mark.parametrize(
    "text",
    [
        "Bonjour, j'ai un problème avec mon paiement",
        "Mon chauffeur n'est pas venu",
        "je veux un remboursement",
        "Aide",
        "Paiement",
    ],
)
def test_french_messages_get_french(text):
    assert detect_language(text) == "fr"


@pytest.mark.parametrize(
    "text",
    ["My payment failed", "The driver did not come", "refund please", "", "ok"],
)
def test_other_messages_get_english(text):
    assert detect_language(text) == "en"


def test_reply_follows_the_user_language():
    assert reply_text("needs_human", "Bonjour, j'ai un problème de paiement").startswith("Je peux")
    assert reply_text("needs_human", "My payment failed").startswith("I can help")


def test_every_reply_has_both_languages():
    for kind, texts in REPLIES.items():
        assert set(texts) == {"en", "fr"}, kind
