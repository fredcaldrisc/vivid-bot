"""VIVID web service: WhatsApp webhook, Paystack webhook, admin API, scheduler.

Run with ONE worker process (the scheduler lives inside it):
    gunicorn -w 1 --threads 8 app:app
"""

import hmac
import json
import logging
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from flask import Flask, abort, jsonify, request, send_from_directory

from vivid import BOT_NAME, pages, site, week
from vivid.ai import ReminderAI
from vivid.bot import VividBot
from vivid.calls import ArkeselVoice, Speaker
from vivid.config import Settings
from vivid.db import Database
from vivid.kuu import MAX_QUESTION, Kuu, KuuBusy
from vivid.payments import Paystack
from vivid.scheduler import start_scheduler
from vivid.sms import ArkeselSMS
from vivid.speech import OpenAITranscriber, Transcriber
from vivid.whatsapp import WhatsApp

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("vivid")


FALLBACK_DATA_DIR = Path(__file__).resolve().parent / "data"
BRAND_DIR = Path(__file__).resolve().parent / "brand"
LOGO_SIZES = {"64", "256", "1024"}


def usable_dir(directory: Path, purpose: str) -> Path:
    """Returns `directory` if it can be written to; otherwise the project's own data/ folder.

    On Render, /var/data only exists once a persistent disk is mounted there. Without the
    disk VIVID still starts, but everything it stores is lost on the next deploy or restart.
    """
    try:
        directory.mkdir(parents=True, exist_ok=True)
        probe = directory / ".write-test"
        probe.write_text("ok")
        probe.unlink()
        return directory
    except OSError as exc:
        log.error(
            "Cannot write %s to %s (%s). Using %s instead. THIS STORAGE IS TEMPORARY: "
            "reminders and voice notes will be lost on the next deploy. Add a persistent disk "
            "mounted at %s.", purpose, directory, exc, FALLBACK_DATA_DIR, directory,
        )
        FALLBACK_DATA_DIR.mkdir(parents=True, exist_ok=True)
        return FALLBACK_DATA_DIR


def build_bot(settings: Settings) -> VividBot:
    callback = f"{settings.public_base_url.rstrip('/')}/paid" if settings.public_base_url else ""
    db_path = Path(settings.database_path)
    db_path = usable_dir(db_path.parent, "the database") / db_path.name
    audio_dir = usable_dir(Path(settings.audio_dir), "voice notes")
    if audio_dir == FALLBACK_DATA_DIR:
        audio_dir = FALLBACK_DATA_DIR / "audio"
    return VividBot(
        db=Database(str(db_path)),
        whatsapp=WhatsApp(settings.whatsapp_token, settings.phone_number_id, settings.graph_version),
        ai=ReminderAI(settings.anthropic_model, fast_model=settings.anthropic_fast_model),
        transcriber=Transcriber(settings.asr_url, settings.asr_key),
        payments=Paystack(settings.paystack_secret, callback, settings.paystack_ng_secret),
        sms=ArkeselSMS(settings.arkesel_api_key, settings.sms_sender),
        voice=ArkeselVoice(settings.arkesel_api_key, settings.call_voice_id,
                           f"{settings.public_base_url.rstrip('/')}/arkesel/call/{settings.call_report_token}"
                           if settings.public_base_url else "") if settings.calls_on else None,
        speaker=Speaker(settings.google_tts_key, settings.google_tts_voice),
        call_countries=settings.call_countries,
        plans=settings.plans,
        naira_plans=settings.naira_plans,
        premium_enabled=settings.premium_enabled,
        auto_renew=settings.auto_renew,
        trial_days=settings.trial_days,
        referral_days=settings.referral_days,
        morning_template=settings.morning_template,
        base_url=settings.public_base_url,
        week_template=settings.week_template,
        english_asr=OpenAITranscriber(settings.openai_api_key, settings.openai_transcribe_model),
        sms_schedule_minutes=settings.sms_schedule_minutes,
        sms_every_minutes=settings.sms_every_minutes,
        whatsapp_groups=settings.whatsapp_groups,
        group_template=settings.group_template,
        sms_countries=settings.sms_countries,
        nudge_first_minutes=settings.nudge_first_minutes,
        nudge_interval_minutes=settings.nudge_interval_minutes,
        nudge_max_repeats=settings.nudge_max_repeats,
        missed_after_minutes=settings.missed_after_minutes,
        owner_numbers=settings.owner_numbers,
        tz=settings.timezone,
        audio_dir=str(audio_dir),
        template_name=settings.reminder_template,
        template_lang=settings.reminder_template_lang,
    )


