"""Claude does the language work: telling reminders from sticky notes (English or Twi),
reading times, and rewriting descriptions into reporting-style reminders."""

import logging
from datetime import datetime
from typing import Literal

import anthropic
from pydantic import BaseModel, Field

log = logging.getLogger(__name__)

UNDERSTAND_SYSTEM = """You are the language engine of VIVID, a WhatsApp reminder assistant used in Ghana and Nigeria.
Users write mostly in English, often casually and with typos. In Ghana (time zone Africa/Accra) they may also write
Twi (Akan) or mix the two. In Nigeria (time zone Africa/Lagos) they may use Nigerian Pidgin ("abeg remind me make I
call my mama by 6"): understand it, write title and task in plain English, and set language to "en".

Read the user's message and extract:
- intent: one of
  "reminder": the user asks to be reminded or alerted ("remind me to…", "alert me at…", "kae me…"),
              or only states a time (they may be answering "what time?").
  "note":     the user is writing something down to keep: meeting points, a list, an idea, a phone
              number, an address, details of an upcoming event ("Board meeting Friday 10am at head
              office"). A note may mention a date or time without asking to be reminded.
  "chat":     greetings, thanks, questions about VIVID, or anything that is neither of the above.
- title: a short title for the message, 2 to 6 words, in the user's language (e.g. "Board meeting",
  "Call driver Kwame", "Shopping list"). Never empty.
- task: the action to be reminded of, short, in the user's language, without the time, keeping
  who it involves (e.g. "call mom", "call driver Kwame", "frɛ maame"). Empty string if none.
- who: the person the task involves other than the user, with any role they were given
  (e.g. "driver Kwame", "mom"). Empty string if nobody else is involved.
- due_local: the date and time the reminder should fire, as "YYYY-MM-DDTHH:MM" in the user's local
  time, resolved against the current local time you are given. If only a time is given and it has
  already passed today, use tomorrow. Understand Twi time expressions (e.g. "anɔpa" morning,
  "awia" afternoon, "anwummerɛ" evening, "anadwo" night, "ɔkyena" tomorrow, "nnɛ" today,
  "nnɔnsia" six o'clock). For a note, the date and time of the event it mentions (e.g. the
  meeting time), if it is in the future. Empty string if no time can be determined.
- repeat: how often it repeats: "daily" (every day, each morning, daily, "da biara"), "weekdays" (every
  weekday, Monday to Friday), "weekly" (every Monday, every week, weekly), "monthly" (every month, monthly,
  "on the 25th of every month"), "yearly" (every year, birthdays, anniversaries); "none" if it happens once.
  For a repeating reminder, due_local is the first time it happens.
- alert: only if the user says how VIVID itself should reach them (or the person being reminded): "call" if VIVID
  should ring the phone ("call me at 5am to pray", "wake me up with a call at 4"), "sms" if it should send an SMS
  ("text me", "by SMS"), "whatsapp" for WhatsApp only. "Call me at <time> to/about/for..." is a reminder. Something they
  must do themselves is not an alert ("remind me to call mom", "text Kofi at 6"). Otherwise an empty string.
- language: "tw" if the user mainly wrote Twi, otherwise "en".

If a date is given with no time, use 08:00. If a date (day and month) has already passed this year, use
next year."""

VOICE_HINT = """This message is the transcript of a voice recording. People often forget to say what they want
done with a recording, so work it out from what they say:
- "reminder": they ask to be reminded, or they talk about something they themselves must do at a stated
  time ("I have to pick up the kids at 3", "call the plumber tomorrow morning").
- "note": everything else worth keeping: ideas, lists, things to buy, meeting or class points, information,
  a message or story, an event, or something to do with no time mentioned. When unsure, choose "note".
- "chat": only when there is nothing to keep (a greeting, a test, a question to VIVID, a few stray words).
Speech recognition may have written Twi as if it were English, with misspelt or odd-looking words (e.g.
"mepa wo kyew", "kae me", "me pe se", "enne", "okyena"): then language is "tw", even if you can't follow
all of it."""

