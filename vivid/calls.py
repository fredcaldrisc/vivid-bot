"""How a reminder reaches someone: WhatsApp alone, WhatsApp and an SMS, or WhatsApp and a phone call.

The WhatsApp message always goes out: it holds the details and the Done button. Calls are part of Premium and
Business, with a number of answered calls every 30 days (a team shares its owner's). They ring at the reminder
time, and once more if nobody answers.

Arkesel voice API: POST https://sms.arkesel.com/api/v2/sms/voice/send, header api-key, a form with voice_file (MP3 or
WAV, required), recipients[], retry ("false": we retry ourselves), voice_id (optional number to call from) and
callback_url, which later gets campaign_id, recipient and status: ANSWERED, NO ANSWER, BUSY or SUBMITTED.
Arkesel only plays recordings, so Google Cloud Text-to-Speech reads the reminder aloud first.
"""

import base64
import logging
import re
from datetime import timedelta

import requests

from . import BOT_NAME
from .db import parse_iso, utcnow
from .plans import BUSINESS, PREMIUM, STANDARD

log = logging.getLogger(__name__)

NAMES = {"whatsapp": "💬 WhatsApp only", "sms": "📱 WhatsApp + SMS", "call": "📞 WhatsApp + call"}
MENU_WORDS = {"alerts", "alert", "my alerts", "alert type", "notifications", "notification", "how to remind me"}
CALLS_ON = {"calls on", "call on", "call me always", "turn on calls", "turn calls on", "calls"}
CALLS_OFF = {"calls off", "call off", "no calls", "stop calls", "stop calling me", "stop calling", "turn off calls",
             "turn calls off", "don't call me", "dont call me"}
SMS_ON = {"sms on", "sms", "turn on sms", "turn sms on"}
SMS_OFF = {"sms off", "whatsapp only", "turn off sms", "turn sms off"}
BY_RE = re.compile(r"\s+(?:by|via|with\s+an?|through)\s+(?:an?\s+)?(?:(phone\s+call|voice\s+call|call|phone)|(sms|text(?:\s+message)?))$",
                   re.I)
FRESH = timedelta(minutes=30)        # never ring about something older (e.g. after a restart)
RING_AGAIN = timedelta(minutes=3)
MAX_RINGS = 2
PERIOD = timedelta(days=30)
UNANSWERED = {"NO ANSWER", "BUSY", "FAILED"}


class ArkeselVoice:
    URL = "https://sms.arkesel.com/api/v2/sms/voice/send"

    def __init__(self, api_key: str, voice_id: str = "", callback_url: str = "", timeout: float = 30.0):
        self.api_key, self.voice_id, self.callback_url, self.timeout = api_key, voice_id, callback_url, timeout

    @property
    def enabled(self) -> bool:
        return bool(self.api_key)

    def call(self, phone: str, mp3: bytes) -> str | None:
        """Rings the phone and plays the recording. Returns the campaign id, or None if Arkesel refused."""
        form = {"recipients[]": [phone], "retry": "false"}
        if self.voice_id:
            form["voice_id"] = self.voice_id
        if self.callback_url:
            form["callback_url"] = self.callback_url
        try:
            resp = requests.post(self.URL, headers={"api-key": self.api_key}, data=form,
                                 files={"voice_file": ("reminder.mp3", mp3, "audio/mpeg")}, timeout=self.timeout)
            body = resp.json()
        except (requests.RequestException, ValueError):
            log.warning("Arkesel voice request failed", exc_info=True)
            return None
        if resp.status_code >= 400 or not isinstance(body, dict) or str(body.get("status", "")).lower() != "success":
            log.warning("Arkesel call refused (%s): %s", resp.status_code, resp.text[:300])
            return None
        data = body.get("data") if isinstance(body.get("data"), dict) else {}
        return str(data.get("campaign_id") or body.get("campaign_id") or "unknown")


