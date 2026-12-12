"""Subscriptions via Paystack (cards and Ghana mobile money)."""

import hashlib
import hmac
import logging
import uuid

import requests

from . import PRODUCT_NAME

log = logging.getLogger(__name__)


class Paystack:
    API = "https://api.paystack.co"

    def __init__(self, secret_key: str, callback_url: str = ""):
        self.secret_key = secret_key
        self.callback_url = callback_url

    @property
    def enabled(self) -> bool:
        return bool(self.secret_key)

    def create_checkout(self, phone: str, plan, gift_to: str | None = None) -> tuple[str, str]:
        """Returns (reference, payment_url) for one period of the given plan (a vivid.plans.Plan).
        `gift_to`: the number it's a gift for (the payer is `phone`)."""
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

    @staticmethod
    def customer_email(phone: str) -> str:
        from .pages import contact_email

        local, _, domain = contact_email().partition("@")
        return f"{local}+{phone}@{domain}"

    def valid_signature(self, raw_body: bytes, signature: str) -> bool:
        expected = hmac.new(self.secret_key.encode(), raw_body, hashlib.sha512).hexdigest()
        return bool(self.secret_key) and hmac.compare_digest(expected, signature or "")