REWRITE_SYSTEM = """You are VIVID, a WhatsApp reminder assistant. A user has saved a detailed ("vivid")
description of something they want to be reminded about. Rewrite it as the reminder message
VIVID will send them at the moment it is due, in reporting form, addressed to the user.

Rules:
- Start with "Time to" (or the natural Twi equivalent, e.g. "Bere aso sɛ", if the description is in Twi).
- Keep every detail the user gave (who, what, why). Drop the time itself and phrases like "remind me".
- One or two sentences, plain text, no emojis, no quotation marks.

Examples:
"remind me to call mom at 6:30pm to ask her if she has taken her medication"
-> Time to call mom to ask her if she has taken her medication.
"Remind me to call driver Kwame to tell him to go and service the truck on Friday 1pm after his trip"
-> Time to call driver Kwame to ask him to go and service the truck after his trip."""


DETECT_SYSTEM = """You look at the transcript of a voice recording made in Ghana. Speech recognition may have
been run as if the speech were English, so Twi (Akan) speech can appear as misspelt or odd-looking words
(e.g. "mepa wo kyew", "me pe se", "yebe ko", "ete sen", "medaase", "enne"), sometimes mixed with English.

Return:
- language: "en" if the speaker speaks English only; "tw" if they mainly speak Twi; "mixed" if they
  speak both Twi and English (code-switching). A Twi name or greeting inside English speech is still "en".
- title: a short English title for the recording, 2 to 6 words (e.g. "Lecture on cell biology",
  "Meeting with suppliers", "Voice note about rent")."""

TRANSLATE_SYSTEM = """You translate transcripts of Twi (Akan) speech from Ghana into clear, natural English.
The speaker may switch between Twi and English. The transcript comes from speech recognition, so it may
have missing punctuation or misheard words, and Twi may be spelt as if it were English:
translate the intended meaning faithfully, keep names, numbers and places, add sensible punctuation
and paragraph breaks, and do not summarise or leave anything out. English words already in the text
stay as they are. Reply with the English translation only, no notes."""

TRANSLATE_CHUNK_CHARS = 6000


STUDY_SYSTEM = """You turn the transcript of a lecture, class, meeting or talk into study notes for a student
in Ghana. Write in clear, simple English. Use only what the transcript says; do not invent facts.

Return:
- summary: 3 to 6 sentences on what it covered.
- key_points: the 5 to 10 most important points, one short sentence each.
- questions: 5 practice questions (exam style) with short model answers.
- flashcards: 8 to 12 cards, each a short front (term or question) and back (definition or answer)."""


class QA(BaseModel):
    question: str
    answer: str


class Flashcard(BaseModel):
    front: str
    back: str


class StudyNotes(BaseModel):
    summary: str
    key_points: list[str]
    questions: list[QA]
    flashcards: list[Flashcard]


PHOTO_SYSTEM = """You are VIVID, a WhatsApp reminder assistant in Ghana and Nigeria. The user sent a photo or file: a lecture
or exam timetable, hospital appointment card, wedding or funeral invitation, event poster, bill, school
calendar, prescription, or similar. Find every dated or timed item the user would want to be reminded of.

For each item give:
- title: 2 to 6 words, e.g. "Data Structures lecture", "Eye clinic review", "Kofi & Ama's wedding".
- event_local: when it happens, "YYYY-MM-DDTHH:MM" local time, resolved against the current local time you
  are given. For a weekly timetable, use the next time that class happens. If only a date is known, use 09:00.
- remind_local: when to remind them, "YYYY-MM-DDTHH:MM": 30 minutes before a class, lecture or regular
  medicine; 1 hour before an appointment or meeting; for a wedding, funeral, exam or event that needs
  preparation, the evening before at 19:00. Never in the past.
- repeat: "weekly" for classes on a weekly timetable; "daily" for medicine taken every day; otherwise "none".
- message: the reminder VIVID will send, starting "Time to", with the place and time if known, e.g.
  "Time to go to your Data Structures lecture at LT 3 (8:00 AM)." One sentence, no emojis.
Skip anything already in the past (unless it repeats). If nothing dated is found, return no items.
Use the user's caption, if any, to know what they want (e.g. only one course, or only exams)."""


