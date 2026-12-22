"""Subscriptions via Paystack (cards, and mobile money in Ghana). Every price is in cedis."""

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

    def __init__(self, secret_key: str, callback_url: str = ""):
        self.secret_key = secret_key
        self.callback_url = callback_url

    @property
    def enabled(self) -> bool:
        return bool(self.secret_key)

    def create_checkout(self, phone: str, plan, gift_to: str | None = None,
                        auto: bool = False) -> tuple[str, str]:
        """Returns (reference, payment_url) for one period of the given plan (a vivid.plans.Plan).
        `gift_to`: the number it's a gift for (the payer is `phone`).
        `auto`: they chose auto-renew, so only cards are offered (mobile money can't be charged again)."""
        reference = f"vivid-{'gift' if gift_to else plan.key}-{phone}-{uuid.uuid4().hex[:10]}"
        payload = {
            # Paystack requires a valid email; WhatsApp gives us a phone number only. Use the
            # company inbox with a "+phone" tag, so receipts land there and stay per customer.
            "email": self.customer_email(phone),
            "amount": plan.price_pesewas,
            "currency": "GHS",
            "reference": reference,
            "metadata": {"phone": phone, "product": PRODUCT_NAME, "plan": plan.key,
                         **({"gift_to": gift_to} if gift_to else {})},
        }
        if auto or country_of(phone) is NIGERIA:      # Ghana mobile money is no use in Nigeria
            payload["channels"] = ["card"]
        if auto:
            payload["metadata"]["auto_renew"] = True
        if self.callback_url:
            payload["callback_url"] = self.callback_url
        resp = requests.post(
            f"{self.API}/transaction/initialize",
            json=payload,
            headers={"Authorization": f"Bearer {self.secret_key}"},
            timeout=20,
        )
        if resp.status_code >= 400:
            # Paystack explains the problem in the body (bad key, invalid email, currency not enabled...).
            raise RuntimeError(f"Paystack initialize failed ({resp.status_code}): {resp.text[:300]}")
        return reference, resp.json()["data"]["authorization_url"]

    def _call(self, method: str, path: str, payload: dict | None = None) -> requests.Response:
        return requests.request(method, f"{self.API}{path}", json=payload, timeout=30,
                                headers={"Authorization": f"Bearer {self.secret_key}"})

    def charge_card(self, phone: str, plan, authorization: str, email: str, reference: str) -> dict:
        """Charges a card saved for auto-renew. Returns Paystack's data ("status": success / failed / ...).
        Raises when the result is unknown (network trouble, server errors)."""
        resp = self._call("POST", "/transaction/charge_authorization", {
            "email": email, "amount": plan.price_pesewas, "currency": "GHS", "authorization_code": authorization,
            "reference": reference,
            "metadata": {"phone": phone, "product": PRODUCT_NAME, "plan": plan.key, "auto_renew": True},
        })
        if resp.status_code >= 500 or resp.status_code in (401, 408, 429):
            raise RuntimeError(f"Paystack charge failed ({resp.status_code})")
        body = resp.json()
        if resp.status_code >= 400 or not body.get("status"):
            log.warning("Paystack refused an auto-renew charge: %s", str(body.get("message"))[:200])
            return {"status": "failed"}
        return body.get("data") or {}

    def look_up(self, reference: str) -> dict:
        """What became of a payment; status "not_found" if Paystack never received it."""
        resp = self._call("GET", f"/transaction/verify/{reference}")
        body = resp.json() if resp.content else {}
        if resp.status_code in (400, 404) and "not found" in str(body.get("message", "")).lower():
            return {"status": "not_found"}
        if resp.status_code >= 400:
            raise RuntimeError(f"Paystack verify failed ({resp.status_code})")
        return body.get("data") or {}

    def deactivate_card(self, authorization: str) -> None:
        resp = self._call("POST", "/customer/authorization/deactivate", {"authorization_code": authorization})
        if resp.status_code >= 400:
            raise RuntimeError(f"Paystack deactivate failed ({resp.status_code})")

    @staticmethod
    def customer_email(phone: str) -> str:
        from .pages import contact_email

        local, _, domain = contact_email().partition("@")
        return f"{local}+{phone}@{domain}"

    def valid_signature(self, raw_body: bytes, signature: str) -> bool:
        expected = hmac.new(self.secret_key.encode(), raw_body, hashlib.sha512).hexdigest()
        return bool(self.secret_key) and hmac.compare_digest(expected, signature or "")
