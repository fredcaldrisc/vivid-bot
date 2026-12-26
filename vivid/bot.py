"""VIVID conversation flow and reminder delivery.

Creating a reminder (What + When + Who):
  1. Casual message (text or voice):  "Remind me to call driver Kwame on Friday 1pm"
  2. VIVID asks for the vivid description.
  3. Vivid description (text or voice): "...to tell him to go and service the truck after his trip"

When it is due:
  - WhatsApp first: the reporting-form text ("Time to call driver Kwame to ask him to ...")
    or the subscriber's own voice note, with a ✅ Done button.
  - If WhatsApp hasn't reached the phone within SMS_FALLBACK_MINUTES (phone off / no data),
    or the WhatsApp send fails, the same reminder goes out by SMS.
  - Not marked Done within MISSED_AFTER_MINUTES -> Missed.
  - "list" shows Upcoming / Done / Missed.
"""

import json
import logging
import re
import uuid
from contextlib import contextmanager
from contextvars import ContextVar, copy_context
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from threading import Lock
from urllib.parse import quote
from zoneinfo import ZoneInfo

from . import BOT_NAME, PRODUCT_NAME
from .ai import AIError, ReminderAI
from .calls import Alerts
from .calendar_card import render_calendar
from .dates import DayRange, parse_notes_date
from .presets import BY_KEY as PRESETS_BY_KEY, MENU_WORDS as PRESET_MENU_WORDS, presets_for
from .repeat import LABELS as REPEAT_LABELS, next_occurrence
from .brief import line_for
from .reportcard import Week, render_report_card
from .themes import THEMES, UNIVERSITIES, find_theme
from .snooze import parse_snooze
from .db import Database, iso, parse_iso, utcnow
from .countries import GHANA, country_of, find_phone, not_served
from .payments import Paystack
from .renewals import OFF_RE, ON_RE, Renewals
from .plans import BUSINESS, PREMIUM, STANDARD, build_plans, parse_choice
from .team import BUSINESS_WORDS, Team

TRIAL = "trial"  # stored as the user's plan during the free trial; gets Standard features
from .sms import ArkeselSMS
from .documents import transcript_docx, transcript_pdf
from .speech import OpenAITranscriber, Transcriber
from .stickynote import notes_pdf, render_sticky_note, render_sticky_note_pngs, sticky_note_pages, when_text
from .week import WeekTable
from .whatsapp import WhatsApp

log = logging.getLogger(__name__)

# WhatsApp only allows free-form messages within 24h of the user's last message.
SERVICE_WINDOW = timedelta(hours=23, minutes=50)
HISTORY_DAYS = 7

HELP_WORDS = {"help", "menu", "start", "hi", "hello", "hey", "boa me", "mmoa"}
LIST_WORDS = {"list", "my reminders", "reminders", "history"}
# Sharing: "remind Kofi 0241234567 to pay rent Friday 6pm", "remind choir to rehearse Saturday 4pm".
OTHER_RE = re.compile(r"^remind\s+(?!me\b|myself\b|us\b)(.+?)\s+(?:to|that|about|of)\s+(.+)$", re.I)
# The country of the person VIVID is dealing with right now: sets the clock and the wording (see VividBot._as).
CURRENT_COUNTRY: ContextVar = ContextVar("vivid_country", default=GHANA)
ACCEPT_RE = re.compile(r"^(?:ok|okay|join|accept|yes)\s+vivid\s+([a-z0-9]{5})\b")
REF_RE = re.compile(r"\(invite ([a-z0-9]{6})\)")
NEW_GROUP_RE = re.compile(r"^(?:new|create|make|start)\s+(?:a\s+)?group\s+(?:called\s+)?(.+)$")
DELETE_GROUP_RE = re.compile(r"^(?:delete|remove)\s+group\s+(.+)$")
GIFT_RE = re.compile(r"^gift\s+(?:(standard|premium)\s+)?(?:to\s+)?(.+)$")
GROUPS_WORDS = {"groups", "my groups", "group", "group reminders"}
STOP_OTHERS_WORDS = {"stop others", "stop reminders from others", "leave groups", "leave all groups"}
INVITE_WORDS = {"invite", "refer", "share", "invite friends", "share vivid", "refer a friend", "free week"}
GIFT_WORDS = {"gift", "gift vivid", "gift a subscription", "buy for someone"}
BRIEF_MENU_WORDS = {"morning brief", "brief", "daily brief", "morning", "good morning brief"}
BRIEF_BIBLE_WORDS = {"morning brief bible", "morning brief verse", "brief bible", "bible verse", "daily verse",
                     "morning verse", "morning brief on"}
BRIEF_MOTIVATION_WORDS = {"morning brief motivation", "brief motivation", "motivation", "daily motivation",
                          "morning motivation"}
BRIEF_OFF_WORDS = {"morning brief off", "brief off", "stop morning brief", "stop brief", "no morning brief"}
THEME_WORDS = {"themes", "theme", "colours", "colors", "change theme", "change colour", "change color", "styles"}
THEME_RE = re.compile(r"^(?:theme|style)\s+(.+)$")                      # "theme kente", "theme knust"
THEME_AFTER_RE = re.compile(r"^(.+?)\s+(?:theme|colours?|colors?)$")      # "knust colours" (only if it's a theme)
AUNTIE_ON_WORDS = {"auntie", "auntie on", "auntie mode", "strict auntie", "strict auntie mode", "be strict",
                   "strict mode", "auntie mode on"}
AUNTIE_OFF_WORDS = {"auntie off", "auntie mode off", "normal mode", "friendly mode", "be nice", "strict off"}
REPORT_WORDS = {"report", "report card", "my report", "weekly report", "my week", "how did i do", "score"}
# Strict Auntie: what she says when a reminder is due, on each nudge, and when it's Done.
AUNTIE_OPENERS = ["👵🏾 *Auntie says:* it's time. Don't let me call you twice.",
                  "👵🏾 *Auntie is here.* Get up and do it now.",
                  "👵🏾 *Hello, my child.* You know what time it is."]
AUNTIE_NUDGES = ["👀 *Auntie:* I'm still waiting o.",
                 "😤 *Auntie:* Ei! You haven't done it yet?",
                 "📵 *Auntie:* Put that phone down and do it.",
                 "🙄 *Auntie:* Is it me you're ignoring?",
                 "🩴 *Auntie:* Don't let me come there o!",
                 "😩 *Auntie:* Last warning. Do it now!"]
AUNTIE_PRAISE = ["👏🏾 Ayekoo! See, was that hard?", "👵🏾 Good child. I'm proud of you.",
                 "✅ Well done. Now, the next one."]
RENEW_WORDS = {"renew", "pay", "subscribe"}      # already subscribed: pay for the next period now
SUBSCRIBE_WORDS = {"subscribe", "pay", "renew", "status", "subscription", "plan", "my plan"}
UPGRADE_WORDS = {"premium", "upgrade", "go premium"}
# A reminder left half-finished this long is dropped, so their next message is read as something new.
STALE_QUESTION = timedelta(hours=12)
CANCEL_DRAFT_WORDS = {"cancel", "stop", "gyae"}
DELETE_WORDS = {"delete my data", "delete my account", "delete me"}
DONE_WORDS = {"done", "✅", "ok done", "finished", "mawie", "mayɛ"}
CANCEL_RE = re.compile(r"^(?:cancel|delete|remove)\s*#?\s*(\d+)$", re.IGNORECASE)
DONE_RE = re.compile(r"^done\s*#?\s*(\d+)$", re.IGNORECASE)
NOTES_WORDS = {"notes", "my notes", "sticky notes", "note list"}
NOTE_RE = re.compile(r"^(?:open\s+)?note\s*#?\s*(\d+)$", re.IGNORECASE)
DELETE_NOTE_RE = re.compile(r"^(?:delete|remove)\s+note\s*#?\s*(\d+)$", re.IGNORECASE)
LONG_RECORDING = 2500     # characters, about 3 minutes of speech: longer is work for the transcriber (Premium)
TRANSCRIBE_RE = re.compile(r"^(?:transcribe|transcriber|transcription|transcribe it)(?:\s+(?:in\s+)?(english|twi|en|tw))?$")
TRANSCRIBE_STOP_WORDS = {"stop", "done", "exit", "finish", "finished", "close", "cancel", "gyae"}
TRANSCRIPTS_WORDS = {"transcripts", "my transcripts", "transcript list"}
TRANSCRIPT_RE = re.compile(r"^(?:open\s+)?transcript\s*#?\s*(\d+)$")
STUDY_RE = re.compile(r"^(?:study|study notes|summary|summarise|summarize|flashcards|questions)(?:\s+(?:for|of))?"
                      r"\s+transcript\s*#?\s*(\d+)$")
DELETE_TRANSCRIPT_RE = re.compile(r"^(?:delete|remove)\s+transcript\s*#?\s*(\d+)$")
DOWNLOAD_TRANSCRIPT_RE = re.compile(
    r"^(download|save|export|pdf|word|doc|docx)\s+transcript\s*#?\s*(\d+)(?:\s+(?:as\s+)?(?:a\s+)?(pdf|word|doc|docx))?$")
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
GALLERY_HINT = ("🖼️ To save to your gallery: tap the picture, then ⋮ → *Save* (Android) "
                "or the share button → *Save Image* (iPhone).")
ACTION_WORDS = {"download", "export", "save", "print"}
PDF_WORDS = {"pdf"}
IMAGE_WORDS = {"gallery", "image", "images", "picture", "pictures", "photo", "photos", "png", "jpg"}
DOWNLOAD_FILLER = {"note", "notes", "sticky", "my", "all", "the", "as", "a", "an", "of", "it", "me", "file",
                   "to", "in", "into", "phone"}


def parse_download(command: str) -> tuple[bool, int | None, str | None]:
    """Understands short download requests, however they're typed: "download note 3", "Download note #3.",
    "download sticky note 3", "pdf 3", "save note 3 to gallery", "download notes", "download", "pdf".
    Returns (is_download_request, note_number or None for all notes, "pdf" | "image" | None if not said)."""
    words = re.sub(r"[^\w\s]", " ", command.lower()).split()
    triggers = ACTION_WORDS | PDF_WORDS | IMAGE_WORDS
    if not words or len(words) > 7 or (words[0] not in triggers and words[-1] not in triggers):
        return False, None, None  # e.g. a longer sentence that only mentions "save" somewhere
    present = set(words)
    rest = [w for w in words if w not in triggers]
    if {w for w in rest if not w.isdigit()} - DOWNLOAD_FILLER:
        return False, None, None  # "save my number 024...", "save the date: wedding..." aren't downloads
    about_notes = bool({"note", "notes", "sticky"} & present)
    has_format = bool((PDF_WORDS | IMAGE_WORDS) & present)
    if not (PDF_WORDS & present or "download" in present or "export" in present or about_notes or has_format):
        return False, None, None  # a bare "save" or "print"
    if not (ACTION_WORDS & present or PDF_WORDS & present or about_notes):
        return False, None, None  # a bare "picture" or "gallery"
    fmt = "pdf" if PDF_WORDS & present or "print" in present else "image" if IMAGE_WORDS & present else None
    numbers = [int(w) for w in rest if w.isdigit()]
    return True, (numbers[0] if numbers else None), fmt


def fmt_time(dt: datetime) -> str:
    hour = dt.strftime("%I").lstrip("0") or "12"
    return f"{dt:%a %d %b} at {hour}:{dt:%M} {dt:%p}"


WELCOME_PICTURE = Path(__file__).resolve().parent.parent / "brand" / "welcome.jpg"