class PhotoItem(BaseModel):
    title: str
    event_local: str
    remind_local: str
    repeat: Literal["none", "daily", "weekly", "monthly", "yearly"]
    message: str


class PhotoPlan(BaseModel):
    items: list[PhotoItem]


WISH_SYSTEM = """You write a short, warm WhatsApp message (1 to 3 sentences, one or two emojis) that the user
can send on someone's birthday or anniversary. Unless the occasion says Nigeria, Ghanaian warmth is welcome (e.g. "Ayekoo", "God bless you",
"many more years"). Address the person by name if given; match the relationship (sister, mum, boss, wife).
Reply with the message only."""


class Wish(BaseModel):
    message: str


class Detection(BaseModel):
    language: Literal["en", "tw", "mixed"]
    title: str


class Understanding(BaseModel):
    intent: Literal["reminder", "note", "chat"]
    title: str = Field(description="Short title, 2 to 6 words")
    task: str = Field(description="Action to be reminded of, without the time")
    who: str = Field(description="Other person involved, e.g. 'driver Kwame', or empty")
    due_local: str = Field(description='"YYYY-MM-DDTHH:MM" local time, or empty string')
    language: str = Field(description='"en" or "tw"')
    repeat: Literal["none", "daily", "weekdays", "weekly", "monthly", "yearly"] = "none"
    alert: Literal["", "whatsapp", "sms", "call"] = ""

    @property
    def is_reminder(self) -> bool:
        return self.intent == "reminder"


TASK_SYSTEM = """You read one message that adds a task to a small team's project board in VIVID, a WhatsApp assistant in
Ghana and Nigeria. Extract:
- title: the task itself, short and clear, in the user's words, without the project, the person it's given to, the
  deadline or the checklist. Customers, places and amounts stay in the title ("deliver 3 cartons to Tema").
- project: the project it belongs to. If it matches one in the list of projects (allow typos), copy that name exactly.
  If they clearly name a project that isn't in the list ("to the Easter sale project"), give that name. A place or a
  customer is not a project. Empty string if none.
- person: who should do it. If it matches the list of people, copy that name exactly; "me" if it's the user; otherwise
  the name as written. Empty string if nobody is given the task. A customer the task is about is not the person.
- due_local: the deadline as "YYYY-MM-DDTHH:MM" local time, resolved against the current local time you are given; 08:00
  if there's a day but no time. Empty string if there's no deadline.
- urgent: true only if they say it's urgent, important, top priority or ASAP.
- checklist: the smaller steps, only if they list some. Otherwise empty.
- repeats: true if it should happen again and again ("every Monday", "daily")."""


class TaskDraft(BaseModel):
    title: str
    project: str
    person: str
    due_local: str = Field(description='"YYYY-MM-DDTHH:MM" local time, or empty string')
    urgent: bool
    checklist: list[str]
    repeats: bool


class Rewrite(BaseModel):
    message: str


class AIError(RuntimeError):
    pass