class Speaker:
    """Turns the reminder into speech, word for word (Google Cloud Text-to-Speech)."""
    URL = "https://texttospeech.googleapis.com/v1/text:synthesize"

    def __init__(self, api_key: str, voice: str = "en-GB-Wavenet-A", timeout: float = 30.0):
        self.api_key, self.voice, self.timeout = api_key, voice, timeout

    @property
    def enabled(self) -> bool:
        return bool(self.api_key)

    def speak(self, text: str) -> bytes | None:
        language = "-".join(self.voice.split("-")[:2])
        # If Google ever retires the chosen voice, let it pick another one in the same language.
        for voice in ({"languageCode": language, "name": self.voice}, {"languageCode": language}):
            try:
                resp = requests.post(self.URL, headers={"x-goog-api-key": self.api_key}, timeout=self.timeout,
                                     json={"input": {"text": text}, "voice": voice, "audioConfig": {"audioEncoding": "MP3"}})
                if resp.status_code < 400:
                    return base64.b64decode(resp.json()["audioContent"]) or None
            except (requests.RequestException, ValueError, KeyError):
                log.warning("Could not get speech from Google", exc_info=True)
                return None
            log.warning("Google speech refused (%s): %s", resp.status_code, resp.text[:300])
            if resp.status_code != 400:
                return None
        return None


