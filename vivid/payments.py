"""Subscriptions via Paystack.

A Paystack business only takes its own country's money. The Ghanaian one takes cedis (mobile money, cards).
The optional Nigerian one takes naira (OPay and other banks, cards); a plan's currency decides which is used.
"""

import hashlib
import hmac
import logging
import uuid

import requests

from . import PRODUCT_NAME
from .countries import NIGERIA, country_of

log = logging.getLogger(__name__)


class Paystack:
    API = "https://api.paystack.co"

    def __init__(self, secret_key: str, callback_url: str = "", ng_secret: str = ""):
        self.secret_key = secret_key
        self.ng_secret = ng_secret
        self.callback_url = callback_url

    @property
    def enabled(self) -> bool:
        return bool(self.secret_key)

    def _headers(self, currency: str) -> dict:
        return {"Authorization": f"Bearer {self.ng_secret if currency == 'NGN' else self.secret_key}"}

    @staticmethod
    def new_reference(kind: str, phone: str, plan) -> str:
        """Naira references start differently, so look_up knows which Paystack business to ask."""
        return f"{'vividng' if plan.currency == 'NGN' else 'vivid'}-{kind}-{phone}-{uuid.uuid4().hex[:10]}"

    def create_checkout(self, phone: str, plan, gift_to: str | None = None,
                        auto: bool = False) -> tuple[str, str]:
        """Returns (reference, payment_url) for one period of the given plan (a vivid.plans.Plan).
        `gift_to`: the number it's a gift for (the payer is `phone`).
        `auto`: they chose auto-renew, so only cards are offered (mobile money can't be charged again)."""
        reference = self.new_reference("gift" if gift_to else plan.key, phone, plan)
        payload = {
            # Paystack requires a valid email; WhatsApp gives us a phone number only. Use the
            # company inbox with a "+phone" tag, so receipts land there and stay per customer.
            "email": self.customer_email(phone),
            "amount": plan.price_pesewas,
            "currency": plan.currency,
            "reference": reference,
            "metadata": {"phone": phone, "product": PRODUCT_NAME, "plan": plan.key,
                         **({"gift_to": gift_to} if gift_to else {})},
        }
        if auto or country_of(phone) is NIGERIA:      # Ghana mobile money is no use in Nigeria
            payload["channels"] = ["card"]
        if plan.currency == "NGN" and not auto:
            payload["channels"] = ["card", "bank"]    # Paystack shows OPay inside "bank"
        if auto:
            payload["metadata"]["auto_renew"] = True
        if self.callback_url:
            payload["callback_url"] = self.callback_url
        resp = requests.post(
            f"{self.API}/transaction/initialize",
            json=payload,
            headers=self._headers(plan.currency),
            timeout=20,
        )
        if resp.status_code >= 400:
            # Paystack explains the problem in the body (bad key, invalid email, currency not enabled...).
            raise RuntimeError(f"Paystack initialize failed ({resp.status_code}): {resp.text[:300]}")
        return reference, resp.json()["data"]["authorization_url"]

    def _call(self, method: str, path: str, payload: dict | None = None, currency: str = "GHS") -> requests.Response:
        return requests.request(method, f"{self.API}{path}", json=payload, timeout=30,
                                headers=self._headers(currency))

    def charge_card(self, phone: str, plan, authorization: str, email: str, reference: str) -> dict:
        """Charges a card saved for auto-renew. Returns Paystack's data ("status": success / failed / ...).
        Raises when the result is unknown (network trouble, server errors)."""
        resp = self._call("POST", "/transaction/charge_authorization", {
            "email": email, "amount": plan.price_pesewas, "currency": plan.currency, "authorization_code": authorization,
            "reference": reference,
            "metadata": {"phone": phone, "product": PRODUCT_NAME, "plan": plan.key, "auto_renew": True},
        }, plan.currency)
        if resp.status_code >= 500 or resp.status_code in (401, 408, 429):
            raise RuntimeError(f"Paystack charge failed ({resp.status_code})")
        body = resp.json()
        if resp.status_code >= 400 or not body.get("status"):
            log.warning("Paystack refused an auto-renew charge: %s", str(body.get("message"))[:200])
            return {"status": "failed"}
        return body.get("data") or {}

    def look_up(self, reference: str) -> dict:
        """What became of a payment; status "not_found" if Paystack never received it."""
        resp = self._call("GET", f"/transaction/verify/{reference}",
                          currency="NGN" if reference.startswith("vividng-") else "GHS")
        body = resp.json() if resp.content else {}
        if resp.status_code in (400, 404) and "not found" in str(body.get("message", "")).lower():
            return {"status": "not_found"}
        if resp.status_code >= 400:
            raise RuntimeError(f"Paystack verify failed ({resp.status_code})")
        return body.get("data") or {}

    def deactivate_card(self, authorization: str, currency: str = "GHS") -> None:
        resp = self._call("POST", "/customer/authorization/deactivate", {"authorization_code": authorization}, currency)
        if resp.status_code >= 400:
            raise RuntimeError(f"Paystack deactivate failed ({resp.status_code})")

    @staticmethod
    def customer_email(phone: str) -> str:
        from .pages import contact_email

        local, _, domain = contact_email().partition("@")
        return f"{local}+{phone}@{domain}"

    def valid_signature(self, raw_body: bytes, signature: str) -> bool:
        """Signed by either business (both send their webhooks to the same address)."""
        return any(hmac.compare_digest(hmac.new(key.encode(), raw_body, hashlib.sha512).hexdigest(), signature or "")
                   for key in (self.secret_key, self.ng_secret) if key)
