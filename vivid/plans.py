"""Vivid Reminders sells two products.

VIVID Personal, for one person, comes as Standard or Premium.
VIVID Business is one price for a team (a department, an office, a business): the owner pays and adds staff (vivid/team.py).

Standard: WhatsApp reminders that repeat until you tap Done (default GHS 30 for 30 days), with
          up to 5 SMS backups per reminder when WhatsApp can't reach your phone.
Premium:  everything in Standard for longer (default GHS 70 for 30 days), unlimited SMS backup
          and the transcriber.
Business: everything in Standard for up to 10 people (default GHS 150 for 30 days), plus customer
          callbacks, payments owed, deliveries, orders and staff tasks.

Prices are in pesewas (3000 = GHS 30) and come from settings, so they can be
changed on Render without touching code.
"""

from dataclasses import dataclass

from . import BOT_NAME

STANDARD = "standard"
PREMIUM = "premium"
BUSINESS = "business"


@dataclass(frozen=True)
class Plan:
    key: str
    name: str
    price_pesewas: int
    days: int
    sms_backups: int | None  # SMS sent per reminder when WhatsApp can't reach the phone (None = no limit)
    currency: str = "GHS"    # "NGN": price_pesewas is in kobo
    calls: int = 0           # answered phone calls per 30 days (0: no call reminders)
    people: int = 1          # how many people one payment covers, the payer included

    @property
    def title(self) -> str:
        """The full product name, e.g. "VIVID Personal Standard" or "VIVID Business"."""
        return f"{BOT_NAME} Business" if self.key == BUSINESS else f"{BOT_NAME} Personal {self.name}"

    @property
    def per_day(self) -> float:
        return self.price_pesewas / self.days

    @property
    def sms_text(self) -> str:
        if self.sms_backups is None:
            return "Unlimited SMS backup"
        return "SMS backup once per reminder" if self.sms_backups == 1 else (
            f"SMS backup up to {self.sms_backups} times per reminder")

    @property
    def price_text(self) -> str:
        amount = self.price_pesewas / 100
        if self.currency == "NGN":
            return f"₦{amount:,.0f}"
        return f"GHS {amount:.0f}" if self.price_pesewas % 100 == 0 else f"GHS {amount:.2f}"

    @property
    def features(self) -> list[str]:
        if self.key == BUSINESS:
            return [
                f"One payment covers up to {self.people} people, you included",
                "Everything in Personal Standard for each person, on their own WhatsApp",
                "Projects on a board (To do, Doing, Done), with who, when, checklists and comments",
                "Staff tasks: you hear when each one is done, and see what was missed",
                "Customer callbacks, payments owed, deliveries and orders, each with its own list",
                "Reminders to one person, the whole team, or your WhatsApp groups",
                *([f"Reminders by phone call: {self.calls} answered calls for the team every 30 days (Ghana numbers)"]
                  if self.calls else []),
                "Add or remove staff at any time",
                "Auto-renew by card if you want it, or pay each time (mobile money in Ghana)",
            ]
        items = [
            "Unlimited reminders on WhatsApp",
            "English (and Twi in Ghana), text or voice notes",
            "Keeps reminding you until you tap Done",
            "Repeating reminders, snooze, and photos turned into reminders",
            "Reminders for other people and your WhatsApp groups",
            "Sticky notes in your own colours",
            "Done / Missed / Upcoming history",
            "Auto-renew by card if you want it, or pay each time (mobile money in Ghana)",
        ]
        if self.sms_backups != 0:
            items.insert(3, f"{self.sms_text} when WhatsApp can't reach you (Ghana numbers)")
        if self.key == PREMIUM:
            items.append("Transcriber: voice notes and recordings to text, any Twi translated into English, as PDF or Word, "
                         "with study notes")
            if self.calls:
                items.append(f"Reminders by phone call: {self.calls} answered calls every 30 days (Ghana numbers)")
        return items


def build_plans(standard_pesewas: int, premium_pesewas: int, standard_days: int, premium_days: int,
                premium_sms: int | None = None, standard_sms: int | None = 5,
                currency: str = "GHS", business_pesewas: int | None = 15000, business_days: int = 30,
                business_people: int = 10, premium_calls: int = 0,
                business_calls: int = 0) -> dict[str, Plan]:
    """`business_pesewas` None: VIVID Business isn't sold or mentioned."""
    plans = {
        STANDARD: Plan(STANDARD, "Standard", standard_pesewas, standard_days, standard_sms, currency),
        PREMIUM: Plan(PREMIUM, "Premium", premium_pesewas, premium_days, premium_sms, currency, premium_calls),
    }
    if business_pesewas:
        plans[BUSINESS] = Plan(BUSINESS, "Business", business_pesewas, business_days, standard_sms, currency, business_calls,
                               max(2, business_people))
    return plans


def parse_choice(text: str) -> str | None:
    """Understands a subscriber picking a plan: '1', 'standard', '2', 'premium', 'upgrade'."""
    words = " ".join(text.lower().split())
    if words in {"1", "standard", "plan 1", "standard plan", "basic"}:
        return STANDARD
    if words in {"2", "premium", "plan 2", "premium plan", "upgrade", "pro"}:
        return PREMIUM
    return None
