"""Contact details typed into a shop chat (marketplace/contact_guard.py)."""

import pytest

from marketplace.contact_guard import contact_in, outside_payment_in


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("My number is 024 123 4567", "phone"),
        ("0241234567", "phone"),
        ("call +233 24 123 4567", "phone"),
        ("233241234567", "phone"),
        ("O24-123-4567", "phone"),
        ("(055) 123.4567 anytime", "phone"),
        ("zero two four one two three four five six seven", "phone"),
        ("24 123 4567", "phone"),
        ("Accra office 030 221 1234", "phone"),
        ("wa.me/233241234567", "link"),
        ("join https://chat.whatsapp.com/AbCd", "link"),
        ("t.me/amacrafts", "link"),
        ("see instagram.com/amacrafts", "link"),
        ("ama.crafts@gmail.com", "email"),
        ("ama at gmail dot com", "email"),
        # Twi and Ga number words.
        ("hwee mmienu ɛnan baako mmienu mmiɛnsa ɛnan enum nsia nson", "phone"),
        ("hwee enum enum ekome enyɔ etɛ ejwɛ enumɔ ekpaa kpawo", "phone"),
        ("zero two four baako mmienu mmiensa enan anum asia ason", "phone"),
        # Look-alike digits and things hidden between them.
        ("0️⃣2️⃣4️⃣1️⃣2️⃣3️⃣4️⃣5️⃣6️⃣7️⃣", "phone"),
        ("０２４ １２３ ４５６７", "phone"),
        ("𝟎𝟐𝟒𝟏𝟐𝟑𝟒𝟓𝟔𝟕", "phone"),
        ("024🔥123🔥4567", "phone"),
        ("0\u200b2\u200b4\u200b1234567", "phone"),
        ("wa\u200b.me/233241234567", "link"),
        ("ａｍａ＠ｇｍａｉｌ．ｃｏｍ", "email"),
    ],
)
def test_contact_details_are_caught(text, kind):
    assert contact_in(text) == kind


@pytest.mark.parametrize(
    "text",
    [
        "It is GH₵2,500 with delivery",
        "250 cedis for two",
        "Order FT-2210 is ready",
        "Sizes 38, 40, 42, 44, 46",
        "I need 3 pieces by 12/12/2026",
        "One or two of them",
        "Call me when you are ready to collect",
        "Meet at the shop on Monday",
        "We made 1,000,000 beads in 2025 and 2026",
        "Me pɛ baako anaa mmienu",  # Twi: I want one or two
        "Size 4️⃣2️⃣ please 🔥",
        "",
    ],
)
def test_ordinary_messages_pass(text):
    assert contact_in(text) is None


@pytest.mark.parametrize(
    "text",
    [
        "Just momo me the money",
        "I will send my momo number",
        "Pay direct and I give you discount",
        "Let's do it outside the app",
        "Bank transfer is fine",
        "Send the money first",
        "Send it to my number",
        "ＭＯＭＯ ＭＥ",
    ],
)
def test_talk_of_paying_outside_is_noticed(text):
    assert outside_payment_in(text)


@pytest.mark.parametrize(
    "text",
    [
        "I paid with MoMo on the site",
        "Can I pay on collection?",
        "Is delivery included?",
        "Money well spent, thank you",
        "",
    ],
)
def test_ordinary_talk_of_paying_is_not(text):
    assert not outside_payment_in(text)
