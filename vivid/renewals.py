"""Auto-renew by card, and "your plan ends soon" messages for everyone who pays once.

Paystack can only charge cards again by itself; every mobile money payment has to be approved on the
phone. So auto-renew is a card option people choose, and mobile money users get a reminder instead.

Rules that protect subscribers:
- nobody is charged unless they chose auto-renew, and only the price and days they agreed to;
- a message always goes out at least 12 hours before a charge; if it can't be delivered, no charge;
- each attempt is written down before the card is charged, and an attempt with an unknown result is
  looked up at Paystack before anything else happens, so nobody pays twice for one period;
- three failed attempts switch it off, and "auto-renew off" always works.
"""

import logging
import re
from datetime import timedelta

from . import PRODUCT_NAME
from .db import iso, parse_iso, utcnow

log = logging.getLogger(__name__)

OFF_RE = re.compile(r"^(?:(?:stop|cancel|end|turn off|switch off)\s+(?:my\s+)?(?:auto[\s-]*renew(?:al)?|subscription)"
                    r"|auto[\s-]*renew(?:al)?\s+(?:off|stop)|unsubscribe)$")
ON_RE = re.compile(r"^(?:(?:turn on|switch on|start)\s+)?auto[\s-]*renew(?:al)?(?:\s+on)?$")

NOTICE_BEFORE = timedelta(hours=48)
CHARGE_BEFORE = timedelta(hours=24)
NOTICE_GAP = timedelta(hours=12)
RETRY_AFTER = timedelta(hours=24)
LOOKUP_AFTER = timedelta(minutes=10)
GIVE_UP_AFTER = timedelta(days=4)
MAX_TRIES = 3
DAYTIME = range(8, 20)      # messages and charges only between 8am and 8pm


