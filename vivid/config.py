"""All settings come from environment variables (or a local .env file)."""

import hmac
import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

PROJECT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_DIR / ".env")


def _limit(name: str, default: str) -> int | None:
    """A number, or None for "unlimited"."""
    raw = os.environ.get(name, default).strip().lower()
    return None if raw == "unlimited" else int(raw)


def _secret(name: str) -> str:
    """Reads a token, forgiving common paste mistakes: spaces, line breaks, quotes, 'Bearer ',
    and invisible characters (zero-width spaces, byte-order marks) that copying from web pages adds."""
    raw = os.environ.get(name, "")
    value = "".join(c for c in raw if c.isascii() and c.isprintable() and not c.isspace()).strip("\"'")
    if value.lower().startswith("bearer"):
        value = value[len("bearer"):]
    return value


def _bool(name: str, default: str) -> bool:
    return os.environ.get(name, default).strip().lower() in {"1", "true", "yes", "on"}


@dataclass
class Settings:
    # Meta / WhatsApp Cloud API
    verify_token: str = field(default_factory=lambda: os.environ.get("VERIFY_TOKEN", ""))
    app_secret: str = field(default_factory=lambda: os.environ.get("APP_SECRET", ""))
    whatsapp_token: str = field(default_factory=lambda: _secret("WHATSAPP_TOKEN"))
    # PHONE_NUMBER_ID is the name the first version of the bot used on Render.
    phone_number_id: str = field(
        default_factory=lambda: os.environ.get("WHATSAPP_PHONE_NUMBER_ID") or os.environ.get("PHONE_NUMBER_ID", "")
    )
    graph_version: str = field(default_factory=lambda: os.environ.get("GRAPH_API_VERSION", "v23.0"))
    require_signature: bool = field(default_factory=lambda: _bool("REQUIRE_SIGNATURE", "true"))
    # Approved template used when a reminder fires more than 24h after the user's last message.
    reminder_template: str = field(default_factory=lambda: os.environ.get("REMINDER_TEMPLATE", "vivid_reminder"))
    reminder_template_lang: str = field(default_factory=lambda: os.environ.get("REMINDER_TEMPLATE_LANG", "en"))

    # Claude
    anthropic_model: str = field(default_factory=lambda: os.environ.get("ANTHROPIC_MODEL", "claude-opus-5-5"))
    # The quick jobs people wait on (reading each message, wording reminders). Set to the same value as
    # ANTHROPIC_MODEL to use one model for everything.
    anthropic_fast_model: str = field(
        default_factory=lambda: os.environ.get("ANTHROPIC_FAST_MODEL", "claude-haiku-5-5"))

    # Speech-to-text for voice notes (GhanaNLP Khaya handles Twi and English)
    asr_url: str = field(default_factory=lambda: os.environ.get("ASR_URL", ""))
    asr_key: str = field(default_factory=lambda: os.environ.get("ASR_KEY", ""))
    # English transcription for the Premium transcriber (OpenAI)
    openai_api_key: str = field(default_factory=lambda: _secret("OPENAI_API_KEY"))
    openai_transcribe_model: str = field(
        default_factory=lambda: os.environ.get("OPENAI_TRANSCRIBE_MODEL", "gpt-transcribe"))

    # Subscriptions (Paystack, supports Ghana mobile money)
    paystack_secret: str = field(default_factory=lambda: _secret("PAYSTACK_SECRET_KEY"))
    # A second Paystack business, registered in Nigeria, lets Nigerian numbers pay in naira: OPay, bank or card.
    # Without its key they pay the cedi price by card.
    paystack_ng_secret: str = field(default_factory=lambda: _secret("PAYSTACK_NG_SECRET_KEY"))
    standard_price_naira: int = field(default_factory=lambda: int(os.environ.get("STANDARD_PRICE_NAIRA", "3500")))
    premium_price_naira: int = field(default_factory=lambda: int(os.environ.get("PREMIUM_PRICE_NAIRA", "8000")))
    # Plans (pesewas: 3000 = GHS 30).
    standard_price_pesewas: int = field(default_factory=lambda: int(os.environ.get("STANDARD_PRICE_PESEWAS", "3000")))
    premium_price_pesewas: int = field(default_factory=lambda: int(os.environ.get("PREMIUM_PRICE_PESEWAS", "7000")))
    standard_days: int = field(default_factory=lambda: int(os.environ.get("STANDARD_DAYS", "30")))
    premium_days: int = field(default_factory=lambda: int(os.environ.get("PREMIUM_DAYS", "30")))
    # VIVID Business: one payment covers the owner and their staff (BUSINESS_PEOPLE in all).
    business_enabled: bool = field(default_factory=lambda: _bool("BUSINESS_ENABLED", "true"))
    business_price_pesewas: int = field(default_factory=lambda: int(os.environ.get("BUSINESS_PRICE_PESEWAS", "15000")))
    business_price_naira: int = field(default_factory=lambda: int(os.environ.get("BUSINESS_PRICE_NAIRA", "17500")))
    business_days: int = field(default_factory=lambda: int(os.environ.get("BUSINESS_DAYS", "30")))
    business_people: int = field(default_factory=lambda: int(os.environ.get("BUSINESS_PEOPLE", "10")))
    # Launch with Standard only; set PREMIUM_ENABLED=true when Premium is ready to sell.
    premium_enabled: bool = field(default_factory=lambda: _bool("PREMIUM_ENABLED", "false"))
    # Free trial for every new number (once per number). 0 turns it off.
    trial_days: int = field(default_factory=lambda: int(os.environ.get("TRIAL_DAYS", "7")))
    referral_days: int = field(default_factory=lambda: int(os.environ.get("REFERRAL_DAYS", "7")))
    # Optional approved template for morning briefs to people outside WhatsApp's 24-hour window.
    morning_template: str = field(default_factory=lambda: os.environ.get("MORNING_TEMPLATE", ""))
    # SMS backups per reminder: a number, or "unlimited".
    standard_sms_backups: int | None = field(default_factory=lambda: _limit("STANDARD_SMS_BACKUPS", "5"))
    premium_sms_backups: int | None = field(default_factory=lambda: _limit("PREMIUM_SMS_BACKUPS", "unlimited"))
    # Unlimited SMS: one every this many minutes until WhatsApp delivers, Done, or the reminder is Missed.
    sms_every_minutes: int = field(default_factory=lambda: int(os.environ.get("SMS_EVERY_MINUTES", "10")))
    # Real WhatsApp groups (Meta's Groups API): needs an Official Business Account. Off until approved.
    whatsapp_groups: bool = field(default_factory=lambda: _bool("WHATSAPP_GROUPS", "false"))
    group_template: str = field(default_factory=lambda: os.environ.get("GROUP_TEMPLATE", ""))
    # Minutes after the reminder time at which each limited SMS backup goes out (if still undelivered).
    sms_schedule_minutes: tuple = field(default_factory=lambda: tuple(
        int(x) for x in os.environ.get("SMS_SCHEDULE_MINUTES", "5,15,30,60,90").split(",") if x.strip()
    ))
    # Nudge: re-send a delivered reminder until Done, at most NUDGE_MAX_REPEATS extra times.
    # First nudge this many minutes after the reminder, then one every NUDGE_INTERVAL_MINUTES.
    nudge_first_minutes: int = field(default_factory=lambda: int(os.environ.get("NUDGE_FIRST_MINUTES", "10")))
    nudge_interval_minutes: int = field(default_factory=lambda: int(os.environ.get("NUDGE_INTERVAL_MINUTES", "5")))
    nudge_max_repeats: int = field(default_factory=lambda: int(os.environ.get("NUDGE_MAX_REPEATS", "6")))

    @property
    def plans(self):
        from .plans import build_plans

        return build_plans(self.standard_price_pesewas, self.premium_price_pesewas,
                           self.standard_days, self.premium_days, self.premium_sms_backups,
                           self.standard_sms_backups,
                           business_pesewas=self.business_price_pesewas if self.business_enabled else None,
                           business_days=self.business_days, business_people=self.business_people,
                           premium_calls=self.premium_calls if self.calls_on else 0,
                           business_calls=self.business_calls if self.calls_on else 0)

    @property
    def naira_plans(self):
        """The plans in naira, or None while Nigeria is closed or Nigerians pay in cedis."""
        from .countries import nigeria_open
        from .plans import build_plans

        if not self.paystack_ng_secret or not nigeria_open():
            return None
        return build_plans(self.standard_price_naira * 100, self.premium_price_naira * 100,
                           self.standard_days, self.premium_days, self.premium_sms_backups,
                           self.standard_sms_backups, currency="NGN",
                           business_pesewas=self.business_price_naira * 100 if self.business_enabled else None,
                           business_days=self.business_days, business_people=self.business_people,
                           premium_calls=self.premium_calls if self.calls_on else 0,
                           business_calls=self.business_calls if self.calls_on else 0)

    # Offer "auto-renew by card" when people pay (Paystack can't auto-charge mobile money).
    auto_renew: bool = field(default_factory=lambda: _bool("AUTO_RENEW", "true"))
    # Optional: approved template (one body parameter + one quick-reply button) that offers the Business week table
    # each morning to people who haven't written in 24 hours.
    week_template: str = field(default_factory=lambda: os.environ.get("WEEK_TEMPLATE", ""))
    public_base_url: str = field(default_factory=lambda: os.environ.get("PUBLIC_BASE_URL", ""))

    # SMS fallback (Arkesel)
    arkesel_api_key: str = field(default_factory=lambda: os.environ.get("ARKESEL_API_KEY", ""))
    # Countries SMS backup is on for (dialling codes). Add 234 once Arkesel has approved a sender for Nigeria.
    sms_countries: tuple = field(default_factory=lambda: tuple(
        c.strip() for c in os.environ.get("SMS_COUNTRIES", "233").split(",") if c.strip()))
    sms_sender: str = field(default_factory=lambda: os.environ.get("SMS_SENDER_ID", "VIVID"))
    # Reminders by phone call (Arkesel voice): Premium and Business only. Needs ARKESEL_API_KEY and GOOGLE_TTS_API_KEY.
    calls_enabled: bool = field(default_factory=lambda: _bool("CALLS_ENABLED", "false"))
    premium_calls: int = field(default_factory=lambda: int(os.environ.get("PREMIUM_CALLS", "30")))
    business_calls: int = field(default_factory=lambda: int(os.environ.get("BUSINESS_CALLS", "100")))
    call_countries: tuple = field(default_factory=lambda: tuple(
        c.strip() for c in os.environ.get("CALL_COUNTRIES", "233").split(",") if c.strip()))
    call_voice_id: str = field(default_factory=lambda: os.environ.get("ARKESEL_VOICE_ID", ""))   # number calls come from
    google_tts_key: str = field(default_factory=lambda: _secret("GOOGLE_TTS_API_KEY"))     # reads the reminder aloud
    google_tts_voice: str = field(default_factory=lambda: os.environ.get("GOOGLE_TTS_VOICE", "en-GB-Wavenet-A"))

    @property
    def calls_on(self) -> bool:
        return self.calls_enabled and bool(self.arkesel_api_key) and bool(self.google_tts_key)

    @property
    def call_report_token(self) -> str:
        """The secret part of the address Arkesel reports to (it can't sign its messages)."""
        return hmac.new(self.arkesel_api_key.encode(), b"vivid-call-report", "sha256").hexdigest()[:32]

    # A fired reminder not marked Done within this many minutes becomes Missed.
    missed_after_minutes: int = field(default_factory=lambda: int(os.environ.get("MISSED_AFTER_MINUTES", "120")))

    # Kuu, the website's question-and-answer chatbot
    site_chat: bool = field(default_factory=lambda: _bool("SITE_CHAT", "true"))
    site_chat_daily_limit: int = field(default_factory=lambda: int(os.environ.get("SITE_CHAT_DAILY_LIMIT", "500")))
    site_chat_twi_limit: int = field(default_factory=lambda: int(os.environ.get("SITE_CHAT_TWI_DAILY_LIMIT", "100")))

    # App
    admin_token: str = field(default_factory=lambda: os.environ.get("ADMIN_TOKEN", ""))
    # WhatsApp numbers (digits only, comma-separated) that always have access without paying,
    # e.g. the owner's own phone for testing: "233547539948".
    owner_numbers: frozenset = field(default_factory=lambda: frozenset(
        "".join(ch for ch in part if ch.isdigit())
        for part in os.environ.get("OWNER_NUMBERS", "").split(",") if part.strip()
    ))
    timezone: str = field(default_factory=lambda: os.environ.get("VIVID_TIMEZONE", "Africa/Accra"))
    database_path: str = field(default_factory=lambda: os.environ.get("DATABASE_PATH", str(PROJECT_DIR / "data" / "vivid.db")))
    audio_dir: str = field(default_factory=lambda: os.environ.get("AUDIO_DIR", str(PROJECT_DIR / "data" / "audio")))
    run_scheduler: bool = field(default_factory=lambda: _bool("RUN_SCHEDULER", "true"))
    scheduler_interval: int = field(default_factory=lambda: int(os.environ.get("SCHEDULER_INTERVAL_SECONDS", "20")))