def _check_webhook_subscription(bot: VividBot, settings: Settings) -> None:
    """At start-up, make sure the WhatsApp Business Account forwards messages to this app."""
    waba = [w.strip() for w in os.environ.get("WHATSAPP_BUSINESS_ACCOUNT_ID", "").split(",") if w.strip()]
    try:
        for line in bot.wa.ensure_subscribed(waba or None):
            log.info("Webhook subscription check: %s", line)
    except Exception:
        log.exception("Webhook subscription check failed")


def build_kuu(settings: Settings) -> Kuu | None:
    """The website chatbot, or None when it's switched off or there's no Claude key."""
    if not settings.site_chat or not os.environ.get("ANTHROPIC_API_KEY"):
        return None
    return Kuu(settings.plans, settings.premium_enabled, settings.trial_days,
               model=settings.anthropic_fast_model or settings.anthropic_model,
               twi_model=settings.anthropic_model,
               naira_plans=settings.naira_plans,
               daily_limit=settings.site_chat_daily_limit, twi_daily_limit=settings.site_chat_twi_limit)


def create_app(settings: Settings | None = None, bot: VividBot | None = None, run_async: bool = True,
               kuu: Kuu | None = None) -> Flask:
    settings = settings or Settings()
    bot = bot or build_bot(settings)
    executor = ThreadPoolExecutor(max_workers=8, thread_name_prefix="vivid-msg") if run_async else None

    app = Flask("vivid")
    app.config["SETTINGS"] = settings
    app.config["BOT"] = bot
    kuu = kuu or build_kuu(settings)
    pages.show_chat = kuu is not None
    pages.show_business = settings.business_enabled
    pages.show_calls = settings.calls_on

    def valid_meta_signature(payload: bytes) -> bool:
        header = request.headers.get("X-Hub-Signature-256", "")
        if not settings.app_secret or not header.startswith("sha256="):
            return False
        expected = "sha256=" + hmac.new(settings.app_secret.encode(), payload, "sha256").hexdigest()
        return hmac.compare_digest(expected, header)

    def is_admin() -> bool:
        token = request.headers.get("X-Admin-Token", "")
        return bool(settings.admin_token) and hmac.compare_digest(settings.admin_token, token)

    # Public website. Prices and lengths come from STANDARD_/PREMIUM_PRICE_PESEWAS and STANDARD_/PREMIUM_DAYS.
    @app.get("/")
    def home():
        return site.home_page(settings.plans, settings.premium_enabled, settings.trial_days, settings.naira_plans)

    @app.get("/how-it-works")
    def how_it_works():
        return site.how_it_works_page(settings.trial_days, "business" in settings.plans)

    @app.get("/personal")
    def personal():
        return site.personal_page(settings.plans, settings.premium_enabled, settings.trial_days)

    @app.get("/business")
    def business():
        if "business" not in settings.plans:
            abort(404)
        return site.business_page(settings.plans)

    @app.get("/pricing")
    def pricing():
        return site.pricing_page(settings.plans, settings.premium_enabled, settings.trial_days, settings.naira_plans)

    @app.get("/logo.png")
    @app.get("/logo-<size>.png")
    def logo(size: str = "1024"):
        if size not in LOGO_SIZES:
            abort(404)
        return send_from_directory(BRAND_DIR, f"vivid-icon-{size}.png", max_age=7 * 24 * 3600)

    @app.get("/kuu.jpg")
    @app.get("/kuu-face.jpg")
    def kuu_picture():
        return send_from_directory(BRAND_DIR, request.path.lstrip("/"), mimetype="image/jpeg", max_age=24 * 3600)

    @app.get("/screens/<name>.webp")
    def screen_picture(name: str):
        """The week page on a desktop, laptop and phone, for the VIVID Business page (brand/screens/make.py)."""
        if name not in site.SCREENS:
            abort(404)
        return send_from_directory(BRAND_DIR / "screens", f"{name}.webp", mimetype="image/webp", max_age=24 * 3600)

    @app.post("/kuu/ask")
    def ask_kuu():
        """One question for the website chatbot. Nothing people type here is saved or logged."""
        if kuu is None:
            abort(404)
        if (request.content_length or 0) > 40_000:
            abort(413)
        data = request.get_json(silent=True)
        question = data.get("question") if isinstance(data, dict) else None
        history = data.get("history") if isinstance(data, dict) else None
        if not isinstance(question, str) or not question.strip():
            return jsonify(answer="Please type a question."), 400
        if len(question) > MAX_QUESTION:
            return jsonify(answer=f"That's a bit long for me. Please keep it under {MAX_QUESTION} characters."), 400
        history = [t for t in history if isinstance(t, dict)] if isinstance(history, list) else []
        visitor = (request.headers.get("CF-Connecting-IP")
                   or request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
                   or request.remote_addr or "?")
        try:
            pieces = kuu.answer(question.strip(), history, visitor)
        except KuuBusy as exc:
            return jsonify(answer=str(exc)), 429
        except Exception as exc:
            log.error("Kuu could not answer: %s", type(exc).__name__)
            return jsonify(answer=f"Sorry, I can't answer right now. Please try again soon, or email {pages.contact_email()}."), 503

        def events():
            try:
                for piece in pieces:
                    yield f"data: {json.dumps({'text': piece})}\n\n"
                yield 'data: {"done": true}\n\n'
            except Exception as exc:   # lost Claude halfway: the page tells the visitor
                log.error("Kuu stopped halfway: %s", type(exc).__name__)
            finally:
                pieces.close()

        return app.response_class(events(), mimetype="text/event-stream",
                                  headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"})

    @app.get("/qr.svg")
    def qr_svg():
        return app.response_class(site.whatsapp_qr("svg"), mimetype="image/svg+xml",
                                  headers={"Cache-Control": "public, max-age=3600"})

    @app.get("/qr.png")
    def qr_png():
        return app.response_class(site.whatsapp_qr("png"), mimetype="image/png",
                                  headers={"Cache-Control": "public, max-age=3600"})

    @app.get("/favicon.ico")
    def favicon():
        return send_from_directory(BRAND_DIR, "vivid-icon-64.png", mimetype="image/png", max_age=7 * 24 * 3600)

    @app.get("/health")
    def health():
        return jsonify(status="ok"), 200

    # /webhook/whatsapp is kept because the first version of the bot answered there too.
    @app.get("/webhook")
    @app.get("/webhook/whatsapp")
    def verify():
        if not settings.verify_token:
            return jsonify(error="VERIFY_TOKEN is not configured"), 503
        if hmac.compare_digest(settings.verify_token, request.args.get("hub.verify_token", "")):
            return request.args.get("hub.challenge", ""), 200
        return jsonify(error="verification failed"), 403

    @app.post("/webhook")
    @app.post("/webhook/whatsapp")
    def incoming():
        raw = request.get_data(cache=True)
        if settings.require_signature and not valid_meta_signature(raw):
            log.error("Rejected webhook: bad or missing X-Hub-Signature-256. Is APP_SECRET set to the Meta app secret?")
            return jsonify(error="invalid webhook signature"), 401
        data = request.get_json(silent=True)
        if data is None:
            return jsonify(error="expected a JSON body"), 400
        # Answer Meta immediately; Claude/ASR calls can take a few seconds.
        if executor:
            executor.submit(bot.handle_webhook, data)
        else:
            bot.handle_webhook(data)
        return jsonify(status="ok"), 200

    @app.post("/paystack/webhook")
    def paystack_webhook():
        raw = request.get_data(cache=True)
        if not bot.payments.valid_signature(raw, request.headers.get("x-paystack-signature", "")):
            return jsonify(error="invalid signature"), 401
        event = request.get_json(silent=True) or {}
        if event.get("event") == "charge.success":
            data = event.get("data") or {}
            reference = data.get("reference", "")
            if bot.confirm_payment(reference, data):
                log.info("Subscription activated for payment %s", reference)
        return jsonify(status="ok"), 200

    @app.route("/arkesel/call/<token>", methods=["GET", "POST"])
    def call_report(token: str):
        """Arkesel says how a reminder call went: ?campaign_id=...&recipient=...&status=ANSWERED"""
        if not settings.calls_on or not hmac.compare_digest(token.encode(), settings.call_report_token.encode()):
            abort(404)
        data = request.get_json(silent=True)
        data = {**(data if isinstance(data, dict) else {}), **request.values.to_dict()}
        bot.alerts.report(str(data.get("campaign_id") or ""), str(data.get("status") or ""))
        return jsonify(status="ok"), 200

    @app.get("/w/<token>")
    def week_page(token: str):
        """Someone's private VIVID Business week table."""
        page = bot.week.page(token, request.args.get("from", ""))
        return app.response_class(page or week.closed_page(), status=200 if page else 404, mimetype="text/html", headers={
            "Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Robots-Tag": "noindex, nofollow",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src 'self'; base-uri 'none'; "
                                       "form-action 'none'; frame-ancestors 'none'"})

    # Public pages Meta requires before the app can be published.
    @app.get("/privacy")
    def privacy():
        return pages.privacy_page()

    @app.get("/terms")
    def terms():
        return pages.terms_page(naira=settings.naira_plans is not None)

    @app.get("/data-deletion")
    def data_deletion():
        return pages.data_deletion_page()

    @app.get("/paid")
    def paid():
        return f"<h1>Thank you!</h1><p>Go back to WhatsApp. {BOT_NAME} will confirm your subscription there.</p>"

    @app.post("/admin/subscribers")
    def grant_subscription():
        """Manually activate a subscriber: {"phone": "233241234567", "days": 30, "plan": "premium"}"""
        if not is_admin():
            return jsonify(error="unauthorised"), 401
        body = request.get_json(silent=True) or {}
        phone = "".join(ch for ch in str(body.get("phone", "")) if ch.isdigit())
        if not phone:
            return jsonify(error="phone is required (international format, digits only)"), 400
        plan = str(body.get("plan") or "standard").lower()
        if plan not in settings.plans:
            return jsonify(error="plan must be 'standard' or 'premium'"), 400
        until = bot.extend_subscription(phone, int(body.get("days") or 0) or None, plan)
        return jsonify(phone=phone, plan=plan, subscribed_until=until.isoformat()), 200

    missing = [name for name, value in [
        ("VERIFY_TOKEN", settings.verify_token), ("WHATSAPP_TOKEN", settings.whatsapp_token),
        ("WHATSAPP_PHONE_NUMBER_ID", settings.phone_number_id),
        ("APP_SECRET", settings.app_secret if settings.require_signature else "ok"),
    ] if not value]
    if settings.whatsapp_token:
        # Never log the token itself. Its length, and how many pasted extras were removed, help spot a bad paste.
        # (Meta access tokens start with "EA"; the letters after that vary.)
        raw = os.environ.get("WHATSAPP_TOKEN", "")
        log.info("WhatsApp token loaded: %d characters (%d hidden/extra characters removed).",
                 len(settings.whatsapp_token), len(raw) - len(settings.whatsapp_token))
        if not settings.whatsapp_token.startswith("EA"):
            log.warning("WHATSAPP_TOKEN does not start with 'EA' (it starts with %s); "
                        "it may not be a Meta access token.", ascii(settings.whatsapp_token[:2]))
    if missing:
        log.error("Missing settings: %s. VIVID cannot receive or send WhatsApp messages until they are set.", ", ".join(missing))

    if settings.run_scheduler:
        start_scheduler(bot, settings.scheduler_interval)
        if settings.whatsapp_token:
            threading.Thread(target=_check_webhook_subscription, args=(bot, settings), daemon=True).start()

    return app


class ServerApp:
    """What gunicorn runs ("app:app"). VIVID itself is built inside the process that answers requests.

    Render starts gunicorn with --preload, which imports this file in a parent process and then forks the
    worker. A bot built at import would have its scheduler in the parent, and if the scheduler held the
    database lock at that moment the worker's copy stayed locked forever: messages arrived, no replies.
    """

    def __init__(self, build=create_app):
        self._build = build
        self._lock = threading.Lock()
        self._app = None

    def start(self):
        """Builds VIVID and starts its scheduler, once. gunicorn.conf.py calls this in the worker."""
        with self._lock:
            if self._app is None:
                self._app = self._build()
            return self._app

    def __call__(self, environ, start_response):
        return (self._app or self.start())(environ, start_response)


if __name__ == "__main__":
    create_app().run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")))
else:
    app = ServerApp()