class ReminderAI:
    def __init__(self, model: str = "claude-opus-5-5", client: anthropic.Anthropic | None = None,
                 fast_model: str = "claude-haiku-5-5"):
        self.model = model            # translation, where quality matters most
        self.fast_model = fast_model  # the quick jobs the person waits on: reading messages, wording reminders
        self.client = client or anthropic.Anthropic()

    def _parse(self, system: str, user_content, schema: type[BaseModel], model: str | None = None,
               max_tokens: int = 2000):
        try:
            response = self.client.messages.parse(
                model=model or self.fast_model or self.model,
                max_tokens=max_tokens,
                system=system,
                output_config={"effort": "low"},
                messages=[{"role": "user", "content": user_content}],
                output_format=schema,
            )
        except anthropic.APIConnectionError as exc:
            raise AIError("Could not reach Claude") from exc
        except anthropic.RateLimitError as exc:
            raise AIError("Claude rate limit reached") from exc
        except anthropic.APIStatusError as exc:
            raise AIError(f"Claude API error {exc.status_code}: {exc.message}") from exc
        if response.stop_reason == "refusal" or response.parsed_output is None:
            raise AIError(f"Claude returned no usable output (stop_reason={response.stop_reason})")
        return response.parsed_output

    def understand(self, text: str, now_local: datetime, voice: bool = False) -> Understanding:
        """`voice`: the text is a transcript, whose speaker may not have said what they want."""
        content = (
            f"Current local time: {now_local.strftime('%A %Y-%m-%d %H:%M')} ({now_local.tzinfo})\n\n"
            + (f"{VOICE_HINT}\n\n" if voice else "")
            + f"User message:\n{text}"
        )
        return self._parse(UNDERSTAND_SYSTEM, content, Understanding)

    def read_task(self, text: str, now_local: datetime, projects: list[str], people: list[str]) -> TaskDraft:
        """A new task for a VIVID Business project board."""
        content = (f"Current local time: {now_local.strftime('%A %Y-%m-%d %H:%M')} ({now_local.tzinfo})\n"
                   f"Projects: {'; '.join(projects) or '(none yet)'}\nPeople: {'; '.join(people)}\n\nTask message:\n{text}")
        return self._parse(TASK_SYSTEM, content, TaskDraft)

    def rewrite(self, vivid_description: str, task: str) -> str:
        content = f"Task: {task}\nVivid description from the user:\n{vivid_description}"
        return self._parse(REWRITE_SYSTEM, content, Rewrite).message.strip()

    def detect_language(self, text: str) -> Detection:
        """Is this transcript English, Twi, or both? Also gives it a short title."""
        found = self._parse(DETECT_SYSTEM, text[:4000], Detection)
        found.title = found.title.strip()[:80]
        return found

    def read_photo(self, data: bytes, mime: str, caption: str, now_local: datetime) -> PhotoPlan:
        """Dated items in a photo (or PDF) of a timetable, appointment card, invitation, poster..."""
        import base64
        encoded = base64.standard_b64encode(data).decode()
        if mime == "application/pdf":
            block = {"type": "document", "source": {"type": "base64", "media_type": mime, "data": encoded}}
        else:
            block = {"type": "image", "source": {"type": "base64", "media_type": mime, "data": encoded}}
        note = (f"Current local time: {now_local.strftime('%A %Y-%m-%d %H:%M')} ({now_local.tzinfo})\n"
                f"Caption from the user: {caption or '(none)'}")
        return self._parse(PHOTO_SYSTEM, [block, {"type": "text", "text": note}], PhotoPlan,
                           model=self.model, max_tokens=8000)

    def wish(self, occasion: str, who: str) -> str:
        """A ready-made birthday or anniversary message for the user to send."""
        return self._parse(WISH_SYSTEM, f"Occasion: {occasion}\nFor: {who or 'someone special'}", Wish).message.strip()

    def study_notes(self, transcript: str) -> StudyNotes:
        """Summary, key points, practice questions and flashcards (main model: quality matters here)."""
        return self._parse(STUDY_SYSTEM, transcript, StudyNotes, model=self.model, max_tokens=8000)

    def translate_to_english(self, twi_text: str) -> str:
        """Translates a Twi transcript of any length, a few thousand characters at a time."""
        parts = []
        for chunk in _chunks(twi_text, TRANSLATE_CHUNK_CHARS):
            try:
                response = self.client.messages.create(
                    model=self.model,
                    max_tokens=8000,
                    system=TRANSLATE_SYSTEM,
                    output_config={"effort": "low"},
                    messages=[{"role": "user", "content": chunk}],
                )
            except anthropic.APIError as exc:
                raise AIError(f"Claude translation failed: {exc}") from exc
            text = "".join(b.text for b in response.content if b.type == "text").strip()
            if not text:
                raise AIError(f"Claude returned no translation (stop_reason={response.stop_reason})")
            parts.append(text)
        return "\n\n".join(parts)


def _chunks(text: str, size: int) -> list[str]:
    """Splits text into pieces of about `size` characters, at paragraph or sentence breaks."""
    text = text.strip()
    pieces = []
    while len(text) > size:
        cut = max(text.rfind("\n", 0, size), text.rfind(". ", 0, size), text.rfind(" ", 0, size))
        cut = cut + 1 if cut > size // 2 else size
        pieces.append(text[:cut].strip())
        text = text[cut:].strip()
    if text:
        pieces.append(text)
    return pieces
