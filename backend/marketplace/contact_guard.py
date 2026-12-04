"""Contact details typed into a shop chat, caught before they are sent.

Numbers stay private in shop chats (chat.NumbersPrivate), so that a sale stays
on the site, where Buy now holds the buyer's money until the goods arrive.
The "Share my number" button is off there; this catches what people type
instead:

* a Ghana phone number in its usual shapes: 024 123 4567, 0241234567,
  +233 24 123 4567, with dots, dashes or brackets between the digits, with
  the letter O for a zero, or in words ("zero two four ...", in Twi
  "hwee mmienu ɛnan ..." or Ga "ekome enyɔ ...");
* the same number written with look-alike digits: emoji keycaps (0️⃣2️⃣4️⃣),
  full-width or styled digits (０２４, 𝟎𝟐𝟒), or emoji and invisible characters
  between the digits;
* a WhatsApp or Telegram link, or a link to a social profile;
* an email address, "ama@gmail.com" or "ama at gmail dot com".

Prices, quantities, sizes, dates and order numbers are left alone: only a run
of digits that is exactly a phone number's length and starts like a Ghana
number (02x, 03x, 05x, after 0 or 233) counts. A determined person can still
spell a number out in ways this misses; it stops the casual attempts, which
are most of them.
"""

import re
import unicodedata

_WORDS = {
    "zero": "0",
    "oh": "0",
    "one": "1",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
    "six": "6",
    "seven": "7",
    "eight": "8",
    "nine": "9",
    # Twi (Asante and Fante spellings, with and without ɛ and ɔ).
    "hwee": "0",
    "ohwee": "0",
    "baako": "1",
    "biako": "1",
    "mmienu": "2",
    "mienu": "2",
    "abien": "2",
    "mmiɛnsa": "3",
    "mmiensa": "3",
    "miensa": "3",
    "abiasa": "3",
    "ɛnan": "4",
    "enan": "4",
    "anan": "4",
    "enum": "5",
    "anum": "5",
    "nsia": "6",
    "asia": "6",
    "nson": "7",
    "ason": "7",
    "nwɔtwe": "8",
    "nwotwe": "8",
    "awotwe": "8",
    "nkron": "9",
    "akron": "9",
    # Ga.
    "ekome": "1",
    "enyɔ": "2",
    "enyo": "2",
    "etɛ": "3",
    "ete": "3",
    "ejwɛ": "4",
    "ejwe": "4",
    "enumɔ": "5",
    "enumo": "5",
    "ekpaa": "6",
    "kpawo": "7",
    "kpaanyɔ": "8",
    "kpaanyo": "8",
    "nɛɛhu": "9",
    "neehu": "9",
}
_WORD = re.compile(r"\b(" + "|".join(_WORDS) + r")\b")
# A letter O written for a zero, beside a digit.
_LETTER_O = re.compile(r"(?<=\d)o|o(?=\d)")
# What people put between the digits of a number they type.
_BETWEEN = re.compile(r"(?<=\d)[\s.\-_/()*,+|]{1,3}(?=\d)")
_RUN = re.compile(r"\d+")

# The second and third digits of a Ghana number: the mobile networks and the
# landline areas.
_PREFIXES = {"20", "23", "24", "25", "26", "27", "28", "50", "53", "54", "55", "56", "57", "59"} | {
    f"3{n}" for n in range(10)
}

_LINK = re.compile(
    r"wa\.me|whatsapp\.com|t\.me/|telegram\.(?:me|org)|instagram\.com|instagr\.am"
    r"|facebook\.com|fb\.me|fb\.com|m\.me/|tiktok\.com|snapchat\.com|twitter\.com|\bx\.com/",
    re.IGNORECASE,
)
_EMAIL = re.compile(
    r"[\w.+-]+\s*(?:@|\(at\)|\[at\]|\s+at\s+)\s*[\w-]+\s*(?:\.|\(dot\)|\[dot\]|\s+dot\s+)\s*"
    r"(?:com|net|org|gh|co|io|edu)\b",
    re.IGNORECASE,
)


def _is_phone(run):
    """A run of digits that is exactly a Ghana phone number."""
    if len(run) == 12 and run.startswith("233"):
        rest = run[3:]
    elif len(run) == 10 and run.startswith("0"):
        rest = run[1:]
    elif len(run) == 9:
        rest = run
    else:
        return False
    return rest[:2] in _PREFIXES


# Emoji, keycap marks, variation selectors and invisible characters: dropped,
# so "0️⃣2️⃣4️⃣" and "024🔥123" read as plain digits, and "wa\u200b.me" as a link.
_DROPPED = {"Mn", "Me", "Cf", "So", "Sk", "Co"}


def _plain(text):
    """The text as it reads: look-alike digits as 0-9 (full-width, styled,
    other scripts), and nothing that only decorates or hides."""
    text = unicodedata.normalize("NFKC", text)
    out = []
    for char in text:
        category = unicodedata.category(char)
        if category in _DROPPED:
            continue
        if category == "Nd":
            char = str(unicodedata.decimal(char))
        out.append(char)
    return "".join(out)


def phone_in(text):
    """True if the text holds a Ghana phone number, however it is typed."""
    plain = _WORD.sub(lambda match: _WORDS[match.group(1)], _plain(text).lower())
    plain = _LETTER_O.sub("0", plain)
    plain = _BETWEEN.sub("", plain)
    return any(_is_phone(run) for run in _RUN.findall(plain))


def contact_in(text):
    """What kind of contact detail the text holds: "phone", "link" or
    "email", or None."""
    if not text:
        return None
    text = _plain(text)
    if _LINK.search(text):
        return "link"
    if _EMAIL.search(text):
        return "email"
    if phone_in(text):
        return "phone"
    return None


# Paying outside the site: not refused (people say "I'll pay with MoMo on
# the site" too), but the message is shown with a warning to both sides.
_OUTSIDE_PAYMENT = re.compile(
    r"\bmomo\s+(?:me|it|the\s+money|to\s+me)\b"
    r"|\b(?:my|your|ur)\s+momo\b"
    r"|\bmomo\s+(?:number|no\.?|num|acc(?:ount)?)\b"
    r"|\bpay\s+(?:me\s+)?direct(?:ly)?\b"
    r"|\bpay\s+(?:me\s+)?outside\b"
    r"|\boutside\s+(?:the\s+)?(?:app|site|website|fliiptech|platform)\b"
    r"|\bbank\s+transfer\b"
    r"|\b(?:account|acct)\s+(?:number|no\.?)\b"
    r"|\bsend\s+(?:me\s+)?(?:the\s+)?(?:money|cash|payment)\b"
    r"|\btransfer\s+(?:me\s+)?(?:the\s+)?(?:money|cash|payment)\b"
    r"|\b(?:send|transfer)\s+(?:it\s+)?to\s+my\s+(?:number|momo|account|wallet)\b",
    re.IGNORECASE,
)


def outside_payment_in(text):
    """True if the text asks for, or offers, payment outside Fliiptech:
    "momo me", "my momo", "pay direct", "bank transfer", "send the money"."""
    if not text:
        return False
    return bool(_OUTSIDE_PAYMENT.search(" ".join(_plain(text).split())))