class Alerts:
    def __init__(self, bot, voice: ArkeselVoice | None, speaker: Speaker | None, countries: tuple = ("233",)):
        self.bot, self.db = bot, bot.db
        self.voice, self.speaker, self.countries = voice, speaker, tuple(countries)

    # ---- who can have what ----
    @property
    def live(self) -> bool:
        return bool(self.voice and self.speaker and self.voice.enabled and self.speaker.enabled)

    def wallet(self, phone: str) -> tuple[str, str]:
        """Whose calls this person uses, and the plan they come from."""
        user = self.db.get_user(phone) or {"phone": phone}
        if self.bot.team.runs(user):
            return phone, BUSINESS
        if self.bot.plan_of(user) == PREMIUM and (phone in self.bot.owner_numbers or self.bot._own_active(user)):
            return phone, PREMIUM
        boss = self.bot.team.boss_of(phone)
        return (boss["phone"], BUSINESS) if boss else (phone, STANDARD)

    def allowance(self, phone: str) -> int:
        return self.bot.plans[self.wallet(phone)[1]].calls if self.live else 0

    def left(self, phone: str) -> int:
        payer = self.wallet(phone)[0]
        return max(0, self.allowance(phone) - self.db.calls_used(payer, utcnow() - PERIOD))

    def can_call(self, person: str, payer: str) -> bool:
        """This person's phone can ring for a reminder that `payer` set."""
        return (self.live and person.startswith(self.countries) and self.allowance(payer) > 0
                and not (self.db.get_user(person) or {}).get("no_calls"))

    def can_sms(self, person: str) -> bool:
        return self.bot._sms_reaches(person)

    def allowed(self, kind: str | None, person: str, payer: str) -> str | None:
        """The way they asked for, if it's possible for them."""
        if kind == "call" and self.can_call(person, payer) or kind == "sms" and self.can_sms(person) or kind == "whatsapp":
            return kind
        return None

    def kind_of(self, r: dict) -> str:
        """Chosen for this reminder, else what the person usually wants."""
        return r.get("alert") or (self.db.get_user(r["phone"]) or {}).get("alert") or "whatsapp"

    @staticmethod
    def payer_of(r: dict) -> str:
        return (r.get("from_phone") if r.get("alert") else None) or r["phone"]

    # ---- choosing ----
    @staticmethod
    def split(who: str) -> tuple[str, str | None]:
        """"Ama by call" -> ("Ama", "call")."""
        match = BY_RE.search(who)
        return (who[:match.start()], "call" if match.group(1) else "sms") if match else (who, None)

    def offer(self, reminder_id: int, setter: str) -> tuple[str, list[tuple[str, str]]]:
        """For the message that confirms a reminder: a line on how it comes, and buttons for the other ways."""
        r = self.db.get_reminder(reminder_id)
        kind = self.allowed(self.kind_of(r), r["phone"], self.payer_of(r)) or "whatsapp"
        whom = "you" if r["phone"] == setter else "them"
        line = {"call": f"\n📞 I'll call {whom} too", "sms": f"\n📱 I'll text {whom} too"}.get(kind, "")
        buttons = []
        if kind != "call" and self.can_call(r["phone"], setter):
            buttons.append((f"al:call:{reminder_id}", f"📞 Call {'me' if whom == 'you' else 'them'} too"))
        if kind != "sms" and self.can_sms(r["phone"]):
            buttons.append((f"al:sms:{reminder_id}", "📱 SMS too"))
        if kind != "whatsapp" and len(buttons) < 2:
            buttons.append((f"al:whatsapp:{reminder_id}", "💬 WhatsApp only"))
        return line, buttons

    def button(self, phone: str, raw: str) -> None:
        kind, _, target = raw.partition(":")
        if kind not in NAMES:
            return
        if not target.isdigit():
            self.set_usual(phone, kind)
            return
        r = self.db.get_reminder(int(target))
        if not r or phone not in (r["phone"], r.get("from_phone")) or r["status"] not in ("pending", "awaiting_ok"):
            self.bot.say(phone, "That reminder is no longer upcoming.")
            return
        if not self.allowed(kind, r["phone"], phone):
            self._explain(phone, kind)
            return
        self.db.set_alert(r["id"], kind)
        whom = "you" if r["phone"] == phone else "them"
        left = self.left(phone)
        self.bot.say(phone, {
            "call": f"📞 I'll call {whom} at that time, and send the WhatsApp message too.\n_{left} of {self.allowance(phone)} calls left._",
            "sms": f"📱 I'll text {whom} at that time, and send the WhatsApp message too.",
            "whatsapp": f"💬 WhatsApp message only. No call or text, unless WhatsApp can't reach {whom}."}[kind])

    def handle(self, phone: str, command: str) -> bool:
        command = command.rstrip(".!")
        if command in CALLS_OFF:
            if not self.live:
                return False
            self.db.set_user_field(phone, "no_calls", 1)
            if (self.db.get_user(phone) or {}).get("alert") == "call":
                self.db.set_user_field(phone, "alert", None)
            self.bot.say(phone, f"🔕 {BOT_NAME} won't call you, not even for reminders other people set. They still come on "
                                "WhatsApp. Send *calls on* to change that.")
        elif command in CALLS_ON:
            if not self.live:
                return False
            self.db.set_user_field(phone, "no_calls", None)
            self.set_usual(phone, "call")
        elif command in SMS_ON and self.can_sms(phone):
            self.set_usual(phone, "sms")
        elif command in SMS_OFF:
            self.set_usual(phone, "whatsapp")
        elif command in MENU_WORDS and (self.can_sms(phone) or self.live):
            now = self.allowed((self.db.get_user(phone) or {}).get("alert"), phone, phone) or "whatsapp"
            buttons = [("al:whatsapp", "💬 WhatsApp only")] + ([("al:sms", "📱 Add SMS")] if self.can_sms(phone) else [])
            buttons += [("al:call", "📞 Add a call")] if self.live and phone.startswith(self.countries) else []
            self.bot.wa.send_buttons(phone, "🔔 *How should I remind you?*\nThe WhatsApp message always comes. I can also text "
                                            f"you or ring your phone.\n\nNow: *{NAMES[now]}*\n_You can still choose for each reminder._",
                                     buttons)
        else:
            return False
        return True

    def set_usual(self, phone: str, kind: str) -> None:
        if not self.allowed(kind, phone, phone):
            self._explain(phone, kind)
            return
        self.db.set_user_field(phone, "alert", None if kind == "whatsapp" else kind)
        self.bot.say(phone, {
            "call": f"📞 *Calls are on.* I'll ring your phone for every reminder, and send it on WhatsApp too.\n"
                    f"_{self.left(phone)} of {self.allowance(phone)} calls left. Only answered calls count. Send *calls off* to stop._",
            "sms": "📱 *SMS is on.* Every reminder comes by SMS and on WhatsApp.\n_Send *sms off* to stop._",
            "whatsapp": "💬 Your reminders come on WhatsApp only. Send *alerts* to change it."}[kind])

    def _explain(self, phone: str, kind: str) -> None:
        if kind == "sms":
            text = "📱 SMS isn't available for this number."
        elif not self.live or not phone.startswith(self.countries):
            text = "📞 Calls aren't available for this number."
        elif (self.db.get_user(phone) or {}).get("no_calls"):
            text = "📞 You switched calls off. Send *calls on* to have them back."
        elif not self.allowance(phone):
            where = f"{BOT_NAME} Personal Premium"
            if BUSINESS in self.bot.plans:
                where = f"{BOT_NAME} Business and {where}. Send *business* to see it"
            text = f"📞 Calls are part of {where}."
        else:
            text = "📞 Calls aren't available for that person."
        self.bot.say(phone, text)

    # ---- sending ----
    def run(self) -> int:
        """One scheduler pass: the SMS and calls people chose, for reminders that have just gone off."""
        now, calls, count = utcnow(), [], 0
        for r in self.db.just_fired(now - FRESH):
            kind = self.kind_of(r)
            with self.bot._as(r["phone"]):
                if kind == "sms" and not r["sms_count"]:
                    count += bool(self.bot._send_sms(r))
                elif kind == "call" and self._ring_now(r, now):
                    calls.append(r)
        return count + sum(1 for ok in self.bot._pool.map(self._ring, calls) if ok)

    def _ring_now(self, r: dict, now) -> bool:
        """It's this reminder's turn to ring; claims it, so it rings once even if two passes overlap."""
        rung = r["call_count"]
        payer = self.payer_of(r)
        if rung >= MAX_RINGS or not self.can_call(r["phone"], payer):
            return False
        if rung:
            last = self.db.last_call(r["id"])
            if not last or last["status"] not in UNANSWERED or now - parse_iso(last["created_at"]) < RING_AGAIN:
                return False
        if self.left(payer) <= 0:
            if self.db.claim_call(r["id"], rung, MAX_RINGS) and self.bot._in_window(payer):
                self.bot._notify(payer, f"📞 All {self.allowance(payer)} calls of these 30 days are used, so *{r['task']}* came on "
                                        "WhatsApp only.")
            return False
        return self.db.claim_call(r["id"], rung, rung + 1)

    def _ring(self, r: dict) -> bool:
        campaign = None
        try:
            mp3 = self.speaker.speak(self.words(r))
            campaign = self.voice.call(r["phone"], mp3) if mp3 else None
        except Exception:
            log.exception("Could not call about reminder %s", r["id"])
        self.db.add_call(r["id"], self.wallet(self.payer_of(r))[0], campaign, "SUBMITTED" if campaign else "FAILED")
        return campaign is not None

    @staticmethod
    def words(r: dict) -> str:
        from .kuu import is_twi

        lines = [l for l in r["reminder_text"].split("\n") if "http" not in l and "+233" not in l and "+234" not in l]
        plain = "".join(c for c in " ".join(lines) if ord(c) < 0x2000 or c in "‘’“”").replace("*", "").replace("_", "").strip()[:400]
        if not plain or is_twi(plain):          # the voice only speaks English well
            return (f"Hello. This is {BOT_NAME}. You have a reminder now. Please open WhatsApp to read it. "
                    "Again, you have a reminder on WhatsApp. Goodbye.")
        plain = plain if plain[-1] in ".!?" else plain + "."
        return (f"Hello. This is {BOT_NAME}, with your reminder. {plain} Once more: {plain} "
                "When you've done it, tap Done on WhatsApp. Goodbye.")

    def report(self, campaign: str, status: str) -> None:
        """Arkesel tells us how a call went."""
        status = " ".join(status.upper().replace("_", " ").split())
        if campaign and campaign != "unknown" and status in {"ANSWERED", "NO ANSWER", "BUSY"}:
            self.db.set_call_status(campaign, status)