class VividBot:
    def __init__(
        self,
        db: Database,
        whatsapp: WhatsApp,
        ai: ReminderAI,
        transcriber: Transcriber,
        payments: Paystack,
        sms: ArkeselSMS | None = None,
        tz: str = "Africa/Accra",
        audio_dir: str = "data/audio",
        template_name: str = "vivid_reminder",
        template_lang: str = "en",
        plans: dict | None = None,
        naira_plans: dict | None = None,
        sms_schedule_minutes: tuple = (5, 15, 30, 60, 90),
        nudge_first_minutes: int = 10,
        nudge_interval_minutes: int = 5,
        nudge_max_repeats: int = 6,
        missed_after_minutes: int = 120,
        owner_numbers: frozenset | set | tuple = (),
        premium_enabled: bool = True,
        auto_renew: bool = True,
        trial_days: int = 7,
        english_asr: OpenAITranscriber | None = None,
        referral_days: int = 7,
        morning_template: str = "",
        sms_every_minutes: int = 10,
        whatsapp_groups: bool = False,
        group_template: str = "",
        sms_countries: tuple = ("233",),
        voice=None,
        speaker=None,
        call_countries: tuple = ("233",),
        base_url: str = "",
        week_template: str = "",
    ):
        self.db = db
        self.wa = whatsapp
        self.ai = ai
        self.asr = transcriber
        self.payments = payments
        self.renewals = Renewals(self, auto_renew)
        self.team = Team(self)      # VIVID Business
        self.week = WeekTable(self, base_url, week_template)     # its week table and private page
        self.alerts = Alerts(self, voice, speaker, call_countries)     # WhatsApp, + SMS or + a phone call
        self.sms = sms or ArkeselSMS("")
        self.home_tz = ZoneInfo(tz)
        self.sms_countries = tuple(sms_countries)
        self.audio_dir = Path(audio_dir)
        self.template_name = template_name
        self.template_lang = template_lang
        self.plans = plans or build_plans(3000, 7000, 30, 30)
        self.naira_plans = naira_plans      # None: Nigerians pay the cedi price by card
        self.sms_schedule = [timedelta(minutes=m) for m in sms_schedule_minutes] or [timedelta(minutes=5)]
        self.nudge_first = timedelta(minutes=nudge_first_minutes)
        self.nudge_interval = timedelta(minutes=nudge_interval_minutes)
        self.nudge_max = nudge_max_repeats
        self.missed_after = timedelta(minutes=missed_after_minutes)
        self.owner_numbers = frozenset(owner_numbers)
        self.premium_enabled = premium_enabled
        self.trial_days = trial_days
        self.referral_days = referral_days
        self.morning_template = morning_template
        self.sms_every = timedelta(minutes=max(1, sms_every_minutes))
        self.whatsapp_groups = whatsapp_groups
        self.group_template = group_template
        self.english_asr = english_asr or OpenAITranscriber("")
        self._pool = ThreadPoolExecutor(max_workers=6, thread_name_prefix="vivid-work")  # pictures in parallel
        self._locks: defaultdict[str, Lock] = defaultdict(Lock)

    # ---- whose clock and wording ----
    @contextmanager
    def _as(self, phone: str):
        """Everything inside is said in this person's local time, with their country's wording."""
        token = CURRENT_COUNTRY.set(country_of(phone))
        try:
            yield
        finally:
            CURRENT_COUNTRY.reset(token)

    @property
    def country(self):
        return CURRENT_COUNTRY.get()

    @property
    def tz(self) -> ZoneInfo:
        return self.home_tz if self.country is GHANA else ZoneInfo(self.country.tz)

    @property
    def in_naira(self) -> bool:
        return self.country is not GHANA and self.naira_plans is not None

    @property
    def plans(self) -> dict:
        """The plans at the price this person pays."""
        return self.naira_plans if self.in_naira else self._plans

    @plans.setter
    def plans(self, plans: dict) -> None:
        self._plans = plans

    @property
    def pay_ways(self) -> str:
        return "OPay, bank or card" if self.in_naira else self.country.pay_ways

    @property
    def price_note(self) -> str:
        return "" if self.in_naira else self.country.price_note

    @property
    def _opay_hint(self) -> str:
        return "\nFor OPay, choose *Bank* on that page, then *OPay*." if self.in_naira else ""

    def _work(self, job, *args):
        """Runs a job on another thread, for the same person."""
        return self._pool.submit(copy_context().run, job, *args)

    def refuse_number(self, phone: str, number: str) -> bool:
        """Tells `phone` when the number they gave is in a country VIVID isn't open in."""
        if not_served(number):
            self.say(phone, f"🇬🇭 {BOT_NAME} works with Ghana WhatsApp numbers only. Please send a Ghana number, e.g. "
                            f"*{self.country.example}*.")
            return True
        return False

    def _sms_reaches(self, phone: str) -> bool:
        return self.sms.enabled and phone.startswith(self.sms_countries)

    # ------------------------------------------------------------------ inbound
    def handle_webhook(self, payload: dict) -> None:
        for entry in payload.get("entry", []):
            for change in entry.get("changes", []):
                value = change.get("value", {})
                for status in value.get("statuses", []):
                    try:
                        self.handle_status(status)
                    except Exception:
                        log.exception("Failed to handle status %s", status.get("id"))
                names = {c.get("wa_id"): c.get("profile", {}).get("name") for c in value.get("contacts", [])}
                for event in value.get("groups", []):
                    try:
                        self._handle_group_event(event)
                    except Exception:
                        log.exception("Failed to handle group event %s", event.get("type"))
                for message in value.get("messages", []):
                    if message.get("group_id"):
                        # People talking in a group: never answer. It only opens the group's 24h window.
                        if group := self.db.wa_group(message["group_id"]):
                            self.db.update_group(group["code"], window_at=iso(utcnow()))
                        continue
                    try:
                        self.handle_message(message, names.get(message.get("from")))
                    except Exception:
                        log.exception("Failed to handle message %s", message.get("id"))

    def handle_status(self, status: dict) -> None:
        """WhatsApp tells us when a message reached the phone (delivered) or was read."""
        reminder = self.db.record_delivery(status.get("id", ""), status.get("status", ""))
        if reminder and status.get("status") == "failed" and not reminder.get("group_id"):
            log.warning("WhatsApp delivery failed for reminder %s: %s", reminder["id"], status.get("errors"))
            self._send_sms(reminder)

    def handle_message(self, msg: dict, name: str | None = None) -> None:
        phone = msg["from"]
        if not self.db.mark_processed(msg["id"]):
            return
        if not_served(phone):       # nothing about them is stored
            if msg.get("type") != "reaction":
                self.say(phone, f"🇬🇭 Thanks for writing! {BOT_NAME} works with Ghana WhatsApp numbers (+233) only, so I "
                                "can't set reminders for this number.")
            return
        if hasattr(self.wa, "show_typing"):
            self.wa.show_typing(msg["id"])  # they see "typing…" straight away
        with self._locks[phone], self._as(phone):
            self._handle(phone, msg, name)

    def _handle(self, phone: str, msg: dict, name: str | None) -> None:
        user = self.db.get_or_create_user(phone, name)
        self.db.touch_inbound(phone)
        kind = msg.get("type")

        if kind in ("button", "interactive"):
            self._handle_button(phone, self._button_id(msg), (msg.get("context") or {}).get("id"))
            return

        # `user` was read before touch_inbound, so this is when they wrote the time before.
        before = parse_iso(user.get("last_inbound_at"))
        if user["state"] in ("awaiting_time", "awaiting_vivid") and before and utcnow() - before > STALE_QUESTION:
            self.db.set_state(phone, "idle")
            user = self.db.get_user(phone)

        # A reply opens the 24h window, so voice reminders that fired outside it can now play.
        self._deliver_awaiting(phone, voice_only=True)

        text = (msg.get("text") or {}).get("body", "").strip() if kind == "text" else ""
        command = " ".join(text.lower().split())

        # Data deletion works for everyone, subscribed or not.
        if user["state"] == "confirm_delete":
            if command == "delete all":
                self._delete_everything(phone)
            else:
                self.db.set_state(phone, "idle")
                self.say(phone, "Okay, nothing was deleted. 👍")
            return
        if command in DELETE_WORDS:
            self.db.set_state(phone, "confirm_delete")
            self.say(
                phone,
                "⚠️ This permanently deletes everything VIVID holds about you: your profile, all reminders "
                "(upcoming and past) and your saved voice notes. Any remaining subscription time is lost.\n\n"
                "Reply *DELETE ALL* to confirm, or anything else to cancel.",
            )
            return

        # Stopping auto-renew always works, subscribed or not.
        if OFF_RE.match(command):
            self.renewals.turn_off(phone)
            return
        if ON_RE.match(command) and self.renewals.enabled and phone not in self.owner_numbers:
            if self.renewals.is_on(user):
                self.say(phone, self.renewals.summary(user))
            else:
                self._pay_link(phone, self._own_plan(user), auto=True)
            return

        # Accepting someone's reminders (or joining a group) works without a subscription.
        if match := ACCEPT_RE.match(command):
            self._accept_invite(phone, user, match.group(1))
            return
        invited = False
        if match := REF_RE.search(command):
            invited = self._note_referral(phone, user, match.group(1))
        if user.get("gift_note") and self.is_subscribed(user):
            self._show_gift(phone, user)
            if invited or command in HELP_WORDS or "gift" in command:
                return

        if not self.is_subscribed(user) and self._start_trial(phone, user):
            user = self.db.get_user(phone)
            if invited or command in HELP_WORDS or kind not in ("text", "audio"):
                return  # the welcome already explains what to do
            # Otherwise carry on: their first message may already be a reminder.

        if not self.is_subscribed(user):
            choice = parse_choice(command)
            if command in BUSINESS_WORDS and BUSINESS in self.plans:
                self.team.describe(phone)
            elif choice == PREMIUM and not self.premium_enabled:
                self._describe_premium(phone, subscribed=False)
            elif choice:
                self._send_checkout(phone, choice)
            else:
                self._send_subscribe(phone, first_time=user["subscribed_until"] is None,
                                     trial_ended=user.get("plan") == TRIAL,
                                     team_ended=self.db.team_of(phone) is not None)
            return

        # Transcriber mode: every recording is transcribed until they say stop (or send something else).
        if user["state"] == "transcribe":
            if self._audio_id(msg):
                self._transcribe_recording(phone, msg)
                return
            if command in TRANSCRIBE_STOP_WORDS:
                self.db.set_state(phone, "idle")
                self.say(phone, "🎙️ Transcriber closed. Send *transcripts* to see everything I've transcribed.")
                return
            self.db.set_state(phone, "idle")  # anything else: leave the transcriber and carry on as usual
            user = self.db.get_user(phone)

        if self._photo_media(msg):
            self._receive_photo(phone, msg)
            return
        if kind == "document" and (media_id := self._audio_id(msg)) and msg["document"]["mime_type"].startswith("audio/"):
            kind = "audio"      # an audio file sent as a document: the same as a voice note
            msg = {**msg, "type": "audio", "audio": {"id": media_id, "mime_type": msg["document"]["mime_type"]}}
        if kind not in ("text", "audio"):
            self.say(phone, "I can read text, voice notes, and photos of timetables, appointment cards or "
                            "invitations. 🙏")
            return

        if TRANSCRIBE_RE.match(command):
            self._open_transcriber(phone, user)
            return
        if command in TRANSCRIPTS_WORDS:
            self._send_transcripts_list(phone)
            return
        if match := TRANSCRIPT_RE.match(command):
            self._show_transcript(phone, int(match.group(1)))
            return
        if match := STUDY_RE.match(command):
            self._study_notes(phone, int(match.group(1)))
            return
        if match := DELETE_TRANSCRIPT_RE.match(command):
            ok = self.db.delete_transcript(phone, int(match.group(1)))
            self.say(phone, f"🗑️ Transcript #{match.group(1)} deleted." if ok
                     else "I couldn't find that transcript. Reply *transcripts* to see yours.")
            return
        if match := DOWNLOAD_TRANSCRIPT_RE.match(command):
            said = match.group(3) or (match.group(1) if match.group(1) in {"pdf", "word", "doc", "docx"} else None)
            fmt = None if said is None else ("pdf" if said == "pdf" else "docx")
            self._download_transcript(phone, int(match.group(2)), fmt)
            return

        if self.team.handle(phone, user, text, command) or (user["state"] == "idle" and self.alerts.handle(phone, command)):
            return

        if self.on_trial(user):
            choice = parse_choice(command)
            if choice == STANDARD or (choice == PREMIUM and self.premium_enabled):
                self._send_checkout(phone, choice)
                return

        if command in SUBSCRIBE_WORDS:
            if phone in self.owner_numbers:
                self.say(phone, f"✅ You have owner access to {PRODUCT_NAME} (all Premium features): no subscription needed.")
                return
            if not self._own_active(user) or user.get("plan") == TRIAL:
                if boss := self.team.boss_of(phone):
                    self.say(phone, f"✅ You're on *{self._first_name(boss, 'your employer')}*'s {self.plans[BUSINESS].title} "
                                    "plan. There's nothing for you to pay. Send *leave team* to leave it.")
                    return
            plan = self.plans[self.plan_of(user)]
            until = parse_iso(user["subscribed_until"]).astimezone(self.tz)
            if self.on_trial(user):
                self.say(phone, f"🎁 You're on the *free trial* until {fmt_time(until)}.\n\n"
                                f"Reply *1* to subscribe to *{plan.name}* now ({plan.price_text} for {plan.days} days). "
                                "Your remaining trial days are added on top.")
                return
            if command in RENEW_WORDS and not self.renewals.is_on(user):
                self._send_checkout(phone, self._own_plan(user))
                return
            upsell = f"\n\n{self.renewals.summary(user)}" if self.renewals.enabled else ""
            if plan.key == STANDARD and self.premium_enabled:
                premium = self.plans[PREMIUM]
                longer = f"{premium.days} days instead of {plan.days}, plus " if premium.days > plan.days else ""
                extra = ("unlimited SMS backup when WhatsApp can't reach you" if self._sms_offered
                         else "the transcriber (recordings to text)")
                upsell += (f"\n\nWant {longer}{extra}? Reply *premium* to upgrade ({premium.price_text} for {premium.days} days).")
            if plan.key == BUSINESS:
                upsell = f"\n\n{self.team.seats_line(phone)}{upsell}"
            elif BUSINESS in self.plans:
                upsell += "\n\n🏢 Run a business? Send *business*."
            self.say(phone, f"✅ Your *{plan.name}* subscription is active until {fmt_time(until)}.{upsell}")
            return
        if command in UPGRADE_WORDS:
            if self.premium_enabled:
                self._send_checkout(phone, PREMIUM)
            else:
                self._describe_premium(phone, subscribed=True)
            return
        if command in LIST_WORDS:
            self._send_list(phone)
            return
        if command in INVITE_WORDS:
            self._send_invite(phone, user)
            return
        if command in GIFT_WORDS:
            self.say(phone, "🎁 *Gift VIVID* to someone: send *gift* and their WhatsApp number, e.g. "
                            f"*gift {self.country.example.split()[1]}*. You pay, they get "
                            f"{self.plans[STANDARD].days} days of {PRODUCT_NAME}.")
            return
        if match := GIFT_RE.match(command):
            self._start_gift(phone, match.group(2), match.group(1))
            return
        if command in BRIEF_MENU_WORDS:
            self.wa.send_buttons(phone, "🌅 *Morning brief* at 6am: today's reminders, plus a line to start the day.",
                                 [("brief:bible", "📖 Bible verse"), ("brief:motivation", "💪 Motivation"),
                                  ("brief:off", "Off")])
            return
        if command in BRIEF_BIBLE_WORDS | BRIEF_MOTIVATION_WORDS | BRIEF_OFF_WORDS:
            self._set_brief(phone, "off" if command in BRIEF_OFF_WORDS else
                            "bible" if command in BRIEF_BIBLE_WORDS else "motivation")
            return
        if command in GROUPS_WORDS:
            self._send_groups(phone)
            return
        if match := NEW_GROUP_RE.match(command):
            self._new_group(phone, user, match.group(1))
            return
        if match := DELETE_GROUP_RE.match(command):
            name = match.group(1).strip()
            group = self.db.group_invite(phone, name)
            if group and group.get("wa_group_id"):
                try:
                    self.wa.delete_group(group["wa_group_id"])
                except Exception:
                    log.warning("Could not delete the WhatsApp group", exc_info=True)
            self.say(phone, f"🗑️ Group *{name}* deleted." if self.db.delete_group(phone, name)
                     else "I couldn't find that group. Send *groups* to see yours.")
            return
        if command in STOP_OTHERS_WORDS:
            self.db.leave_circles(phone)
            self.say(phone, "🔕 Done. Nobody else can set reminders for you now, and the ones they set are "
                            "cancelled. Your own reminders are untouched.")
            return
        if user["state"] == "idle" and (match := OTHER_RE.match(text)):
            if self._remind_others(phone, user, match.group(1), match.group(2)):
                return
        if command in THEME_WORDS:
            self._send_themes(phone)
            return
        if match := THEME_RE.match(command):
            self._set_theme(phone, user, match.group(1))
            return
        if (match := THEME_AFTER_RE.match(command)) and find_theme(match.group(1)):
            self._set_theme(phone, user, match.group(1))
            return
        if command in AUNTIE_ON_WORDS:
            self.db.set_user_field(phone, "personality", "auntie")
            self.say(phone, "👵🏾 *Strict Auntie mode is ON.*\nI won't let you rest until it's done. "
                            "You've been warned. 🩴\n_Reply *auntie off* to go back to normal._")
            return
        if command in AUNTIE_OFF_WORDS:
            self.db.set_user_field(phone, "personality", None)
            self.say(phone, "🙂 Back to friendly mode.")
            return
        if command in REPORT_WORDS:
            self._send_report_card(phone, user)
            return
        if command in PRESET_MENU_WORDS:
            self.wa.send_list(phone, f"{self.country.flag} *Quick reminders*: pick one, then tell me when.", "Choose",
                              [(f"gh:{p.key}", p.title, p.description) for p in presets_for(self.country)])
            return
        if command in NOTES_WORDS:
            self._send_notes_list(phone)
            return
        if match := NOTE_RE.match(command):
            note = self.db.get_note(phone, int(match.group(1)))
            if note:
                self._send_note(phone, note)
            else:
                self.say(phone, "I couldn't find that note. Reply *notes* to see yours.")
            return
        if match := DELETE_NOTE_RE.match(command):
            self._delete_note(phone, int(match.group(1)))
            return
        if asked := parse_notes_date(command, self.now_local().date()):
            self._send_notes_on(phone, *asked)
            return
        is_download, note_number, fmt = parse_download(command)
        if is_download:
            log.info("Notes download requested (%s, %s)", f"note {note_number}" if note_number else "all notes",
                     fmt or "asking which format")
            self._download_notes(phone, note_number, fmt)
            return
        if match := CANCEL_RE.match(command):
            ok = self.db.cancel_reminder(phone, int(match.group(1)))
            self.say(phone, "🗑️ Reminder cancelled." if ok else "I couldn't find that upcoming reminder. Reply *list* to see them.")
            return
        if (match := DONE_RE.match(command)) and (early := self.db.finish_early(phone, int(match.group(1)))):
            self._book_next(early)
            if early.get("card_id"):
                self.team.board.reminder_done(phone, early)
            self.say(phone, f"✅ Done early: *{early['task']}*. I won't remind you about it.")
            return
        if match := DONE_RE.match(command):
            self._mark_done(phone, int(match.group(1)))
            return
        if user["state"] == "idle" and (snooze_to := parse_snooze(command, self.now_local())):
            target = self.db.latest_snoozable(phone)
            if target:
                self._snooze(phone, target["id"], snooze_to)
                return
        if command in DONE_WORDS and user["state"] == "idle":
            latest = self.db.latest_open(phone)
            if latest:
                self._mark_done(phone, latest["id"])
            else:
                self.say(phone, "There's no reminder waiting to be marked done. Reply *list* to see yours.")
            return
        if command in CANCEL_DRAFT_WORDS and user["state"] != "idle":
            self.db.set_state(phone, "idle")
            self.say(phone, "Okay, I've discarded that reminder.")
            return
        if command in HELP_WORDS and user["state"] == "idle":
            self._send_help(phone, user.get("name"))
            return

        state = user["state"]
        if state == "awaiting_vivid":
            self._receive_vivid(phone, msg, user["draft"] or {})
        elif state == "awaiting_time":
            self._receive_time(phone, msg, user["draft"] or {})
        elif state == "photo_confirm" and (picked := self._photo_choice(command, user["draft"] or {})) is not None:
            self._set_photo_reminders(phone, user["draft"] or {}, picked)
        else:
            self._receive_casual(phone, msg)

    @staticmethod
    def _button_id(msg: dict) -> str:
        if msg.get("type") == "button":  # template quick-reply
            return (msg.get("button") or {}).get("payload", "")
        interactive = msg.get("interactive") or {}
        reply = interactive.get("button_reply") or interactive.get("list_reply") or {}
        return reply.get("id", "")

    def _handle_button(self, phone: str, button_id: str, tapped_message: str | None = None) -> None:
        action, _, raw_id = button_id.partition(":")
        if action == "al":  # how to be reminded: "al:call:12" (one reminder) / "al:call" (always)
            user = self.db.get_user(phone)
            if user and self.is_subscribed(user):
                self.alerts.button(phone, raw_id)
            return
        if action == "wk":  # the Business week table
            self.week.handle(phone, "week")
            return
        if action == "bd":  # project boards (VIVID Business)
            self.team.board.button(phone, raw_id)
            return
        if action == "tr":  # language buttons from the first version of the transcriber
            user = self.db.get_user(phone)
            if user and self.is_subscribed(user):
                self._open_transcriber(phone, user)
            return
        if action == "tx":  # "tx:pdf:5" / "tx:docx:5": a transcript as a file; "tx:study:5": study notes
            fmt, _, target = raw_id.partition(":")
            if target.isdigit() and fmt == "study":
                self._study_notes(phone, int(target))
            elif target.isdigit():
                self._download_transcript(phone, int(target), "pdf" if fmt == "pdf" else "docx")
            return
        if action == "snooze":  # "snooze:10:5" = 10 minutes, reminder 5
            minutes, _, target = raw_id.partition(":")
            if minutes.isdigit() and target.isdigit():
                self._snooze(phone, int(target), self.now_local() + timedelta(minutes=int(minutes)))
            return
        if action == "vn":  # "vn:remind" / "vn:note": what to do with a recording VIVID wasn't sure about
            user = self.db.get_user(phone) or {}
            draft = user.get("draft") or {}
            if user.get("state") != "idle" or not draft.get("heard") or not self.is_subscribed(user):
                self.say(phone, "Please send that recording again. 🙏")
            elif raw_id == "note":
                self.db.set_state(phone, "idle")
                self._keep_note(phone, " ".join(draft["heard"].split()[:6]), draft["heard"])
            else:
                self.db.set_state(phone, "awaiting_time", {
                    "task": draft["heard"][:200], "who": "", "casual_text": draft["heard"], "casual_kind": "audio",
                    "language": draft.get("language", "en")})
                self.say(phone, "⏰ When? e.g. *6:30pm today*")
            return
        if action == "pay":  # "pay:standard:auto" / "pay:standard:once"
            plan_key, _, how = raw_id.partition(":")
            if plan_key in self.plans and (plan_key != PREMIUM or self.premium_enabled):
                self._pay_link(phone, plan_key, auto=how == "auto")
            return
        if action == "buy" and raw_id == BUSINESS and BUSINESS in self.plans:
            self._send_checkout(phone, BUSINESS)
            return
        if action == "renew":  # a button under a renewal message sent as a template
            self.say(phone, self.renewals.summary(self.db.get_user(phone) or {}))
            return
        if action == "brief" and raw_id in ("bible", "motivation", "off"):
            self._set_brief(phone, raw_id)
            return
        if action == "gh" and raw_id in PRESETS_BY_KEY:  # a quick reminder picked from the list
            p = PRESETS_BY_KEY[raw_id]
            self.db.set_state(phone, "awaiting_time", {"task": p.task, "who": "", "preset": p.key,
                                                       "casual_kind": "text", "language": "en"})
            self.say(phone, p.ask)
            return
        if action == "ph":  # "ph:all" / "ph:cancel" after reading a photo
            user = self.db.get_user(phone) or {}
            if user.get("state") != "photo_confirm":
                return
            if raw_id == "all":
                draft = user.get("draft") or {}
                self._set_photo_reminders(phone, draft, list(range(len(draft.get("items", [])))))
            else:
                self.db.set_state(phone, "idle")
                self.say(phone, "Okay, nothing set.")
            return
        if action == "dl":  # "dl:image:3", "dl:pdf:all" from the download question
            fmt, _, target = raw_id.partition(":")
            self._download_notes(phone, int(target) if target.isdigit() else None,
                                 "pdf" if fmt == "pdf" else "image")
            return
        if not raw_id.isdigit():
            self._deliver_awaiting(phone, voice_only=True)
            return
        reminder_id = int(raw_id)
        if action == "cancel":
            ok = self.db.cancel_reminder(phone, reminder_id)
            self.say(phone, f"🗑️ Reminder #{reminder_id} cancelled." if ok else "That reminder is no longer upcoming.")
        elif action == "done":
            self._mark_done(phone, reminder_id, tapped_message)
        elif action == "open":
            reminder = self.db.get_reminder(reminder_id)
            if reminder and reminder["phone"] == phone:
                try:
                    self.db.link_message(self._deliver(reminder), reminder_id)
                    if reminder["status"] == "awaiting_play":
                        self.db.set_reminder_status(reminder_id, "sent")
                except Exception:
                    log.exception("Could not open reminder %s", reminder_id)
                    self.say(phone, "Sorry, I couldn't load that reminder. 😕")

    def _snooze(self, phone: str, reminder_id: int, when: datetime) -> None:
        reminder = self.db.get_reminder(reminder_id)
        if not reminder or reminder["phone"] != phone or not self.db.snooze_reminder(phone, reminder_id, when):
            self.say(phone, "That reminder can't be snoozed. Reply *list* to see yours.")
            return
        hour = when.strftime("%I").lstrip("0") or "12"
        day = "" if when.date() == self.now_local().date() else f"{when:%a %d %b} "
        self.say(phone, f"😴 Snoozed · *{reminder['task']}* · {day}{hour}:{when:%M} {when:%p}")

    def _delete_everything(self, phone: str) -> None:
        self.renewals.forget(phone)     # also removes the card at Paystack
        for path in self.db.delete_user_data(phone):
            try:
                Path(path).unlink(missing_ok=True)
            except OSError:
                log.exception("Could not delete voice note %s", path)
        log.info("Deleted all data for a subscriber on request")
        self.say(phone, "🗑️ Done. All your VIVID data has been deleted. Message me any time to start again.")

    def _mark_done(self, phone: str, reminder_id: int, tapped_message: str | None = None) -> None:
        """Marks a reminder Done by putting a ✅ on the reminder bubble itself (and on every nudge
        copy of it), with no extra message, so the chat reads like a tidy archive of reminders.
        WhatsApp's API can't edit or delete sent messages, so a reaction is the neatest mark."""
        if self.db.set_outcome(phone, reminder_id, "done"):
            bubbles = self.db.messages_of(reminder_id)
            if tapped_message and tapped_message not in bubbles:
                bubbles.append(tapped_message)
            marked = 0
            for wamid in bubbles:
                try:
                    self.wa.send_reaction(phone, wamid, "✅")
                    marked += 1
                except Exception:
                    log.warning("Could not put ✅ on a message of reminder %s", reminder_id, exc_info=True)
            reminder = self.db.get_reminder(reminder_id)
            if reminder.get("card_id"):
                self.team.board.reminder_done(phone, reminder)      # moves the task and tells the team
            else:
                self._tell_setter(phone, reminder_id)
            auntie = (self.db.get_user(phone) or {}).get("personality") == "auntie"
            if not marked:
                self.say(phone, f"✅ Well done! Reminder #{reminder_id} marked as *Done*.")
            elif auntie:
                self.say(phone, AUNTIE_PRAISE[reminder_id % len(AUNTIE_PRAISE)])
        else:
            self.say(phone, "I couldn't find that reminder. Reply *list* to see yours.")

    # Step 1: casual message (What + When + Who)
    # Sticky notes: anything worth keeping that isn't a reminder request. A note that mentions a
    # future date/time also becomes a reminder automatically, and the note shows when.
    def _save_note(self, phone: str, text: str, result) -> None:
        title = (result.title or result.task or "Note").strip()[:80]
        reminder_id = due = None
        candidate = self._to_utc(result.due_local)
        if candidate and candidate > utcnow() + timedelta(seconds=30):
            due = candidate
            task = result.task or title
            try:
                reminder_text = self.ai.rewrite(text, task)
            except AIError:
                log.exception("rewrite failed for note; using the title")
                reminder_text = f"Time for: {title}."
            reminder_id = self.db.add_reminder(
                phone=phone, task=task, who=result.who or None, casual_text=text, vivid_kind="text",
                vivid_text=text, reminder_text=reminder_text, due_at=iso(due),
            )
        self._keep_note(phone, title, text, reminder_id, due)

    def _keep_note(self, phone: str, title: str, text: str, reminder_id: int | None = None, due=None) -> None:
        note_id = self.db.add_note(phone, title, text, reminder_id)
        caption = f"📌 Saved as sticky note #{note_id}."
        if due:
            caption += f"\n🔔 I'll remind you on {fmt_time(due.astimezone(self.tz))} (reminder #{reminder_id})."
        caption += (f"\nReply *notes* to see all your notes, or *download note {note_id}* to save it "
                    "to your gallery or as a PDF.")
        self._send_note(phone, self.db.get_note(phone, note_id), caption)

    def _note_times(self, note: dict) -> tuple[datetime, datetime | None]:
        reminder = self.db.get_reminder(note["reminder_id"]) if note.get("reminder_id") else None
        reminder_at = None
        if reminder and reminder["status"] != "cancelled":
            reminder_at = parse_iso(reminder["due_at"]).astimezone(self.tz)
        return parse_iso(note["created_at"]).astimezone(self.tz), reminder_at

    def _note_pictures(self, note: dict) -> list[str]:
        """Draws a note and uploads its page(s); returns the media ids."""
        saved_at, reminder_at = self._note_times(note)
        theme, owner = self._look(note["phone"])
        pages = render_sticky_note_pngs(note["title"], note["body"], saved_at, reminder_at, note["id"], theme, owner)
        return [self.wa.upload_media(png, "image/png", filename=f"note-{note['id']}-{i + 1}.png")
                for i, png in enumerate(pages)]

    def _send_note(self, phone: str, note: dict, caption: str = "", ready=None) -> None:
        """Sends a note as sticky-note picture(s), however long: one picture for most notes, a few
        numbered pages (1/3, 2/3...) for very long ones. Falls back to a text card if pictures fail.
        `ready` is a future of already-uploaded pictures (see _send_notes_fast)."""
        try:
            media_ids = ready.result() if ready else self._note_pictures(note)
            for i, media_id in enumerate(media_ids):
                self.wa.send_image(phone, media_id, caption if i == len(media_ids) - 1 else "")
        except Exception:
            log.exception("Could not send sticky-note picture %s; sending text instead", note["id"])
            saved_at, reminder_at = self._note_times(note)
            lines = [f"📌 *{note['title']}*", note["body"], "", f"🗓 Saved {when_text(saved_at)}"]
            if reminder_at:
                lines.append(f"🔔 Reminder {when_text(reminder_at)}")
            self.say(phone, "\n".join(lines) + (f"\n\n{caption}" if caption else ""))

    def _download_notes(self, phone: str, note_number: int | None, fmt: str | None) -> None:
        """Download one note (note_number) or all notes, as gallery pictures or a PDF. When the person
        didn't say which, ask with two buttons."""
        if note_number:
            note = self.db.get_note(phone, note_number)
            if not note:
                self.say(phone, "I couldn't find that note. Reply *notes* to see yours.")
                return
            notes = [note]
        else:
            notes = list(reversed(self.db.list_notes(phone, limit=500)))
            if not notes:
                self.say(phone, "You have no sticky notes yet. Send me anything you want to keep and I'll "
                                "save it as a sticky note.")
                return
        target = str(note_number) if note_number else "all"
        if fmt is None:
            what = f"sticky note #{note_number}" if note_number else f"all your sticky notes ({len(notes)})"
            self.wa.send_buttons(phone, f"⬇️ How would you like to save {what}?",
                                 [(f"dl:image:{target}", "🖼️ Save to gallery"), (f"dl:pdf:{target}", "📄 Save as PDF")])
        elif fmt == "pdf":
            self._send_notes_pdf(phone, notes)
        else:
            self._send_notes_pictures(phone, notes)

    def _send_notes_pictures(self, phone: str, notes: list[dict]) -> None:
        """Sends notes as pictures to save in the phone's gallery (photos)."""
        self._send_notes_fast(phone, notes[-20:], GALLERY_HINT)  # a sensible batch; older ones are in the PDF

    def _send_notes_fast(self, phone: str, notes: list[dict], last_caption: str = "") -> None:
        """Draws and uploads all the notes at once, then sends them in order."""
        ready = [self._work(self._note_pictures, n) for n in notes]
        for i, (note, job) in enumerate(zip(notes, ready)):
            self._send_note(phone, note, last_caption if i == len(notes) - 1 else "", ready=job)

    def notes_pdf_file(self, notes: list[dict]) -> tuple[str, bytes]:
        """(filename, PDF bytes) for one or more sticky notes."""
        pages = []
        theme, owner = self._look(notes[0]["phone"]) if notes else (None, None)
        for note in notes:
            saved_at, reminder_at = self._note_times(note)
            pages += sticky_note_pages(note["title"], note["body"], saved_at, reminder_at, note["id"], theme, owner)
        if len(notes) == 1:
            filename = f"VIVID sticky note {notes[0]['id']}.pdf"
        else:
            filename = f"VIVID sticky notes {self.now_local():%Y-%m-%d}.pdf"
        return filename, notes_pdf(pages)

    def _send_notes_pdf(self, phone: str, notes: list[dict], what: str = "") -> None:
        """Sends sticky notes as one PDF file, straight into the chat, ready to save."""
        try:
            filename, pdf = self.notes_pdf_file(notes)
            what = what or (f"Sticky note #{notes[0]['id']}" if len(notes) == 1
                            else f"All your sticky notes ({len(notes)})")
            caption = f"📄 {what}. Tap it to open; save or share it from there."
            media_id = self.wa.upload_media(pdf, "application/pdf", filename=filename)
            self.wa.send_document(phone, media_id, filename, caption)
        except Exception:
            log.exception("Could not send notes PDF")
            self.say(phone, "Sorry, I couldn't make the PDF just now. Please try again in a minute. 🙏")

    def _send_notes_list(self, phone: str) -> None:
        notes = self.db.list_notes(phone)
        if not notes:
            self.say(phone, "You have no sticky notes yet. Just send me anything you want to keep, e.g. "
                            "*Board meeting Friday 10am at head office, bring the Q4 budget*.")
            return
        total = self.db.count_notes(phone)
        lines = [f"📌 *Your sticky notes* ({total})"]
        for n in notes:
            saved = parse_iso(n["created_at"]).astimezone(self.tz)
            bell = " 🔔" if n.get("reminder_id") else ""
            lines.append(f"#{n['id']} · {n['title']} · {saved:%d %b}{bell}")
        if total > len(notes):
            lines.append(f"…and {total - len(notes)} older")
        lines.append("\nReply *note <number>* to open one, *download note <number>* to save it (gallery or PDF), "
                     "*download notes* to save them all, or *delete note <number>* to remove one.")
        self.say(phone, "\n".join(lines))

    def _send_notes_on(self, phone: str, when: DayRange, as_pdf: bool = False) -> None:
        """Notes saved on those dates, or whose reminder falls on them, brought out as sticky notes."""
        log.info("Notes requested for %s – %s%s", when.start, when.end, " as PDF" if as_pdf else "")
        notes = []
        for n in self.db.notes_with_reminders(phone):
            saved = parse_iso(n["created_at"]).astimezone(self.tz).date()
            due = parse_iso(n["reminder_due"]).astimezone(self.tz).date() if n.get("reminder_due") else None
            if saved in when or (due and due in when):
                n["_saved_then"] = saved in when
                notes.append(n)
        notes.reverse()  # oldest first, as they were written
        if not notes:
            self.say(phone, f"📌 You have no sticky notes from *{when.label}*.\n\n"
                            "Reply *notes* to see your latest ones.")
            return
        count = f"{len(notes)} note{'s' if len(notes) != 1 else ''}"
        if as_pdf:
            self._send_notes_pdf(phone, notes, f"Sticky notes from {when.label} ({count})")
            return
        if len(notes) > 6:
            lines = [f"📌 *Sticky notes from {when.label}* ({count})"]
            for n in notes:
                saved = parse_iso(n["created_at"]).astimezone(self.tz)
                tag = f"{saved:%d %b}" if n["_saved_then"] else "🔔 reminder on this day"
                lines.append(f"#{n['id']} · {n['title']} · {tag}")
            lines.append("\nReply *note <number>* to open one, or *download notes from "
                         f"{when.label.split(' (')[0]}* for all of them in one PDF.")
            self.say(phone, "\n".join(lines))
            return
        self.say(phone, f"📌 *Sticky notes from {when.label}* ({count}):")
        self._send_notes_fast(phone, notes, "Reply *download note <number>* to save one, or *notes* for your latest.")

    def _delete_note(self, phone: str, note_id: int) -> None:
        note = self.db.delete_note(phone, note_id)
        if not note:
            self.say(phone, "I couldn't find that note. Reply *notes* to see yours.")
            return
        extra = ""
        if note.get("reminder_id") and self.db.cancel_reminder(phone, note["reminder_id"]):
            extra = f" Its reminder #{note['reminder_id']} was cancelled too."
        self.say(phone, f"🗑️ Sticky note #{note_id} deleted.{extra}")

    # ------------------------------------------------------------ photo to reminders
    @staticmethod
    def _photo_media(msg: dict) -> tuple[str, str] | None:
        """(media id, mime) of a photo, or of an image / PDF sent as a file."""
        kind = msg.get("type")
        media = (msg.get(kind) or {}) if kind in ("image", "document") else {}
        mime = (media.get("mime_type") or ("image/jpeg" if kind == "image" else "")).split(";")[0]
        if kind == "image" or mime in ("application/pdf", "image/jpeg", "image/png", "image/webp", "image/gif"):
            return (media.get("id"), mime) if media.get("id") else None
        return None

    def _receive_photo(self, phone: str, msg: dict) -> None:
        media_id, mime = self._photo_media(msg)
        caption = ((msg.get(msg["type"]) or {}).get("caption") or "").strip()
        try:
            content, real_mime = self.wa.download_media(media_id)
            mime = (real_mime or mime).split(";")[0]
            plan = self.ai.read_photo(content, mime, caption, self.now_local())
        except Exception:
            log.exception("Could not read photo")
            self.say(phone, "Sorry, I couldn't read that. Try a clearer photo, straight on and in good light. 📷")
            return
        items = []
        for item in plan.items[:30]:
            remind, event = self._to_utc(item.remind_local), self._to_utc(item.event_local)
            if remind is None or event is None:
                continue
            if remind <= utcnow():
                remind = event - timedelta(minutes=15)
            if remind <= utcnow() and item.repeat == "none":
                continue
            items.append({"title": item.title, "message": item.message, "event_at": iso(event),
                          "remind_at": iso(remind), "repeat": None if item.repeat == "none" else item.repeat})
        if not items:
            self.say(phone, "📷 I couldn't find any upcoming dates or times in that. "
                            "Send a timetable, appointment card, invitation or poster.")
            return
        self.db.set_state(phone, "photo_confirm", {"items": items})
        lines = [f"📷 *Found {len(items)}*"]
        for i, it in enumerate(items, 1):
            event = parse_iso(it["event_at"]).astimezone(self.tz)
            remind = parse_iso(it["remind_at"]).astimezone(self.tz)
            again = f" · {REPEAT_LABELS[it['repeat']]}" if it.get("repeat") else ""
            lines.append(f"{i}. *{it['title']}* · {fmt_time(event)}{again}\n    🔔 {fmt_time(remind)}")
        lines.append("\nSet them all, or reply the numbers you want, e.g. *1 3*.")
        self.wa.send_buttons(phone, "\n".join(lines)[:1024], [("ph:all", "✅ Set all"), ("ph:cancel", "❌ Cancel")])

    @staticmethod
    def _photo_choice(command: str, draft: dict) -> list[int] | None:
        """Which items they want: "yes"/"all" = every one, "1 3" = those; None if it's not an answer."""
        count = len(draft.get("items", []))
        if command in {"yes", "y", "ok", "okay", "all", "set all", "set them", "yes all", "aane", "yoo"}:
            return list(range(count))
        numbers = re.findall(r"\d+", command)
        if numbers and re.fullmatch(r"[\d\s,&and]+", command):
            picked = sorted({int(n) - 1 for n in numbers if 1 <= int(n) <= count})
            return picked or None
        return None

    def _set_photo_reminders(self, phone: str, draft: dict, picked: list[int]) -> None:
        items = [draft["items"][i] for i in picked if i < len(draft.get("items", []))]
        self.db.set_state(phone, "idle")
        lines = []
        for it in items:
            rid = self.db.add_reminder(phone=phone, task=it["title"], vivid_kind="text", vivid_text=None,
                                       reminder_text=it["message"], due_at=it["remind_at"], repeat=it.get("repeat"))
            remind = parse_iso(it["remind_at"]).astimezone(self.tz)
            again = f" · {REPEAT_LABELS[it['repeat']]}" if it.get("repeat") else ""
            lines.append(f"#{rid} {it['title']} · 🔔 {fmt_time(remind)}{again}")
        if not items:
            self.say(phone, "Okay, nothing set.")
            return
        text = f"✅ *{len(items)} reminder{'s' if len(items) != 1 else ''} set*\n" + "\n".join(lines)
        first = parse_iso(items[0]["remind_at"]).astimezone(self.tz)
        calendar_id = self._calendar_media(first, items[0]["title"], "NEXT")
        if calendar_id:
            self.wa.send_image(phone, calendar_id, text[:1024])
        else:
            self.say(phone, text)

    # ------------------------------------------------------------ transcriber (Premium)
    @staticmethod
    def _audio_id(msg: dict) -> str | None:
        """Media id of a voice note, audio file or video (forwarded recordings included)."""
        kind = msg.get("type")
        if kind == "audio":
            return (msg.get("audio") or {}).get("id")
        if kind in ("document", "video"):
            media = msg.get(kind) or {}
            if (media.get("mime_type") or "").startswith(("audio/", "video/")):
                return media.get("id")
        return None

    def _describe_transcriber(self, phone: str) -> None:
        pre = self.plans[PREMIUM]
        tail = (f"Reply *premium* to upgrade ({pre.price_text} for {pre.days} days)." if self.premium_enabled
                else f"*{pre.title}*: {pre.price_text} for {pre.days} days.")
        self.say(phone, "🎙️ *Transcriber* is part of *Premium*.\n\n"
                        "Send or forward voice notes and recordings, short or long (lectures, meetings, "
                        "interviews)" + (", in *English* or *Twi*. I turn them into text, translate Twi into English, "
                                        if self.country.twi else ". I turn them into text ")
                        + f"and give you a *PDF* or *Word* document.\n\n{tail}")

    def _open_transcriber(self, phone: str, user: dict) -> None:
        if self.plan_of(user) != PREMIUM:
            self._describe_transcriber(phone)
            return
        self.db.set_state(phone, "transcribe", {})
        self.say(phone, "🎙️ *Transcriber on.*\n\n"
                        "Send or forward a voice note, audio file or video, short or long. "
                        + ("Speak English, Twi or both: I type it all out, and when I hear Twi I translate it into "
                           "English. " if self.country.twi else "I type it all out. ")
                        + "Send as many as you like.\n\n"
                        "Send *stop* when you're finished.")

    def _transcribe_recording(self, phone: str, msg: dict) -> None:
        if not (self.english_asr.enabled or self.asr.enabled):
            log.error("Transcriber used but no speech-to-text is configured (OPENAI_API_KEY / ASR_URL+ASR_KEY)")
            self.say(phone, "Sorry, the transcriber isn't available right now. Please try again later. 🙏")
            return
        self.say(phone, "⏳ Transcribing… long recordings can take a minute or two.")
        try:
            content, mime = self.wa.download_media(self._audio_id(msg))
        except Exception:
            log.exception("Could not download recording for transcription")
            self.say(phone, "Sorry, I couldn't download that recording. Please send it again. 🙏")
            return

        # 1. Hear it: the general engine first (language detected automatically), the Twi engine as backup.
        text, twi_engine_used = None, False
        if self.english_asr.enabled:
            text = self.english_asr.transcribe(content, mime, None)
        if not text and self.asr.enabled and self.country.twi:
            text, twi_engine_used = self.asr.transcribe(content, mime, "tw"), True
        if not text:
            self.say(phone, "Sorry, I couldn't make out any speech in that recording. Please try again. 🙏")
            return

        self._keep_transcript(phone, content, mime, text, twi_engine_used)

    def _keep_transcript(self, phone: str, content: bytes, mime: str, text: str, twi_engine_used: bool) -> None:
        """Saves and shows what was heard, with any Twi translated into English."""
        # 2. Is there Twi in it?
        language, title = ("tw" if twi_engine_used else "en"), ""
        try:
            found = self.ai.detect_language(text)
            language, title = found.language if self.country.twi else "en", found.title
        except AIError:
            log.exception("Language detection failed")
        log.info("Transcribed a recording (%d chars, language %s)", len(text), language)

        # 3. Mainly Twi: the Twi engine hears Twi better, so use its words when it's set up.
        if language == "tw" and not twi_engine_used and self.asr.enabled:
            text = self.asr.transcribe(content, mime, "tw") or text

        # 4. Translate any Twi into English.
        translation = None
        if language in ("tw", "mixed"):
            try:
                translation = self.ai.translate_to_english(text)
            except AIError:
                log.exception("Twi translation failed; keeping the transcript only")
        title = title or " ".join((translation or text).split()[:6]) or "Transcript"
        transcript_id = self.db.add_transcript(phone, title, language, text, translation)
        self._show_transcript(phone, transcript_id)

    def _show_transcript(self, phone: str, transcript_id: int) -> None:
        t = self.db.get_transcript(phone, transcript_id)
        if not t:
            self.say(phone, "I couldn't find that transcript. Reply *transcripts* to see yours.")
            return
        body = t["translation"] or t["text"]
        label = {"en": "English", "tw": "Twi → English", "mixed": "Twi & English → English"}.get(t["language"], "")
        if t["language"] in ("tw", "mixed") and not t["translation"]:
            label = "Twi (translation unavailable just now)"
        limit = 3400
        shown = body if len(body) <= limit else body[:limit].rsplit(" ", 1)[0] + " …\n\n_(Full text in the PDF or Word file.)_"
        self.say(phone, f"📝 *Transcript #{t['id']}: {t['title']}*\n_{label}_\n\n{shown}")
        self.wa.send_buttons(phone, f"Transcript #{t['id']}:",
                             [(f"tx:pdf:{t['id']}", "📄 PDF"), (f"tx:docx:{t['id']}", "📝 Word document"),
                              (f"tx:study:{t['id']}", "🧠 Study notes")])

    def _study_notes(self, phone: str, transcript_id: int) -> None:
        """Summary, key points, practice questions and flashcards, in the chat and in the PDF / Word file."""
        t = self.db.get_transcript(phone, transcript_id)
        if not t:
            self.say(phone, "I couldn't find that transcript. Reply *transcripts* to see yours.")
            return
        if not t.get("study"):
            self.say(phone, "⏳ Making study notes…")
            try:
                notes = self.ai.study_notes(t["translation"] or t["text"])
            except AIError:
                log.exception("Study notes failed for transcript %s", transcript_id)
                self.say(phone, "Sorry, I couldn't make study notes just now. Please try again in a minute. 🙏")
                return
            t["study"] = notes.model_dump_json()
            self.db.set_transcript_study(transcript_id, t["study"])
        study = json.loads(t["study"])
        points = "\n".join(f"• {p}" for p in study["key_points"])
        questions = "\n".join(f"{i}. {q['question']}" for i, q in enumerate(study["questions"], 1))
        text = (f"🧠 *Study notes: {t['title']}*\n\n*Summary*\n{study['summary']}\n\n*Key points*\n{points}\n\n"
                f"*Practice questions*\n{questions}\n\n"
                f"_Answers and {len(study['flashcards'])} flashcards are in the PDF and Word file._")
        self.say(phone, text[:4000])
        self.wa.send_buttons(phone, f"Study notes #{t['id']} as a file:",
                             [(f"tx:pdf:{t['id']}", "📄 PDF"), (f"tx:docx:{t['id']}", "📝 Word document")])

    def _download_transcript(self, phone: str, transcript_id: int, fmt: str | None) -> None:
        t = self.db.get_transcript(phone, transcript_id)
        if not t:
            self.say(phone, "I couldn't find that transcript. Reply *transcripts* to see yours.")
            return
        if fmt is None:
            self.wa.send_buttons(phone, f"Save transcript #{t['id']} as:",
                                 [(f"tx:pdf:{t['id']}", "📄 PDF"), (f"tx:docx:{t['id']}", "📝 Word document")])
            return
        created = parse_iso(t["created_at"]).astimezone(self.tz)
        args = (t["title"], created, t["language"], t["text"], t["translation"], t["id"],
                json.loads(t["study"]) if t.get("study") else None)
        safe_title = re.sub(r"[^\w\s-]", "", t["title"]).strip()[:40] or "Transcript"
        try:
            if fmt == "pdf":
                content, mime, ext = transcript_pdf(*args), "application/pdf", "pdf"
            else:
                content, mime, ext = transcript_docx(*args), DOCX_MIME, "docx"
            filename = f"VIVID transcript {t['id']} - {safe_title}.{ext}"
            media_id = self.wa.upload_media(content, mime, filename=filename)
            kind = "PDF" if fmt == "pdf" else "Word document"
            self.wa.send_document(phone, media_id, filename, f"📄 Transcript #{t['id']} ({kind}). "
                                                             "Tap it to open; save or share it from there.")
        except Exception:
            log.exception("Could not send transcript %s as %s", transcript_id, fmt)
            self.say(phone, "Sorry, I couldn't make that file just now. Please try again in a minute. 🙏")

    def _send_transcripts_list(self, phone: str) -> None:
        items = self.db.list_transcripts(phone)
        if not items:
            self.say(phone, "You have no transcripts yet. Send *transcribe*, then a voice note or recording.")
            return
        lines = ["🎙️ *Your transcripts*"]
        for t in items:
            when = parse_iso(t["created_at"]).astimezone(self.tz)
            flag = " · Twi→English" if t["language"] in ("tw", "mixed") else ""
            lines.append(f"#{t['id']} · {t['title']} · {when:%d %b}{flag}")
        lines.append("\nReply *transcript <number>* to read one, *download transcript <number>* for a PDF or "
                     "Word file, or *delete transcript <number>*.")
        self.say(phone, "\n".join(lines))

    def _receive_casual(self, phone: str, msg: dict) -> None:
        voice = msg["type"] == "audio"
        if voice and not (self.english_asr.enabled or (self.asr.enabled and self.country.twi)):   # VIVID has no ears: ask
            self.db.set_state(phone, "awaiting_time", {"task": "", "who": "", "casual_kind": "voice"})
            self.say(phone, "🎙️ Got it. ⏰ When? e.g. *6:30pm today*")
            return
        try:
            if voice:
                heard = self._listen(msg)
                if heard is None:
                    self.say(phone, "🎙️ I couldn't make out any words in that recording. Please record it again closer "
                                    "to the phone, or type it. 🙏")
                    return
                text, result, content, mime, twi_engine_used = heard
            else:
                text = msg["text"]["body"]
                result = self.ai.understand(text, self.now_local())
        except AIError:
            log.exception("understand failed")
            self.say(phone, "Sorry, I'm having trouble right now. Please try again in a minute. 🙏")
            return

        # "Add task buy paint for Ama by Friday", said instead of typed.
        if voice and self.team.board.handle(phone, text, " ".join(text.lower().split())):
            return

        if voice and result.intent == "chat":        # nothing clear to keep or do: say what was heard, and ask
            self.db.set_state(phone, "idle", {"heard": text, "language": result.language})
            shown = text if len(text) <= 600 else text[:600] + "…"
            self.wa.send_buttons(phone, f"🎙️ I heard: _{shown}_\n\nWhat should I do with it?",
                                 [("vn:note", "📌 Keep as a note"), ("vn:remind", "⏰ Remind me")])
            return
        if voice and result.intent == "note" and len(text) > LONG_RECORDING:   # a lecture, a meeting...
            if self.plan_of(self.db.get_user(phone) or {}) == PREMIUM:
                self._keep_transcript(phone, content, mime, text, twi_engine_used)
                return
            text = (text[:LONG_RECORDING].rsplit(" ", 1)[0]
                    + " …\n\n(This recording is longer. Full transcripts are part of Premium.)")
        if result.intent == "note":
            self._save_note(phone, text, result)
            return
        if result.intent != "reminder":
            self.say(phone, "⏰ Reminder: _Remind me to call driver Kwame on Friday 1pm_\n"
                            "📌 Note: send anything to keep\n*help* for commands")
            return

        draft = {
            "task": result.task, "who": result.who, "casual_text": text,
            "casual_kind": msg["type"], "language": result.language,
            "repeat": None if result.repeat == "none" else result.repeat, "alert": result.alert,
        }
        due = self._to_utc(result.due_local)
        if due is None:
            self.db.set_state(phone, "awaiting_time", draft)
            self.say(phone, f"⏰ When{': *' + result.task + '*' if result.task else ''}? e.g. *6:30pm today*")
            return
        self._ask_for_vivid(phone, draft, due)

    # Step 1b: the user still owes us a time
    def _receive_time(self, phone: str, msg: dict, draft: dict) -> None:
        try:
            if msg["type"] == "audio":
                heard = self._listen(msg)
                if heard is None:
                    self.say(phone, "⏰ Time not clear. Type it, e.g. *6:30pm*")
                    return
                result = heard[1]
            else:
                result = self.ai.understand(msg["text"]["body"], self.now_local())
        except AIError:
            log.exception("understand failed")
            self.say(phone, "Sorry, I'm having trouble right now. Please send the time again in a minute.")
            return
        due = self._to_utc(result.due_local)
        if due is None:
            self.say(phone, "⏰ Time not clear. e.g. *6:30pm*, *tomorrow 8am*, *Friday 14:00*")
            return
        if not draft.get("task") and result.task:
            draft["task"] = result.task
        if not draft.get("who") and result.who:
            draft["who"] = result.who
        if result.repeat != "none":
            draft["repeat"] = result.repeat
        if result.alert:
            draft["alert"] = result.alert
        if draft.get("preset"):
            if due <= utcnow() + timedelta(seconds=30):
                self.db.set_state(phone, "awaiting_time", draft)
                self.say(phone, "⏳ That time has passed. Send a future time.")
                return
            draft["details"] = heard[0] if msg["type"] == "audio" else msg["text"]["body"]
            self._save_preset(phone, draft, due)
            return
        self._ask_for_vivid(phone, draft, due)

    def _ask_for_vivid(self, phone: str, draft: dict, due) -> None:
        if due <= utcnow() + timedelta(seconds=30):
            self.db.set_state(phone, "awaiting_time", draft)
            self.say(phone, "⏳ That time has passed. Send a future time.")
            return
        draft["due_at"] = iso(due)
        self.db.set_state(phone, "awaiting_vivid", draft)
        who = f"\n👤 Who: {draft['who']}" if draft.get("who") else ""
        again = f"\n🔁 {REPEAT_LABELS[draft['repeat']]}" if draft.get("repeat") in REPEAT_LABELS else ""
        self.say(
            phone,
            f"📝 *{draft.get('task') or 'Reminder'}*\n"
            f"🕐 {fmt_time(due.astimezone(self.tz))}{who}{again}\n\n"
            "✨ *Vivid description?* Type it or send a voice note.\n"
            "_cancel_ to discard",
        )

    # Step 2: vivid description
    def _receive_vivid(self, phone: str, msg: dict, draft: dict) -> None:
        task = draft.get("task") or "your reminder"
        due = parse_iso(draft["due_at"])
        audio_path = audio_mime = None

        if msg["type"] == "audio":
            try:
                content, audio_mime = self.wa.download_media(msg["audio"]["id"])
            except Exception:
                log.exception("Could not download vivid voice note")
                self.say(phone, "I couldn't receive that voice note. 😕 Please send it again, or type the description.")
                return
            audio_path = self._save_audio(content, audio_mime)
            vivid_text = None
            if draft.get("language") == "en" and self.english_asr.enabled:
                vivid_text = self.english_asr.transcribe(content, audio_mime, None)
            if not vivid_text and self.asr.enabled and self.country.twi:
                vivid_text = self.asr.transcribe(content, audio_mime, draft.get("language", "tw"))
            vivid_kind = "voice"
        else:
            vivid_text = msg["text"]["body"]
            vivid_kind = "text"

        # Draw and upload the calendar while Claude words the reminder.
        calendar_job = self._work(self._calendar_media, due.astimezone(self.tz), task, "REMINDER")
        reminder_text = f"Time to {task}." if draft.get("language") != "tw" else f"Bere aso: {task}."
        if vivid_text:
            try:
                reminder_text = self.ai.rewrite(vivid_text, task)
            except AIError:
                log.exception("rewrite failed; using fallback text")
                if vivid_kind == "text":
                    reminder_text = vivid_text

        reminder_id = self.db.add_reminder(
            phone=phone,
            task=task,
            who=draft.get("who") or None,
            casual_text=draft.get("casual_text"),
            vivid_kind=vivid_kind,
            vivid_text=vivid_text,
            reminder_text=reminder_text,
            audio_path=audio_path,
            audio_mime=audio_mime,
            due_at=iso(due),
            repeat=draft.get("repeat"),
            alert=self.alerts.allowed(draft.get("alert"), phone, phone),
        )
        voice = "\n🎙️ Your voice note plays then" if vivid_kind == "voice" else ""
        self._confirm_set(phone, reminder_id, task, due, draft.get("repeat"), voice, calendar_job.result())

    def _confirm_set(self, phone: str, reminder_id: int, task: str, due, repeat: str | None, extra: str = "",
                     calendar_id: str | None = None) -> None:
        self.db.set_state(phone, "idle")
        when = due.astimezone(self.tz)
        again = f"\n🔁 {REPEAT_LABELS[repeat]}" if repeat in REPEAT_LABELS else ""
        if calendar_id is None:
            calendar_id = self._calendar_media(when, task, "REMINDER")
        how, choices = self.alerts.offer(reminder_id, phone)
        self.wa.send_buttons(
            phone,
            f"✅ *Reminder #{reminder_id} set*\n📝 {task}\n🕐 {fmt_time(when)}{again}{extra}{how}",
            [(f"cancel:{reminder_id}", "🗑️ Cancel"), *choices],
            image_id=calendar_id,
        )

    def _save_preset(self, phone: str, draft: dict, due) -> None:
        """A quick reminder from the ready-made list: no vivid description needed."""
        p = PRESETS_BY_KEY[draft["preset"]]
        who = draft.get("who") or ""
        task = p.task.replace("{who}", who or p.someone).strip()
        message = p.message.replace("{who}", who or p.someone)
        if p.someone != "them" and len((draft.get("details") or "").split()) > 3:
            message += f"\n📝 {draft['details'].strip()[:500]}"      # what's owed, which order, where to...
        if p.topic and (found := find_phone(draft.get("details") or "")):   # one tap to reach the customer
            message += f"\n📞 Call: +{found[0]}\n💬 WhatsApp: https://wa.me/{found[0]}"
        if p.wish:
            try:
                wish = self.ai.wish(p.wish if self.country is GHANA else f"{p.wish} (in Nigeria)", who)
            except AIError:
                wish = f"Happy {p.wish}{', ' + who if who else ''}! Wishing you many more years. 🎉"
            whose = f"{who}'s" if who else "a special"
            message = f"Today is {whose} {p.wish}! Here's a message you can send: {wish}"
        repeat = draft.get("repeat") or p.repeat
        reminder_id = self.db.add_reminder(phone=phone, task=task, who=who or None, vivid_kind="text",
                                           vivid_text=None, reminder_text=message, due_at=iso(due), repeat=repeat,
                                           topic=p.topic or None,
                                           alert=self.alerts.allowed(draft.get("alert"), phone, phone))
        self._confirm_set(phone, reminder_id, task, due, repeat)

    def _calendar_media(self, when: datetime, task: str, label: str = "") -> str | None:
        """The month calendar with the reminder's date coloured in, uploaded; None if that fails."""
        try:
            png = render_calendar(when, task, self.now_local().date(), label)
            return self.wa.upload_media(png, "image/png", filename="calendar.png")
        except Exception:
            log.warning("Could not make the calendar picture", exc_info=True)
            return None

    # ----------------------------------------------------------------- outbound
    def tick(self) -> int:
        """One scheduler pass: fire due reminders, repeat unanswered ones (nudge), send SMS
        backups for undelivered ones, and mark old ones Missed."""
        fired = self.fire_due()
        try:
            self.alerts.run()
        except Exception:
            log.exception("SMS and call alerts failed")
        self.send_nudges()
        self.send_sms_fallbacks()
        self.db.sweep_missed(utcnow() - self.missed_after)
        try:
            self.renewals.run()
        except Exception:
            log.exception("Renewals failed")
        try:
            self.send_weekly_reports()
        except Exception:
            log.exception("Weekly report cards failed")
        try:
            self.send_morning_briefs()
        except Exception:
            log.exception("Morning briefs failed")
        try:
            self.week.run()
        except Exception:
            log.exception("Morning week tables failed")
        return fired

    def fire_due(self) -> int:
        reminders = self.db.claim_due(utcnow())
        for reminder in reminders:
            with self._locks[reminder["phone"]], self._as(reminder["phone"]):
                self._fire(reminder)
        return len(reminders)

    def _send_out(self, r: dict, again: bool = False) -> tuple[str | None, str]:
        """Sends a reminder on WhatsApp; returns (message id, new status)."""
        user = self.db.get_user(r["phone"]) or {}
        last = parse_iso(user.get("last_inbound_at"))
        if last is not None and utcnow() - last < SERVICE_WINDOW:
            return self._deliver(r, again=again), "sent"
        # Outside the 24h window only an approved template may be sent.
        wamid = self.wa.send_template(
            r["phone"], self.template_name, self.template_lang, [r["reminder_text"]],
            button_payloads=[f"done:{r['id']}", f"open:{r['id']}"],   # buttons: ✅ Done, Open reminder
        )
        return wamid, ("awaiting_play" if r["vivid_kind"] == "voice" else "sent")

    def _fire(self, r: dict) -> None:
        self._book_next(r)
        if r.get("group_id"):
            try:
                self._post_in_group(r)
                return
            except Exception:
                # Never lose it: the organiser gets it privately, with a one-tap link to post it.
                log.exception("Could not post reminder %s in its group", r["id"])
                group = self.db.wa_group(r["group_id"]) or {}
                r = self.db.group_to_share(r["id"], group.get("label") or "your group")
        try:
            wamid, status = self._send_out(r)
            self.db.set_reminder_status(r["id"], status)
            self.db.link_message(wamid, r["id"])
        except Exception as exc:
            log.exception("WhatsApp reminder %s failed; falling back to SMS", r["id"])
            self.db.set_reminder_status(r["id"], "failed", str(exc)[:500])
            self._send_sms(self.db.get_reminder(r["id"]))

    def _book_next(self, r: dict) -> None:
        """Repeating reminder: book the next one as this one goes off."""
        due = parse_iso(r["due_at"]).astimezone(self.tz)
        nxt = next_occurrence(due, r.get("repeat"), after=self.now_local())
        if nxt is None:
            return
        keep = ("phone", "task", "who", "casual_text", "vivid_kind", "vivid_text", "reminder_text", "audio_path",
                "audio_mime", "repeat", "from_phone", "group_id", "share_group", "topic", "alert")
        self.db.add_reminder(**{k: r.get(k) for k in keep}, due_at=iso(nxt))

    def _deliver(self, r: dict, again: bool = False) -> str | None:
        """Sends the full reminder on WhatsApp with a Done button; returns the main message id."""
        done = [(f"done:{r['id']}", "✅ Done"), (f"snooze:10:{r['id']}", "⏰ 10 min"),
                (f"snooze:60:{r['id']}", "🕐 1 hour")]
        # The first time, the month calendar sits on top with the day coloured in; nudges stay plain.
        calendar_id = None if again else self._calendar_media(
            parse_iso(r["due_at"]).astimezone(self.tz), r["task"], f"REMINDER #{r['id']}")
        heading = "👉 *Nudge*" if again else "⏰ *Reminder*"
        if (self.db.get_user(r["phone"]) or {}).get("personality") == "auntie":
            lines = AUNTIE_NUDGES if again else AUNTIE_OPENERS
            heading = lines[(r.get("nudge_count") or 0) % len(lines)] if again else lines[r["id"] % len(lines)]
        if r["vivid_kind"] == "voice" and r["audio_path"] and Path(r["audio_path"]).exists():
            self.wa.send_text(r["phone"], f"{heading} 🎙️")
            content = Path(r["audio_path"]).read_bytes()
            media_id = self.wa.upload_media(content, r["audio_mime"] or "audio/ogg")
            wamid = self.wa.send_audio(r["phone"], media_id)
            self.wa.send_buttons(r["phone"], f"📝 {r['task']}", done, image_id=calendar_id)
            return wamid
        text = f"{heading}\n\n{r['reminder_text']}"
        if r.get("share_group"):
            text += f"\n\n📢 Tap to post it in *{r['share_group']}*:\n{self._share_link(r['task'])}"
        return self.wa.send_buttons(r["phone"], text, done, image_id=calendar_id)

    def _deliver_awaiting(self, phone: str, voice_only: bool = True) -> bool:
        pending = [r for r in self.db.awaiting_play(phone) if not voice_only or r["vivid_kind"] == "voice"]
        for r in pending:
            try:
                self.db.link_message(self._deliver(r), r["id"])
                self.db.set_reminder_status(r["id"], "sent")
            except Exception as exc:
                log.exception("Could not play reminder %s", r["id"])
                self.db.set_reminder_status(r["id"], "failed", str(exc)[:500])
        return bool(pending)

    def send_nudges(self) -> int:
        """Re-sends reminders that reached the phone but aren't Done yet: the first nudge
        `nudge_first` after the reminder, then one every `nudge_interval`."""
        count = 0
        now = utcnow()
        for r in self.db.nudge_due(now - min(self.nudge_first, self.nudge_interval), self.nudge_max):
            wait = self.nudge_first if r["nudge_count"] == 0 else self.nudge_interval
            if now - parse_iso(r["last_sent_at"]) < wait:
                continue
            with self._locks[r["phone"]], self._as(r["phone"]):
                if not self.db.claim_nudge(r["id"], r["nudge_count"]):
                    continue
                try:
                    wamid, _ = self._send_out(r, again=True)
                    self.db.link_message(wamid, r["id"])
                    count += 1
                except Exception:
                    log.exception("Could not repeat reminder %s", r["id"])
        return count

    def _sms_allowance(self, r: dict) -> int | None:
        """SMS backups for this reminder (None = no limit), from the plan of whoever set it."""
        payer = r.get("from_phone") or r["phone"]
        return self.plans[self.plan_of(self.db.get_user(payer) or {"phone": payer})].sms_backups

    def _sms_wait(self, sent: int, allowed: int | None) -> timedelta:
        """How long after the reminder time the next SMS goes out, when `sent` have gone already."""
        if allowed is None:
            return self.sms_schedule[0] + sent * self.sms_every
        if sent < len(self.sms_schedule):
            return self.sms_schedule[sent]
        return self.sms_schedule[-1] + (sent - len(self.sms_schedule) + 1) * self.sms_every

    def send_sms_fallbacks(self) -> int:
        """SMS reminders WhatsApp hasn't delivered: up to 5 on Standard (5, 15, 30, 60, 90 min); on Premium
        one every 10 minutes until WhatsApp delivers it, it's Done, or it's marked Missed."""
        now, count = utcnow(), 0
        for r in self.db.undelivered_open():
            sent = r.get("sms_count") or 0
            allowed = self._sms_allowance(r)
            if allowed is not None and sent >= allowed:
                continue
            immediate = sent == 0 and r.get("delivery") == "failed"
            if not immediate and now - parse_iso(r["fired_at"]) < self._sms_wait(sent, allowed):
                continue
            count += self._send_sms(r)
        return count

    def _send_sms(self, r: dict | None) -> bool:
        if not r or not self._sms_reaches(r["phone"]):
            return False
        sent = r.get("sms_count") or 0
        allowed = self._sms_allowance(r)
        if (allowed is not None and sent >= allowed) or not self.db.claim_sms(r["id"], sent):
            return False
        # No emoji or *bold* marks: emoji make each SMS cost more, and SMS can't show bold.
        plain = "".join(c for c in r["reminder_text"] if ord(c) < 0x2600).replace("*", "").strip()
        text = f"{BOT_NAME}: {plain}"
        if r["vivid_kind"] == "voice":
            text += " (Your voice note is waiting on WhatsApp.)"
        if sent:
            text += f" [reminder {sent + 1}{f' of {allowed}' if allowed else ''}]"
        if self.sms.send(r["phone"], text):
            log.info("SMS backup %s/%s sent for reminder %s", sent + 1, allowed or "unlimited", r["id"])
            return True
        self.db.release_sms(r["id"])  # try again on the next tick
        return False

    # ------------------------------------------------------------ subscriptions
    def plan_of(self, user: dict) -> str:
        if user.get("phone") in self.owner_numbers:
            return PREMIUM
        if user.get("plan") in self.plans and (self._own_active(user) or not self.team.boss_of(user.get("phone"))):
            return user["plan"]
        return BUSINESS if self.team.boss_of(user.get("phone")) else STANDARD

    @staticmethod
    def _own_active(user: dict) -> bool:
        """Their own subscription or trial is running (not one they share)."""
        until = parse_iso(user.get("subscribed_until"))
        return until is not None and until > utcnow()

    def is_subscribed(self, user: dict) -> bool:
        if user.get("phone") in self.owner_numbers:
            return True
        return self._own_active(user) or self.team.boss_of(user.get("phone")) is not None

    def _days_left_note(self, user: dict, plan) -> str:
        """Moving to Business: what happens to the Personal days they've already paid for."""
        old = self.plans.get(user.get("plan") or "")
        if plan.key != BUSINESS or not old or old.key == BUSINESS or not self._own_active(user):
            return ""
        return (f"\n\nThe days left on your {old.name} plan aren't lost: they're turned into {plan.name} days of the "
                "same value and added on top.")

    def extend_subscription(self, phone: str, days: int | None = None, plan: str = STANDARD) -> datetime:
        plan = plan if plan in self.plans else STANDARD
        user = self.db.get_or_create_user(phone)
        now = utcnow()
        left = max(timedelta(0), (parse_iso(user.get("subscribed_until")) or now) - now)
        added = timedelta(days=days or self.plans[plan].days)
        old = self.plans.get(user.get("plan") or "")
        # Personal and Business days are worth different money, so they're converted by price, never just added up.
        if left and old and old.key != BUSINESS and plan == BUSINESS:
            left *= old.per_day / self.plans[BUSINESS].per_day
        elif left and old and old.key == BUSINESS and plan != BUSINESS:     # e.g. a gift: the team keeps its plan
            added *= self.plans[plan].per_day / old.per_day
            plan = BUSINESS
        until = now + left + added
        self.db.set_subscribed_until(phone, until, plan)
        return until

    def on_trial(self, user: dict) -> bool:
        return (user.get("plan") == TRIAL and user.get("phone") not in self.owner_numbers
                and not self.team.boss_of(user.get("phone")))

    def _start_trial(self, phone: str, user: dict) -> bool:
        """Gives a brand-new number its free trial (once per number, ever) and welcomes them."""
        if self.trial_days <= 0 or user.get("subscribed_until") or not self.db.claim_trial(phone):
            return False
        until = utcnow() + timedelta(days=self.trial_days)
        self.db.set_subscribed_until(phone, until, TRIAL)
        name = user.get("name")
        hello = f"👋 Hi {name.split()[0]}! Welcome to *{BOT_NAME}*." if name else f"👋 Welcome to *{BOT_NAME}*!"
        self._say_welcome(
            phone,
            f"{hello} I remind you of your plans at exactly the right time, in {self.country.languages}, "
            "by text or voice note.\n\n"
            f"🎁 Your *{self.trial_days}-day free trial* has started (until {fmt_time(until.astimezone(self.tz))}). "
            "No payment needed.\n\n"
            "⏰ *Reminders:* tell me *what*, *when* and *who*, by text or voice note:\n"
            "   _Remind me to call mom at 6:30pm_\n\n"
            "📌 *Sticky notes:* send me anything you want to keep (meeting points, shopping lists, ideas) and "
            "I save it as a sticky note with the date and time. If it mentions a time, I set the reminder too. "
            "Send *notes* to see them all.\n\n"
            "Send *help* any time to see everything I can do.",
        )
        self._send_sample_note(phone)
        return True

    def _say_welcome(self, phone: str, text: str) -> None:
        """The welcome picture (Kuu saying hello) with the text beneath it; just the text if it fails."""
        try:
            media_id, uploaded = getattr(self, "_welcome_media", (None, None))
            if not media_id or utcnow() - uploaded > timedelta(days=20):  # Meta keeps uploads for 30 days
                media_id = self.wa.upload_media(WELCOME_PICTURE.read_bytes(), "image/jpeg", filename="welcome.jpg")
                self._welcome_media = (media_id, utcnow())
            if len(text) <= 1024:
                self.wa.send_image(phone, media_id, text)
                return
            self.wa.send_image(phone, media_id)
        except Exception:
            self._welcome_media = (None, None)
            log.warning("Could not send the welcome picture", exc_info=True)
        self.say(phone, text)

    def _send_sample_note(self, phone: str) -> None:
        """Shows a new user what a sticky note looks like. Skipped quietly if the picture fails."""
        now = utcnow().astimezone(self.tz)
        meeting = (now + timedelta(days=2)).replace(hour=10, minute=0, second=0, microsecond=0)
        try:
            png = render_sticky_note(
                "Board meeting",
                "Head office, 2nd floor. Bring the Q4 budget and the new staff list. Ask Ama about the projector.",
                now, meeting,
            )
            media_id = self.wa.upload_media(png, "image/png", filename="sample-sticky-note.png")
            self.wa.send_image(phone, media_id, "👆 A sample sticky note. Send me your own, e.g. "
                                                f"_Board meeting {meeting:%A} 10am at head office, bring the Q4 budget_")
        except Exception:
            log.warning("Could not send the sample sticky note", exc_info=True)

    def _premium_line(self) -> str:
        std, pre = self.plans[STANDARD], self.plans[PREMIUM]
        more = f" for {pre.days - std.days} more days" if pre.days > std.days else ""
        sms = f" + {pre.sms_text} when WhatsApp can't reach you" if self._sms_offered else ""
        heard = "English and Twi recordings" if self.country.twi else "recordings"
        return (f"Everything in {std.name}{more}{sms} + 🎙️ Transcriber ({heard} to text, PDF and Word)"
                + (f" + 📞 reminders by phone call ({pre.calls} every 30 days)" if pre.calls and self.country is GHANA else ""))

    @property
    def _sms_offered(self) -> bool:
        """SMS backup is only mentioned to people in countries it's switched on for."""
        return self.country.prefix in self.sms_countries

    def _describe_premium(self, phone: str, subscribed: bool) -> None:
        """While Premium isn't on sale: describe it, without offering to buy it."""
        std, pre = self.plans[STANDARD], self.plans[PREMIUM]
        tail = (f"You're on *{std.name}*." if subscribed
                else f"Reply *1* to subscribe to *{std.name}* ({std.price_text} for {std.days} days).")
        self.say(phone, f"✨ *{pre.title}*: {pre.price_text} for {pre.days} days\n"
                        f"{self._premium_line()}.\n\n{tail}")

    def _plan_menu(self) -> str:
        std, pre = self.plans[STANDARD], self.plans[PREMIUM]
        note = f"\n_{self.price_note}_" if self.price_note else ""
        if not self.premium_enabled:
            sms = f"   {std.sms_text} when WhatsApp can't reach you\n" if self._sms_offered else ""
            return (
                f"👤 *{BOT_NAME} Personal*\n"
                f"1️⃣ *{std.name}*: {std.price_text} for {std.days} days\n"
                f"   Reminders on WhatsApp (text or voice, {self.country.languages}), repeated until you tap Done\n"
                f"{sms}\n"
                f"✨ *{pre.name}*: {pre.price_text} for {pre.days} days\n"
                f"   {self._premium_line()}\n\n{self.team.menu_line()}"
                f"Reply *1* to subscribe to {std.name}{self.team.menu_reply()} ({self.pay_ways}).{note}"
            )
        return (
            f"👤 *{BOT_NAME} Personal*\n"
            f"1️⃣ *{std.name}*: {std.price_text} for {std.days} days\n"
            f"   Reminders on WhatsApp, repeated until you tap Done.{' ' + std.sms_text if self._sms_offered else ''}\n"
            f"2️⃣ *{pre.name}*: {pre.price_text} for {pre.days} days\n"
            f"   {self._premium_line()}\n\n{self.team.menu_line()}"
            f"Reply *1* or *2* to get your payment link{self.team.menu_reply()} ({self.pay_ways}).{note}"
        )

    def _send_subscribe(self, phone: str, first_time: bool, trial_ended: bool = False,
                        team_ended: bool = False) -> None:
        if team_ended:
            intro = (f"Your team's {BOT_NAME} Business plan has ended. Ask whoever runs it to renew, "
                     "or get your own plan.")
        elif first_time:
            intro = (f"👋 Welcome to *{BOT_NAME}*! I remind you of your plans at exactly the right time, "
                     f"in {self.country.languages}, by text or voice note.")
        elif trial_ended:
            intro = (f"🎁 Your free trial of *{PRODUCT_NAME}* has ended. I hope I helped! "
                     "Subscribe to keep your reminders coming.")
        else:
            intro = f"Your *{PRODUCT_NAME}* subscription has expired."
        heading = f"Choose a {PRODUCT_NAME} plan:" if self.premium_enabled else f"Subscribe to {PRODUCT_NAME}:"
        self.say(phone, f"{intro}\n\n{heading}\n{self._plan_menu()}")

    def _own_plan(self, user: dict) -> str:
        """The plan someone would renew: theirs, if it's on sale."""
        if user.get("plan") == BUSINESS and BUSINESS in self.plans:
            return BUSINESS
        return PREMIUM if self.premium_enabled and user.get("plan") == PREMIUM else STANDARD

    def _keeps_business(self, phone: str, user: dict, plan_key: str) -> bool:
        """Buying Personal while Business is running would cut off the team, so they switch when it ends."""
        if plan_key == BUSINESS or user.get("plan") != BUSINESS or not self._own_active(user):
            return False
        until = self.local_time(parse_iso(user["subscribed_until"]))
        self.say(phone, f"🏢 Your {BOT_NAME} Business plan is active until {until}. You can switch to {BOT_NAME} "
                        "Personal when it ends.")
        return True

    def _send_checkout(self, phone: str, plan_key: str) -> None:
        """Someone picked a plan: let them choose auto-renew or paying once."""
        user = self.db.get_user(phone) or {}
        if self._keeps_business(phone, user, plan_key):
            return
        same_plan_renews = self.renewals.is_on(user) and user.get("renew_plan") == plan_key
        if self.renewals.enabled and self.payments.enabled and not same_plan_renews:
            self.renewals.offer(phone, self.plans[plan_key], self._days_left_note(user, self.plans[plan_key]))
        else:
            self._pay_link(phone, plan_key)

    def _pay_link(self, phone: str, plan_key: str, auto: bool = False) -> None:
        plan = self.plans[plan_key]
        if self._keeps_business(phone, self.db.get_user(phone) or {}, plan_key):
            return
        auto = auto and self.renewals.enabled
        if not self.payments.enabled:
            log.error("Checkout requested but PAYSTACK_SECRET_KEY is not set on the server")
        else:
            try:
                if auto:
                    reference, url = self.payments.create_checkout(phone, plan, auto=True)
                    self.db.add_payment(reference, phone, plan.key, auto="start")
                    self.say(phone, self.renewals.checkout_text(plan, url))
                    return
                reference, url = self.payments.create_checkout(phone, plan)
                self.db.add_payment(reference, phone, plan.key)
                self.say(phone, f"💳 *{plan.title}*: {plan.price_text} for {plan.days} days.\n"
                                f"Pay here:\n{url}{self._opay_hint}\n\nI'll message you as soon as payment is confirmed.")
                return
            except Exception:
                log.exception("Could not create checkout")
        self.say(phone, f"*{plan.title}* ({plan.price_text} for {plan.days} days): payment is "
                        "temporarily unavailable. Please try again later. 🙏")

    def local_time(self, when: datetime) -> str:
        return fmt_time(when.astimezone(self.tz))

    def _in_window(self, phone: str) -> bool:
        """They wrote to VIVID in the last 24 hours, so an ordinary message may be sent."""
        last = parse_iso((self.db.get_user(phone) or {}).get("last_inbound_at"))
        return last is not None and utcnow() - last < SERVICE_WINDOW

    def notify(self, phone: str, text: str, sms: bool = False) -> bool:
        """An account message VIVID starts itself: WhatsApp if possible, the approved template outside the
        24-hour window, then SMS when `sms` is set. True if one of them was accepted."""
        last = parse_iso((self.db.get_user(phone) or {}).get("last_inbound_at"))
        try:
            if last is not None and utcnow() - last < SERVICE_WINDOW:
                self.wa.send_text(phone, text)
            else:
                self.wa.send_template(phone, self.template_name, self.template_lang, [text.replace("*", "")],
                                      button_payloads=["renew:info", "renew:info"])
            return True
        except Exception:
            log.warning("Could not send an account message on WhatsApp", exc_info=True)
        if not (sms and self._sms_reaches(phone)):
            return False
        try:
            plain = re.sub(r"[^\x20-\x7e]", "", text.replace("*", "").replace("₦", "NGN ")).strip()
            return bool(self.sms.send(phone, plain))
        except Exception:
            log.exception("Could not send an account message by SMS")
            return False

    def confirm_payment(self, reference: str, data: dict | None = None) -> bool:
        """Activates a paid plan, once per reference. `data`: Paystack's details (needed to save a card)."""
        with self._as((self.db.get_payment(reference) or {}).get("phone", "")):
            return self._confirm_payment(reference, data)

    def _confirm_payment(self, reference: str, data: dict | None) -> bool:
        result = self.db.complete_payment(reference)
        if not result:
            return False
        phone, plan_key = result
        payment = self.db.get_payment(reference) or {}
        if payment.get("gift_to"):
            self._deliver_gift(phone, payment["gift_to"], plan_key)
            return True
        until = self.extend_subscription(phone, plan=plan_key)
        plan = self.plans.get(plan_key, self.plans[STANDARD])
        self.db.set_renewal(phone, renew_ref=None, renew_tries=0, renew_tried_at=None)
        self._reward_referrer(phone)
        if payment.get("auto") == "renew":
            user = self.db.get_user(phone) or {}
            card = f" from your {user['renew_card']}" if user.get("renew_card") else ""
            self.notify(phone, f"🔁 Renewed! {plan.title} is active until {self.local_time(until)}. "
                               f"{plan.price_text} was taken{card}. To stop, send auto-renew off.", sms=True)
            return True
        renewal = ""
        if payment.get("auto") == "start":
            saved = self.renewals.save_card(phone, plan, data or {})
            renewal = "\n\n" + (self.renewals.summary(self.db.get_user(phone) or {}) if saved else
                              "🔁 This card can't be charged automatically, so auto-renew is off. "
                              "I'll remind you before your plan ends.")
        after = self.db.get_user(phone) or {}
        if self.renewals.is_on(after) and after.get("renew_plan") != plan_key:
            self.renewals.forget(phone)     # it was for their old plan: never charge for that one now
            renewal += "\n\n🔁 Auto-renew for your old plan is off, and nothing more will be taken for it."
        next_step = (self.team.first_steps() if plan.key == BUSINESS
                     else "Try it now: *Remind me to call mom at 6:30pm*")
        try:
            self.wa.send_text(
                phone,
                f"🎉 Payment received! *{plan.title}* is active until "
                f"{fmt_time(until.astimezone(self.tz))}.{renewal}\n\n{next_step}",
            )
        except Exception:
            log.exception("Could not send payment confirmation")
        return True

    # ------------------------------------------------------------------ helpers
    # ---------------------------------------------------------------- sharing
    def _first_name(self, user: dict | None, fallback: str = "A friend") -> str:
        name = ((user or {}).get("name") or "").strip()
        return name.split()[0] if name else fallback

    @staticmethod
    def _new_code(length: int = 5) -> str:
        alphabet = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"    # no 0/O, 1/I/L
        return "".join(alphabet[b % len(alphabet)] for b in uuid.uuid4().bytes[:length])

    def _remind_others(self, phone: str, user: dict, who: str, rest: str) -> bool:
        """"remind Kofi 0241234567 to pay rent Friday 6pm" / "remind choir to rehearse Saturday 4pm".
        Returns False if it isn't really about someone else (then it's handled as a normal message)."""
        from .site import whatsapp_link

        number = None
        if found := find_phone(who):
            number, start, end = found
            if self.refuse_number(phone, number):
                return True
            who = (who[:start] + who[end:]).strip()
        who, wanted = self.alerts.split(who)
        label = re.sub(r"^(?:the|my|our)\s+", "", who.strip(), flags=re.I).strip() or (number or "")
        group = None if number else self.db.group_invite(phone, label)
        # "remind Choir group to ...": one of their own WhatsApp groups, which VIVID isn't in.
        own_group = None
        if not number and not group and (m := re.match(r"^(.+?)\s+(?:whats\s?app\s+)?group$", label, re.I)):
            label = m.group(1).strip()
            group = self.db.group_invite(phone, label)
            own_group = None if group else label
        known = None if group or own_group else self.db.circle_member(phone, label, number or "")
        staff = None if group or own_group or known or number else self.team.everyone(phone, user, label)
        if staff == []:
            self.say(phone, f"👥 Nobody is in your team yet. Send e.g. *add staff {self.country.example}*.")
            return True
        if not (staff or group or own_group or known or number):
            if len(label.split()) > 3:
                return False      # e.g. "remind the whole office about..." without a number: treat normally
            self.say(phone, f"📱 What's *{label}*'s WhatsApp number? Send it like this:\n"
                            f"_remind {label} {self.country.example.split()[1]} to {rest}_\n\n"
                            f"Is it a WhatsApp group? Send: _remind {label} group to {rest}_")
            return True
        if number == phone:
            return False

        try:
            result = self.ai.understand(f"Remind me to {rest}", self.now_local())
        except AIError:
            self.say(phone, "Sorry, I couldn't read that. Try again in a moment. 🙏")
            return True
        due = self._to_utc(result.due_local) if result.due_local else None
        if due is None:
            self.say(phone, f"⏰ When? e.g. _remind {label} to {rest} on Friday 6pm_")
            return True
        if due <= utcnow():
            self.say(phone, "⏳ That time has passed. Send a future time.")
            return True
        task = result.task or rest
        wanted = wanted or result.alert
        repeat = None if result.repeat == "none" else result.repeat
        sender = self._first_name(user)
        message = f"👋 {sender} asked me to remind you: {task}."
        when = fmt_time(due.astimezone(self.tz))
        again = f" · 🔁 {REPEAT_LABELS[repeat]}" if repeat in REPEAT_LABELS else ""

        def add(member: str, status: str = "pending", code: str | None = None) -> int:
            return self.db.add_reminder(phone=member, task=task, vivid_kind="text", vivid_text=None,
                                        reminder_text=message, due_at=iso(due), repeat=repeat, from_phone=phone,
                                        status=status, invite_code=code,
                                        alert=self.alerts.allowed(wanted, member, phone))

        if own_group or (group and group.get("wa_group_id")):
            name = own_group or group["label"]
            rid = self.db.add_reminder(
                phone=phone, task=task, vivid_kind="text", vivid_text=None, due_at=iso(due), repeat=repeat,
                reminder_text=f"Time to remind *{name}*: {task}.", share_group=own_group,
                group_id=None if own_group else group["wa_group_id"])
            how = ("I'll send it to you then, with a link that posts it in the group in one tap." if own_group
                   else "I'll post it in the group.")
            self.wa.send_buttons(phone, f"✅ *{name}* group\n📝 {task}\n🕐 {when}{again}\n\n{how}",
                                 [(f"cancel:{rid}", "🗑️ Cancel")])
            return True
        if staff:
            for member in staff:
                add(member)
            self.say(phone, f"✅ *Your team*: {len(staff)} {'person' if len(staff) == 1 else 'people'}\n📝 {task}\n"
                            f"🕐 {when}{again}\n\nSend *tasks* to see who has done it.")
            return True
        if group:
            members = self.db.group_members(phone, group["label"])
            for member in members:
                add(member)
            add(phone)
            if not members:
                self.say(phone, f"✅ Set for you: *{task}* · {when}{again}\nNobody has joined *{group['label']}* "
                                f"yet. Forward this so they can join:")
                self.say(phone, self._group_invite_text(user, group))
                return True
            self.say(phone, f"✅ *{group['label']}*: {len(members)} people + you\n📝 {task}\n🕐 {when}{again}")
            return True
        if known:
            rid = add(known["member"])
            how, choices = self.alerts.offer(rid, phone)
            self.wa.send_buttons(phone, f"✅ I'll remind *{known['label']}*\n📝 {task}\n🕐 {when}{again}{how}",
                                 [(f"cancel:{rid}", "🗑️ Cancel"), *choices])
            return True
        # Someone new: they say yes once, by sending the code from a link you forward.
        code = self._new_code()
        self.db.add_invite(code, phone, "person", label, number)
        add(number, "awaiting_ok", code)
        self.say(phone, f"📨 Almost done. WhatsApp needs *{label}* to say yes once.\n"
                        "Forward the next message to them. When they tap the link and send, the reminder is on "
                        f"({when}).")
        with self._as(number):      # the message is for them: their clock
            their_time = self.local_time(due)
        self.say(phone, f"Hi {label}! I've set a reminder for you on VIVID: *{task}* ({their_time}). "
                        f"Tap to accept: {whatsapp_link(f'OK VIVID {code}')}")
        return True

    def _group_invite_text(self, user: dict, group: dict) -> str:
        from .site import whatsapp_link
        return (f"📢 Join *{group['label']}* reminders from {self._first_name(user)} on VIVID. "
                f"Tap and send: {whatsapp_link(f'JOIN VIVID {group['code']}')}")

    def _new_group(self, phone: str, user: dict, name: str) -> None:
        name = " ".join(name.split())[:30]
        group = self.db.group_invite(phone, name)
        if not group:
            code = self._new_code()
            self.db.add_invite(code, phone, "group", name)
            if self.whatsapp_groups:
                self.db.update_group(code, wa_state="creating")     # before asking: the webhook can be quick
                try:
                    request_id = self.wa.create_group(name, f"Reminders from {self._first_name(user)} on {BOT_NAME}")
                    if request_id:
                        self.db.update_group(code, request_id=request_id)
                    self.say(phone, f"👥 Creating the WhatsApp group *{name}*… I'll send you its link in a moment.")
                    return
                except Exception:
                    log.exception("Could not create a WhatsApp group; using a private list instead")
                    self.db.update_group(code, wa_state=None)
            group = self.db.get_invite(code)
        if group.get("invite_link"):
            self.say(phone, f"👥 *{name}*: {group['invite_link']}")
            return
        self.say(phone, f"👥 Group *{name}* is ready. Forward the next message to the members. Then send e.g. "
                        f"_remind {name} to come for rehearsal Saturday 4pm_")
        self.say(phone, self._group_invite_text(user, group))

    def _handle_group_event(self, event: dict) -> None:
        """Groups API webhooks: a group was created (or not), people joined or left."""
        kind = event.get("type")
        if kind == "group_create":
            group = self.db.creating_group(event.get("request_id") or "", event.get("subject") or "")
            if not group:
                return
            if event.get("errors") or not event.get("group_id") or not event.get("invite_link"):
                log.warning("WhatsApp group not created: %s", event.get("errors"))
                self.db.update_group(group["code"], wa_state=None)
                self._new_group(group["owner"], self.db.get_user(group["owner"]) or {}, group["label"])
                return
            self.db.update_group(group["code"], wa_state="ready", wa_group_id=event["group_id"],
                                 invite_link=event["invite_link"])
            self._notify(group["owner"], f"👥 *{group['label']}* is ready: {event['invite_link']}\n"
                                         "Share the link (WhatsApp allows up to 8 people). Then send e.g. "
                                         f"_remind {group['label']} to come for rehearsal Saturday 4pm_")
            return
        group = self.db.wa_group(event.get("group_id") or "")
        if not group:
            return
        if kind == "group_participants_add":
            change = len(event.get("added_participants") or [])
        elif kind == "group_participants_remove":
            change = -len(event.get("removed_participants") or [])
        else:
            return
        self.db.update_group(group["code"], wa_members=max(0, (group["wa_members"] or 0) + change))

    def _post_in_group(self, r: dict) -> None:
        """Posts a reminder in a WhatsApp group VIVID created. Groups can't have buttons, so it counts as
        Done once posted. Outside the group's 24h window WhatsApp only takes an approved template."""
        group = self.db.wa_group(r["group_id"])
        if not group:
            raise RuntimeError("the group no longer exists")
        last = parse_iso(group.get("window_at"))
        if last is not None and utcnow() - last < SERVICE_WINDOW:
            wamid = self.wa.send_group_text(r["group_id"], f"⏰ *Reminder*\n\n{r['task']}")
        elif self.group_template:
            wamid = self.wa.send_group_template(r["group_id"], self.group_template, self.template_lang, r["task"])
        else:
            raise RuntimeError("the group's 24-hour window is closed and GROUP_TEMPLATE is not set")
        self.db.set_reminder_status(r["id"], "sent")
        self.db.link_message(wamid, r["id"])
        self.db.set_outcome(r["phone"], r["id"], "done")

    @staticmethod
    def _share_link(task: str) -> str:
        """A link that opens WhatsApp's "send to" list with the reminder typed in, ready for any group."""
        text = task
        while len(link := f"https://wa.me/?text={quote(f'⏰ *Reminder:* {text}')}") > 600:
            text = text[:-10].rstrip(" …") + "…"
        return link

    def _send_groups(self, phone: str) -> None:
        groups = self.db.groups_of(phone)
        if not groups:
            self.say(phone, "👥 No groups yet. Send e.g. *new group choir*, forward the link, then "
                            "_remind choir to rehearse Saturday 4pm_.")
            return
        lines = ["👥 *Your groups*"] + [
            f"• *{g['label']}*: {g['wa_members'] if g['wa_state'] == 'ready' else g['members']} joined" for g in groups]
        lines.append("\n_remind <group> to ..._ · _delete group <name>_")
        self.say(phone, "\n".join(lines))

    def _accept_invite(self, phone: str, user: dict, code: str) -> None:
        invite = self.db.get_invite(code)
        if not invite or (invite["kind"] == "person" and invite.get("used_by") not in (None, phone)):
            self.say(phone, "That code has expired or was already used. Ask them to send a new one. 🙏")
            return
        owner = self.db.get_user(invite["owner"]) or {}
        sender = self._first_name(owner, "Your contact")
        if invite["owner"] == phone:
            self.say(phone, "That's your own link. Forward it to the other person. 🙂")
            return
        if invite["kind"] == "team":
            self.team.accept(phone, invite, owner)
            return
        if invite["kind"] == "group":
            self.db.add_to_circle(invite["owner"], phone, self._first_name(user, phone), invite["label"])
            self.say(phone, f"✅ You joined *{invite['label']}* ({sender}). Their reminders will come here.\n"
                            "_Reply *stop others* any time to stop._")
            self._notify(invite["owner"], f"👥 {self._first_name(user, 'Someone')} joined *{invite['label']}*.")
            return
        self.db.use_invite(code, phone)
        self.db.add_to_circle(invite["owner"], phone, invite["label"])
        lines = []
        for r in self.db.accept_invite_reminders(code, phone):
            due = parse_iso(r["due_at"])
            if due <= utcnow():           # accepted after the time: skip it (or move a repeat to the next one)
                self.db.cancel_reminder(phone, r["id"])
                self._book_next(r)
                continue
            lines.append(f"📝 {r['task']} · {fmt_time(due.astimezone(self.tz))}")
        listing = ("\n" + "\n".join(lines)) if lines else ""
        self.say(phone, f"✅ You're connected with *{sender}* on VIVID.{listing}\n"
                        "_Reply *stop others* any time to stop their reminders._")
        self._notify(invite["owner"], f"✅ *{invite['label']}* accepted. Their reminders are on.")

    def _notify(self, phone: str, text: str) -> None:
        """A heads-up to someone else; never lets a failure break the current reply."""
        try:
            self.wa.send_text(phone, text)
        except Exception:
            log.warning("Could not send a notification", exc_info=True)

    def _tell_setter(self, phone: str, reminder_id: int) -> None:
        r = self.db.get_reminder(reminder_id)
        if r and r.get("from_phone") and r["from_phone"] != phone:
            known = self.db.circle_member(r["from_phone"], member=phone)
            name = known["label"] if known else self._first_name(self.db.get_user(phone), "They")
            self._notify(r["from_phone"], f"✅ *{name}* did it: {r['task']}")

    # ---------------------------------------------------------- referral & gifts
    def _ref_code(self, phone: str, user: dict) -> str:
        if user.get("ref_code"):
            return user["ref_code"]
        code = self._new_code(6)
        while self.db.find_user_by_ref(code):
            code = self._new_code(6)
        self.db.set_user_field(phone, "ref_code", code)
        return code

    def _send_invite(self, phone: str, user: dict) -> None:
        from .site import whatsapp_link
        code = self._ref_code(phone, user)
        self.say(phone, f"🎁 *Free week for you:* every friend who joins with your link and subscribes gives you "
                        f"*{self.referral_days} free days*. Forward the next message:")
        self.say(phone, f"I use VIVID to remind me of everything on WhatsApp, in {self.country.languages}, even voice notes. "
                        f"Try it free: {whatsapp_link(f'Hi VIVID (invite {code})')}")

    def _note_referral(self, phone: str, user: dict, code: str) -> bool:
        """Remembers who invited a new number. True if the message was an invite greeting."""
        referrer = self.db.find_user_by_ref(code)
        if (referrer and referrer["phone"] != phone and not user.get("referred_by")
                and not self.db.paid_count(phone)):
            self.db.set_user_field(phone, "referred_by", referrer["phone"])
        return True

    def _reward_referrer(self, phone: str) -> None:
        """The first time someone they invited pays, the inviter gets free days."""
        user = self.db.get_user(phone) or {}
        referrer_phone = user.get("referred_by")
        if not referrer_phone or user.get("ref_rewarded") or self.db.paid_count(phone) != 1:
            return
        self.db.set_user_field(phone, "ref_rewarded", 1)
        referrer = self.db.get_user(referrer_phone) or {"phone": referrer_phone}
        plan = self.plan_of(referrer) if referrer.get("plan") in self.plans else STANDARD
        until = self.extend_subscription(referrer_phone, days=self.referral_days, plan=plan)
        with self._as(referrer_phone):
            their_time = self.local_time(until)
        self._notify(referrer_phone, f"🎉 {self._first_name(user, 'Your friend')} subscribed with your link! "
                                     f"You got *{self.referral_days} free days*, now active until "
                                     f"{their_time}.")

    def _start_gift(self, phone: str, who: str, plan_key: str | None) -> None:
        found = find_phone(who)
        if not found:
            self.say(phone, f"🎁 Send their WhatsApp number, e.g. *gift {self.country.example.split()[1]}*.")
            return
        recipient = found[0]
        if self.refuse_number(phone, recipient):
            return
        plan_key = PREMIUM if plan_key == "premium" and self.premium_enabled else STANDARD
        plan = self.plans[plan_key]
        if recipient == phone:
            self.say(phone, "That's your own number. 🙂 Send *renew* to extend your own subscription.")
            return
        if not self.payments.enabled:
            log.error("Gift requested but PAYSTACK_SECRET_KEY is not set on the server")
            self.say(phone, "🎁 Gifts are unavailable right now. Please try again later. 🙏")
            return
        try:
            reference, url = self.payments.create_checkout(phone, plan, gift_to=recipient)
        except Exception:
            log.exception("Could not create gift checkout")
            self.say(phone, "🎁 Gifts are unavailable right now. Please try again later. 🙏")
            return
        self.db.add_payment(reference, phone, plan.key, gift_to=recipient)
        self.say(phone, f"🎁 *Gift: {plan.title}* for 0{recipient[3:]}\n{plan.price_text} for "
                        f"{plan.days} days.\nPay here:\n{url}{self._opay_hint}")

    def _deliver_gift(self, buyer: str, recipient: str, plan_key: str) -> None:
        from .site import whatsapp_link
        until = self.extend_subscription(recipient, plan=plan_key)
        buyer_name = self._first_name(self.db.get_user(buyer), "A friend")
        plan = self.plans.get(plan_key, self.plans[STANDARD])
        with self._as(recipient):
            note = f"{buyer_name} gifted you *{plan.title}*, active until {self.local_time(until)}"
            languages = self.country.languages
        target = self.db.get_user(recipient) or {}
        last = parse_iso(target.get("last_inbound_at"))
        if last is not None and utcnow() - last < SERVICE_WINDOW:
            self._notify(recipient, f"🎁 {note}! Send *help* to see what I can do.")
        else:
            self.db.set_user_field(recipient, "gift_note", note)
        self._notify(buyer, f"🎁 Paid! 0{recipient[3:]} now has VIVID until {fmt_time(until.astimezone(self.tz))}. "
                            "Forward the next message so they know:")
        self._notify(buyer, f"🎁 I got you {PRODUCT_NAME}! It reminds you of anything on WhatsApp, in "
                            f"{languages}. Say hi to start: {whatsapp_link('Hi VIVID 🎁')}")

    def _show_gift(self, phone: str, user: dict) -> None:
        self.db.set_user_field(phone, "gift_note", None)
        self.say(phone, f"🎁 {user['gift_note']}!")
        self._send_help(phone, user.get("name"))

    # ------------------------------------------------------------ morning brief
    def _set_brief(self, phone: str, kind: str) -> None:
        if kind == "off":
            self.db.set_user_field(phone, "brief", None)
            self.say(phone, "🌅 Morning brief off.")
            return
        self.db.set_user_field(phone, "brief", kind)
        sample = line_for(self.now_local().date(), kind)
        self.say(phone, f"🌅 *Morning brief on* · every day at 6am: your reminders for the day and "
                        f"{'a Bible verse' if kind == 'bible' else 'a line to get you going'}.\n\n{sample}\n\n"
                        "_Reply *morning brief off* to stop._")

    def morning_brief_text(self, user: dict, today) -> str:
        todays = [r for r in self.db.pending_reminders(user["phone"])
                  if parse_iso(r["due_at"]).astimezone(self.tz).date() == today]
        hello = f"🌅 *Good morning, {self._first_name(user, '')}!*".replace(", !", "!")
        if todays:
            plan = "\n".join(f"• {parse_iso(r['due_at']).astimezone(self.tz):%I:%M %p}".replace(" 0", " ")
                             + f" {r['task']}" for r in todays)
            plan = f"📋 *Today*\n{plan}"
        else:
            plan = "📋 Nothing set for today yet. Send me one!"
        return f"{hello}\n\n{line_for(today, user['brief'])}\n\n{plan}"

    def send_morning_briefs(self) -> int:
        """6–9am: the brief for everyone who switched it on, once a day. Free-form messages only reach people
        who chatted in the last 24 hours; for the others it waits for a template (MORNING_TEMPLATE)."""
        return sum(self._morning_brief(user) for user in self.db.users_with_brief())

    def _morning_brief(self, user: dict) -> int:
        with self._as(user["phone"]):
            now = self.now_local()
            if not 6 <= now.hour < 9:
                return 0
            today = now.date()
            if user.get("brief_date") == today.isoformat() or not self.is_subscribed(user):
                return 0
            self.db.set_user_field(user["phone"], "brief_date", today.isoformat())
            last = parse_iso(user.get("last_inbound_at"))
            text = self.morning_brief_text(user, today)
            try:
                if last is not None and utcnow() - last < SERVICE_WINDOW:
                    self.wa.send_text(user["phone"], text)
                elif self.morning_template:
                    self.wa.send_template(user["phone"], self.morning_template, self.template_lang, [text])
                else:
                    return 0
                return 1
            except Exception:
                log.exception("Could not send a morning brief")
        return 0

    # ------------------------------------------------------------ look & feel
    def _look(self, phone: str) -> tuple[str | None, str | None]:
        """(theme key, first name) for drawing someone's sticky notes."""
        user = self.db.get_user(phone) or {}
        return user.get("theme"), user.get("name")

    def _send_themes(self, phone: str) -> None:
        unis = ", ".join(u[1] for u in UNIVERSITIES)
        home = self.country is GHANA
        self.say(phone, "🎨 *Sticky-note themes*\n"
                        "• *classic* (colourful) · *pastel* · *dark* · *kente*\n"
                        + (f"🎓 *University colours:* {unis}\n\n" if home else "\n")
                        + f"Reply e.g. *theme kente* or *theme {'knust' if home else 'pastel'}*. Your name goes on every note.")

    def _set_theme(self, phone: str, user: dict, words: str) -> None:
        key = find_theme(words)
        if not key:
            self.say(phone, f"I don't have a *{words}* theme yet. Reply *themes* to see them all.")
            return
        self.db.set_user_field(phone, "theme", key)
        now = self.now_local()
        try:
            png = render_sticky_note("Your new look", f"Every sticky note you save now comes in "
                                     f"{THEMES[key].name}.", now, None, None, key, user.get("name"))
            media_id = self.wa.upload_media(png, "image/png", filename=f"theme-{key}.png")
            self.wa.send_image(phone, media_id, f"🎨 Theme set: *{THEMES[key].name}*")
        except Exception:
            log.warning("Could not draw the theme preview", exc_info=True)
            self.say(phone, f"🎨 Theme set: *{THEMES[key].name}*")

    def _week(self, phone: str, end_local: datetime) -> Week:
        """The 7 days ending today: Done / Missed, notes saved, best day and the Done streak."""
        start_day = (end_local - timedelta(days=6)).date()
        start = datetime.combine(start_day, datetime.min.time(), tzinfo=self.tz)
        fired = [r for r in self.db.finished_since(phone, start) if r.get("outcome") in ("done", "missed")]
        done_days: dict = defaultdict(int)
        for r in fired:
            if r["outcome"] == "done":
                done_days[parse_iso(r["fired_at"]).astimezone(self.tz).date()] += 1
        streak, day = 0, end_local.date()
        if not done_days.get(day):
            day -= timedelta(days=1)       # today isn't over yet
        while done_days.get(day):
            streak += 1
            day -= timedelta(days=1)
        best = max(done_days, key=lambda d: done_days[d], default=None)
        return Week(start_day, end_local.date(), sum(1 for r in fired if r["outcome"] == "done"),
                    sum(1 for r in fired if r["outcome"] == "missed"), self.db.count_notes_since(phone, start),
                    best.strftime("%A") if best else "", streak)

    def _send_report_card(self, phone: str, user: dict, week: Week | None = None) -> None:
        week = week or self._week(phone, self.now_local())
        png = render_report_card(week, user.get("name") or "", user.get("theme"),
                                 auntie=user.get("personality") == "auntie")
        media_id = self.wa.upload_media(png, "image/png", filename="vivid-report-card.png")
        self.wa.send_image(phone, media_id, f"📊 *Your week:* {week.done} done, {week.missed} missed · "
                                            f"{week.score}%\n_Share it to your Status!_")

    def send_weekly_reports(self) -> int:
        """Sunday from 7pm: a report card for everyone who chatted in the last 24 hours (pictures can only
        go out inside WhatsApp's 24-hour window) and had reminders this week. Once per week each."""
        if utcnow().weekday() != 6 and self.now_local().weekday() != 6:
            return 0        # it's Sunday evening in Ghana and Nigeria on the same UTC day
        return sum(self._weekly_report(user) for user in self.db.users_active_since(utcnow() - SERVICE_WINDOW))

    def _weekly_report(self, user: dict) -> int:
        with self._as(user["phone"]):
            now = self.now_local()
            if now.weekday() != 6 or now.hour < 19:
                return 0
            week_key = f"{now.isocalendar().year}-W{now.isocalendar().week:02d}"
            if user.get("report_week") == week_key or not self.is_subscribed(user):
                return 0
            self.db.set_user_field(user["phone"], "report_week", week_key)
            week = self._week(user["phone"], now)
            if not week.total:
                return 0
            try:
                self._send_report_card(user["phone"], user, week)
                return 1
            except Exception:
                log.exception("Could not send a weekly report card")
        return 0

    def say(self, phone: str, text: str) -> None:
        self.wa.send_text(phone, text)

    def now_local(self) -> datetime:
        return utcnow().astimezone(self.tz)

    def _to_utc(self, due_local: str):
        if not due_local:
            return None
        try:
            naive = datetime.fromisoformat(due_local.strip())
        except ValueError:
            return None
        local = naive.replace(tzinfo=self.tz) if naive.tzinfo is None else naive
        return local.astimezone(utcnow().tzinfo)

    def _listen(self, msg: dict):
        """Hears a voice note and works out what the speaker wants. Returns (words, understanding, audio, mime,
        whether the Twi engine's words were used), or None if no words could be made out. Raises AIError."""
        try:
            content, mime = self.wa.download_media(msg["audio"]["id"])
        except Exception:
            log.exception("Could not download voice note")
            return None
        # The general engine hears English best; when it turns out to be Twi, the Twi engine listens again.
        text = self.english_asr.transcribe(content, mime, None) if self.english_asr.enabled else None
        twi_engine_used = False
        twi = self.country.twi and self.asr.enabled      # Nigerian speech never goes to the Twi engine
        if not text and twi:
            text, twi_engine_used = self.asr.transcribe(content, mime), True
        if not text:
            return None
        result = self.ai.understand(text, self.now_local(), voice=True)
        if not self.country.twi:
            result.language = "en"
        if result.language == "tw" and not twi_engine_used and twi:
            if better := self.asr.transcribe(content, mime, "tw"):
                try:
                    text, result, twi_engine_used = better, self.ai.understand(better, self.now_local(), voice=True), True
                except AIError:
                    log.exception("Could not read the Twi engine's words; keeping the first hearing")
        log.info("Heard a voice note (%d chars, %s, %s)", len(text), result.language, result.intent)
        return text, result, content, mime, twi_engine_used

    def _save_audio(self, content: bytes, mime: str) -> str:
        self.audio_dir.mkdir(parents=True, exist_ok=True)
        ext = {"audio/ogg": ".ogg", "audio/mpeg": ".mp3", "audio/mp4": ".m4a", "audio/aac": ".aac", "audio/amr": ".amr"}.get(
            mime.split(";")[0].strip(), ".ogg"
        )
        path = self.audio_dir / f"{uuid.uuid4().hex}{ext}"
        path.write_bytes(content)
        return str(path)

    def _line(self, r: dict, when_field: str = "due_at") -> str:
        icon = "🎙️" if r["vivid_kind"] == "voice" else "📝"
        who = f" ({r['who']})" if r.get("who") and r["who"].lower() not in r["task"].lower() else ""
        when = fmt_time(parse_iso(r[when_field]).astimezone(self.tz))
        again = " 🔁" if r.get("repeat") else ""
        return f"#{r['id']} {icon} {when}: {r['task']}{who}{again}"

    def _send_list(self, phone: str) -> None:
        upcoming = self.db.pending_reminders(phone)
        finished = self.db.finished_since(phone, utcnow() - timedelta(days=HISTORY_DAYS))
        done = [r for r in finished if r.get("outcome") == "done"]
        missed = [r for r in finished if r.get("outcome") == "missed"]
        waiting = [r for r in finished if not r.get("outcome")]

        if not (upcoming or done or missed or waiting):
            self.say(phone, "You have no reminders yet. Send one like *Remind me to pray at 5am*.")
            return

        def section(title: str, items: list[dict], empty: str, field: str = "due_at") -> list[str]:
            lines = [title]
            lines += [self._line(r, field) for r in items[:10]] or [f"   {empty}"]
            return lines + [""]

        lines = []
        if waiting:
            lines += section("⏳ *Due now* (tap Done or reply *done*)", waiting, "")
        lines += section("🔜 *Upcoming*", upcoming, "none")
        lines += section(f"✅ *Done* (last {HISTORY_DAYS} days)", done, "none")
        lines += section(f"❌ *Missed* (last {HISTORY_DAYS} days)", missed, "none")
        lines.append("Reply *cancel <number>* to cancel an upcoming one, or *done <number>* to mark one done.")
        self.say(phone, "\n".join(lines))

    def _send_help(self, phone: str, name: str | None) -> None:
        hello = f"Hi {name.split()[0]}! " if name else "Hi! "
        self.say(
            phone,
            f"{hello}I'm *{BOT_NAME}* ✨\n\n"
            "1️⃣ Tell me *what*, *when* and *who* (type or voice note, " + self.country.languages + "):\n"
            "   _Remind me to call driver Kwame on Friday 1pm_\n"
            "2️⃣ I'll ask for the *vivid description* with all the details.\n"
            "3️⃣ At that time I send it to you on WhatsApp, and keep nudging you until you tap *✅ Done*.\n"
            + ("   If your phone is offline, I also text you by SMS.\n" if self._sms_offered else "")
            + "🔁 *Repeats:* _every day at 8pm_, _every Monday_, _25th of every month_, _every year on 14 March_.\n"
            + ("🇬🇭 *Quick reminders:* send *ghana* for ECG top-up, rent, school fees, DStv/GOtv, susu, "
               if self.country is GHANA else
               "🇳🇬 *Quick reminders:* send *nigeria* for electricity tokens, rent, school fees, DStv/GOtv, ajo, ")
            + "hospital reviews, birthdays and more.\n"
            + f"👥 *Others:* _remind {self.country.example} to pay rent Friday 6pm_.\n"
            + "📢 *Your WhatsApp groups:* _remind Choir group to rehearse Saturday 4pm_, then post it with one tap.\n"
            + self.team.help_line(phone)
            + ("🔔 *alerts*: choose WhatsApp only, add an SMS" + (" or a phone call" if self.alerts.live else "") + ".\n"
               if self.alerts.can_sms(phone) or self.alerts.live else "")
            + "🌅 *morning brief*: your day at 6am with a Bible verse or motivation.\n"
            + "🎁 *invite* friends for free days · *gift " + self.country.example.split()[1] + "* to buy VIVID for someone.\n"
            + ("🎨 *Themes:* send *themes*: Kente, pastel, dark, or your university's colours (KNUST, UG, UCC, "
               "UHAS, ATU, UEW...).\n" if self.country is GHANA else
               "🎨 *Themes:* send *themes*: Kente, pastel or dark.\n")
            + "👵🏾 *Strict Auntie:* send *auntie on* if you need someone to chase you. 📊 *report card* for your week.\n"
            + "😴 *Snooze:* reply *10 mins*, *later*, *tonight* or *tomorrow morning* to a reminder.\n"
            + "📷 *Photos:* send a timetable, appointment card, invitation or poster and I set the reminders.\n"
            + "📌 *Sticky notes:* send me anything to keep (meeting points, lists, ideas) and I save it as a "
              "sticky note. If it mentions a date or time, I set the reminder for you too.\n"
            + "🎙️ *Transcriber* (Premium): send *transcribe*, then voice notes or recordings; "
            + ("I type them out, translate any Twi into English, " if self.country.twi else "I type them out ")
            + "and give you a PDF or Word document, plus "
              "🧠 *study notes* (summary, key points, practice questions, flashcards).\n\n"
            + "Commands: *list* (Upcoming / Done / Missed) · *notes* · *note 3* · *download note 3* · "
              "*download notes* · *notes from Monday 7 December* · *delete note 3* · *done* · "
              "*cancel 3* · *status* · *renew* · *auto-renew on* / *off* · *transcribe* · *transcripts* · "
            + ("*premium* · " if self.premium_enabled else "")
            + "*delete my data*",
        )