class Renewals:
    def __init__(self, bot, enabled: bool = True):
        self.bot, self.db, self.payments = bot, bot.db, bot.payments
        self.enabled = enabled
        self._looked_up: dict[str, object] = {}

    # ---- choosing ----
    def terms(self, plan) -> str:
        return f"{'NGN' * (plan.currency == 'NGN')}{plan.price_pesewas}/{plan.days}"

    def is_on(self, user: dict | None) -> bool:
        return bool(user and user.get("renew_auth"))

    def offer(self, phone: str, plan) -> None:
        """The choice shown after someone picks a plan."""
        note = f"\n\n_{self.bot.price_note}_" if self.bot.price_note else ""
        self.bot.wa.send_buttons(
            phone,
            f"💳 *{PRODUCT_NAME} {plan.name}*: {plan.price_text} for {plan.days} days. How would you like to pay?\n\n"
            f"🔁 *Auto-renew* (card only): {plan.price_text} now, then every {plan.days} days until you stop it.\n"
            f"💵 *Pay once* ({self.bot.pay_ways}): nothing is taken again. I'll remind you before it ends.{note}",
            [(f"pay:{plan.key}:auto", "🔁 Auto-renew"), (f"pay:{plan.key}:once", "💵 Pay once")],
        )

    def checkout_text(self, plan, url: str) -> str:
        return (f"🔁 *Auto-renew* · {PRODUCT_NAME} {plan.name}\n"
                f"{plan.price_text} from your card now, then {plan.price_text} every {plan.days} days until you stop it. "
                "I'll message you before each payment. To stop any time, send *auto-renew off*.\n\n"
                f"By paying you agree to this. Pay by card here:\n{url}")

    def summary(self, user: dict) -> str:
        if self.is_on(user):
            plan = self.bot.plans.get(user.get("renew_plan"))
            price = plan.price_text if plan else ""
            return f"🔁 Auto-renew is *on*: {price} from your {user['renew_card']}. Send *auto-renew off* to stop it."
        return "🔁 Auto-renew is *off*. Send *auto-renew on* to renew by card."

    # ---- saving and forgetting a card ----
    def save_card(self, phone: str, plan, data: dict) -> bool:
        """After the first payment by someone who chose auto-renew. False if the card can't be charged again."""
        auth = data.get("authorization") or {}
        code = auth.get("authorization_code")
        if not code or not auth.get("reusable") or auth.get("channel", "card") != "card":
            return False
        if data.get("currency", plan.currency) != plan.currency:    # paid on an old link, before naira prices
            return False
        user = self.db.get_user(phone) or {}
        old = user.get("renew_auth")
        brand = (auth.get("brand") or "card").strip().title()
        self.db.set_renewal(phone, renew_auth=code, renew_plan=plan.key, renew_terms=self.terms(plan),
                            renew_card=f"{brand} ending {auth.get('last4') or '****'}",
                            renew_email=(data.get("customer") or {}).get("email") or self.payments.customer_email(phone))
        if old and old != code:
            self._deactivate(old, user.get("renew_terms"))
        return True

    def forget(self, phone: str) -> bool:
        """Switches auto-renew off here and at Paystack. True if it was on."""
        user = self.db.get_user(phone) or {}
        code = user.get("renew_auth")
        if not code:
            return False
        self.db.set_renewal(phone, renew_auth=None, renew_plan=None, renew_terms=None, renew_card=None,
                            renew_email=None)
        self._deactivate(code, user.get("renew_terms"))
        return True

    def _deactivate(self, code: str, terms: str | None) -> None:
        try:
            self.payments.deactivate_card(code, "NGN" if (terms or "").startswith("NGN") else "GHS")
        except Exception:
            log.exception("Paystack didn't deactivate a saved card; VIVID has forgotten it anyway")

    def turn_off(self, phone: str) -> None:
        user = self.db.get_user(phone) or {}
        until = parse_iso(user.get("subscribed_until"))
        still = (f" Your plan stays active until {self.bot.local_time(until)}, then it ends."
                 if until and until > utcnow() else "")
        if self.forget(phone):
            self.bot.say(phone, f"✅ Auto-renew is off and your card is removed. Nothing more will be taken.{still}")
        else:
            self.bot.say(phone, f"Auto-renew isn't on, so nothing will be taken automatically.{still}")

    # ---- the scheduler's part ----
    def run(self) -> None:
        now = utcnow()
        for user in self.db.users_to_renew(now + NOTICE_BEFORE, now - GIVE_UP_AFTER):
            with self.bot._locks[user["phone"]], self.bot._as(user["phone"]):
                try:
                    self._one(self.db.get_user(user["phone"]) or {}, now)
                except Exception:
                    log.exception("Renewal check failed for a subscriber")

    def _one(self, user: dict, now) -> None:
        until = parse_iso(user.get("subscribed_until"))
        if until is None or user["phone"] in self.bot.owner_numbers:
            return
        if user.get("renew_ref"):
            self._look_up(user, now)      # an earlier attempt we don't know the result of
            return
        if self.is_on(user) and not self.enabled:      # AUTO_RENEW switched off on the server
            return
        if self.bot.now_local().hour not in DAYTIME or until - now > NOTICE_BEFORE:
            return
        noticed_for, _, noticed_at = (user.get("renew_notice") or "").partition("|")
        if noticed_for != iso(until):
            if self.is_on(user) or until > now:
                self._notice(user, until, now)
            return
        if not self.is_on(user) or until - now > CHARGE_BEFORE:
            return
        if not noticed_at or now - parse_iso(noticed_at) < NOTICE_GAP:
            return
        tried = parse_iso(user.get("renew_tried_at"))
        if tried and now - tried < RETRY_AFTER:
            return
        self._charge(user, now)

    def _notice(self, user: dict, until, now) -> None:
        phone, when = user["phone"], self.bot.local_time(until)
        if self.is_on(user):
            plan = self.bot.plans.get(user["renew_plan"])
            if plan is None or self.terms(plan) != user["renew_terms"]:
                self.forget(phone)       # the price or length changed: they agreed to the old one
                self.bot.notify(phone, f"Your {PRODUCT_NAME} plan ends {when}. The price or length of the plan has "
                                       "changed, so auto-renew is off and nothing will be taken. Send renew to "
                                       "choose again.", sms=True)
                self.db.set_renewal(phone, renew_notice=f"{iso(until)}|")
                return
            told = self.bot.notify(phone, f"🔁 Your {PRODUCT_NAME} {plan.name} plan ends {when}. I'll renew it for you: "
                                          f"{plan.price_text} from your {user['renew_card']} for {plan.days} more days. "
                                          "To stop it, send auto-renew off.", sms=True)
            # Not told: no charge. Recorded without a time, so it isn't tried every 20 seconds.
            self.db.set_renewal(phone, renew_notice=f"{iso(until)}|{iso(now) if told else ''}",
                                renew_tries=0, renew_tried_at=None)
            if not told:
                log.error("Auto-renew skipped: the notice before the charge could not be delivered")
            return
        if user.get("plan") not in self.bot.plans:       # free trial: the usual message comes when it ends
            return
        self.db.set_renewal(phone, renew_notice=f"{iso(until)}|")
        plan = self.bot.plans[self.bot.plan_of(user)]
        self.bot.notify(phone, f"⏳ Your {PRODUCT_NAME} {plan.name} plan ends {when}. Send *renew* to keep your reminders "
                               "coming. Any days left are added on top.")

    def _charge(self, user: dict, now) -> None:
        phone, plan = user["phone"], self.bot.plans.get(user["renew_plan"])
        if plan is None or self.terms(plan) != user["renew_terms"]:
            self.forget(phone)
            return
        tries = (user.get("renew_tries") or 0) + 1
        reference = self.payments.new_reference("renew", phone, plan)
        # Written down first: if VIVID stops halfway, the next pass looks this reference up instead of charging again.
        self.db.add_payment(reference, phone, plan.key, auto="renew")
        self.db.set_renewal(phone, renew_ref=reference, renew_tries=tries, renew_tried_at=iso(now))
        try:
            data = self.payments.charge_card(phone, plan, user["renew_auth"], user["renew_email"], reference)
        except Exception as exc:
            log.error("Auto-renew charge: no clear answer from Paystack (%s); looking it up later", type(exc).__name__)
            return
        self._settle({**user, "renew_tries": tries}, reference, data)

    def _look_up(self, user: dict, now) -> None:
        reference, tried = user["renew_ref"], parse_iso(user.get("renew_tried_at"))
        last = self._looked_up.get(reference, tried)
        if last and now - last < LOOKUP_AFTER:
            return
        self._looked_up[reference] = now
        self._settle(user, reference, self.payments.look_up(reference))

    def _settle(self, user: dict, reference: str, data: dict) -> None:
        phone, status = user["phone"], str(data.get("status") or "").lower()
        if status == "success":
            self.bot.confirm_payment(reference, data)
            self._looked_up.pop(reference, None)
            return
        if status not in ("failed", "abandoned", "reversed", "not_found"):
            return                       # still being processed: look again later
        self._looked_up.pop(reference, None)
        self.db.set_renewal(phone, renew_ref=None)
        if (user.get("renew_tries") or 0) >= MAX_TRIES:
            self.forget(phone)
            other = "OPay or " if self.bot.in_naira else "mobile money or " if self.bot.country.twi else ""
            self.bot.notify(phone, f"Your card payment for {PRODUCT_NAME} didn't go through after {MAX_TRIES} tries, so "
                                   f"auto-renew is off. Send renew to pay with {other}another card.", sms=True)
        elif self.is_on(user):
            self.bot.notify(phone, f"Your card payment for {PRODUCT_NAME} didn't go through. I'll try again tomorrow, "
                                   "or send renew to pay another way.", sms=True)
