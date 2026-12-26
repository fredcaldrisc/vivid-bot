"""Where a subscriber is, worked out from their WhatsApp number: Ghana (+233) or Nigeria (+234).

It decides their clock (Nigeria is an hour ahead of Ghana), how they can pay, whether SMS backup is offered,
the quick reminders they see, and the examples in VIVID's messages. Any other number is treated as Ghana.

VIVID is open in Ghana only. Set COUNTRIES=GH,NG to open Nigeria again: everything for it is still here.
"""

import os
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Country:
    code: str
    prefix: str
    flag: str
    tz: str
    languages: str        # "in {languages}"
    twi: bool             # listen for Twi
    pay_ways: str
    price_note: str       # after a price, when their money isn't cedis
    example: str          # a name and number for the examples


GHANA = Country("GH", "233", "🇬🇭", "Africa/Accra", "English or Twi", True, "mobile money or card", "",
                "Kofi 0241234567")
NIGERIA = Country("NG", "234", "🇳🇬", "Africa/Lagos", "English", False, "card",
                  "Prices are in Ghana cedis (GHS). Your bank converts it to naira.", "Emeka 08031234567")

NG_RE = re.compile(r"(?<!\d)(?:\+?234[\s-]?0?|0)([789](?:[\s-]?\d){9})(?!\d)")
GH_RE = re.compile(r"(?<!\d)(?:\+?233[\s-]?0?|0)(\d(?:[\s-]?\d){8})(?!\d)")


def nigeria_open() -> bool:
    return "NG" in {c.strip().upper() for c in os.environ.get("COUNTRIES", "GH").split(",")}


def not_served(phone: str | None) -> bool:
    """A number in a country VIVID isn't open in."""
    return (phone or "").startswith(NIGERIA.prefix) and not nigeria_open()


def country_of(phone: str | None) -> Country:
    return NIGERIA if (phone or "").startswith(NIGERIA.prefix) else GHANA


def find_phone(text: str) -> tuple[str, int, int] | None:
    """The first phone number in a message as (international digits, start, end). Local numbers tell the
    countries apart by their length: 0241234567 is Ghanaian, 08031234567 is Nigerian."""
    for country, pattern in ((NIGERIA, NG_RE), (GHANA, GH_RE)):
        if m := pattern.search(text):
            return country.prefix + re.sub(r"\D", "", m.group(1)), m.start(), m.end()
    return None
