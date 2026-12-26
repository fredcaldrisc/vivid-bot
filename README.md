# VIVID

A WhatsApp-only AI reminder bot. Subscribers buy **Vivid Reminders**; in chat, the bot is just **VIVID**.

## How it works

1. A subscriber sends **what + when + who** by text or voice note, in English or Twi: *"Remind me to call driver Kwame on Friday 1pm"*.
2. VIVID confirms (What / When / Who) and asks for the **vivid description**.
3. The subscriber sends it: *"…to tell him to go and service the truck after his trip"*.
4. At Friday 1 pm VIVID sends, **on WhatsApp first**:
   - **Typed description:** the reminder in reporting form, *"Time to call driver Kwame to ask him to go and service the truck after his trip."*
   - **Voice note:** the subscriber's own recording, played back.

   Both come with a **✅ Done** button.
5. **SMS fallback:** if WhatsApp hasn't reached the phone within 5 minutes (phone off or no data), or the send fails, VIVID sends the reminder by SMS through Arkesel. Standard (and the trial): up to 5 per reminder, at 5, 15, 30, 60 and 90 minutes. Premium: no limit, one every `SMS_EVERY_MINUTES` (10) until WhatsApp delivers it, it's Done, or it's marked Missed (2 hours). For a reminder set for someone else, the plan of the person who set it counts.
6. **Nudges:** if a delivered reminder isn't marked Done, VIVID nudges 10 minutes later, then every 5 minutes (up to 6 nudges). Change with `NUDGE_FIRST_MINUTES`, `NUDGE_INTERVAL_MINUTES`, `NUDGE_MAX_REPEATS`.
7. **Done / Missed / Upcoming:** tapping Done (or replying `done`) marks it Done. A reminder not marked Done within 2 hours becomes Missed. `list` shows all three.

Reminders always go to the subscriber. "Who" is the person the task involves, and it appears in the reminder text.

Other commands: `list`, `done`, `done 3`, `cancel 3`, `status`, `help`, and `cancel` while a reminder is half-made.
Sticky notes: `notes`, `note 3`, `download note 3` (PDF file), `download notes` (all notes in one PDF), `delete note 3`, and **notes by date**: `notes from Monday 7 December`, `notes 7/12`, `notes yesterday` (or `nnɛra`), `notes from last Friday`, `notes this week`, `notes from December`. That brings out every note saved on those dates, plus notes whose reminder falls on them; `download notes from 7 December` sends them as one PDF (see `vivid/dates.py`). Long notes are drawn in full: the picture grows taller, and very long notes continue on numbered pages (1/3, 2/3…).
**Remind someone else:** `remind Kofi 0241234567 to pay rent Friday 6pm`. WhatsApp only lets VIVID message people who agreed, so the first time VIVID gives the sender a message to forward with a link (`OK VIVID ABCDE`); when Kofi sends it, he's connected (`circle` table) and the waiting reminders (`status = awaiting_ok`) switch on. After that `remind Kofi to ...` works by name. Kofi doesn't need a subscription. The sender hears when he taps Done and can cancel; Kofi can send `stop others` any time.
**Group reminders**, three ways:
- **Any WhatsApp group you're already in, any size:** `remind Choir group to rehearse Saturday 4pm`. WhatsApp doesn't let a business number join groups people made, so at the due time VIVID sends the organiser the reminder with a `wa.me/?text=` link: one tap, pick the group, send.
- **A private list:** `new group choir` gives a join link (`JOIN VIVID ABCDE`); `remind choir to ...` reminds each member in their own chat, plus you.
- **A real WhatsApp group that VIVID posts in by itself** (Meta's Groups API): set `WHATSAPP_GROUPS=true`, and `new group choir` creates the group and sends you its link. Meta only allows this for numbers with an **Official Business Account** (business verification, 30 days on the platform, two-step verification, approved display name; apply in WhatsApp Manager), with **at most 8 people**, and no buttons. Also subscribe the webhook to `group_lifecycle_update`, `group_participants_update`, `group_settings_update` and `group_status_update`, and set `GROUP_TEMPLATE` to an approved template (one body parameter) for posting when nobody in the group has written for 24 hours. If a post fails, the organiser gets it with the one-tap link. VIVID never replies to chatter in a group.

`groups` lists them; `delete group choir`.
**Business week table** (`vivid/week.py`): `week`, `last week`, `next week` send a picture of seven days and a button to a private, read-only page (`/w/<secret>`; needs `PUBLIC_BASE_URL`). Links last 30 days after they were last sent; `new page link` replaces one. Questions such as "what happened with the audit?" open the matching board. The picture also goes out at 6-9am (`week off` / `week on`); outside the 24-hour window it needs `WEEK_TEMPLATE`, an approved template with one body parameter and one quick-reply button.
**Morning brief:** `morning brief` (buttons), `morning brief bible`, `morning brief motivation`, `morning brief off`. Sent from 6am: today's reminders plus a King James Version verse (public domain) or a motivational line (`vivid/brief.py`). Free-form messages only reach people who chatted in the last 24 hours; set `MORNING_TEMPLATE` to an approved template with one body parameter to reach everyone else.
**Invite a friend:** `invite` gives a link (`Hi VIVID (invite ABC123)`); when that friend first pays, the inviter gets `REFERRAL_DAYS` (7) free days.
**Gifts:** `gift 0241234567` (or `gift premium ...`) opens a Paystack checkout for the buyer (`payments.gift_to`); when paid, the friend's subscription is extended and the buyer gets a message to forward. The friend is told when they next message VIVID.
**Themes:** `themes` lists them; `theme kente`, `theme dark`, `theme knust`, `theme winneba`, `theme legon`... Classic, Pastel, Dark, Kente and the colours of 26 public universities and technical universities (`vivid/themes.py`; `checked=True` marks colours confirmed from public sources, the others are from each crest and should be checked against the university's brand guide). The person's first name goes on every note ("AMA'S NOTE #3"). Stored in `users.theme`.
**Strict Auntie mode:** `auntie on` / `auntie off` (`users.personality`). Reminders and nudges come from Auntie ("Ei! You haven't done it yet?"), with an "Ayekoo!" when it's done.
**Weekly report card:** `report card` any time, and automatically on Sunday from 7pm (only to people who chatted in the last 24 hours, since pictures can't go out on a template): done / missed, %, grade, notes saved, best day, streak; a 1080×1350 picture made for WhatsApp Status (`vivid/reportcard.py`).
**Repeating reminders:** say it naturally: "every day at 8pm", "every weekday 6am", "every Monday", "25th of every month", "every year on 14 March". Claude returns `repeat` (daily / weekdays / weekly / monthly / yearly); when one goes off the next is booked, and `cancel <n>` on the upcoming one stops the series. Shown with 🔁 in `list`.
**Ghana quick reminders:** send `ghana` (or `bills`, `ideas`) for a WhatsApp list: ECG prepaid top-up, rent, school fees, DStv / GOtv, susu, hospital review, medicine, water bill, birthday, anniversary (`vivid/presets.py`). Pick one, say when, done: no vivid description step, and each has a sensible repeat. Birthdays and anniversaries come with a ready-made message to send (Claude writes it when the reminder is set).
**Snooze:** reply to a reminder with `10 mins`, `snooze 30`, `1 hour`, `later`, `tonight`, `tomorrow morning`, `tomorrow 8am` (Twi: `akyiri yi`, `ɔkyena anɔpa`), or tap **⏰ 10 min** / **🕐 1 hour** on the reminder (`vivid/snooze.py`).
**Photo to reminders:** send a photo (or PDF) of a timetable, exam schedule, appointment card, invitation or poster. Claude reads it and lists every upcoming item with when VIVID will remind (30 min before a class, 1 hour before an appointment, the evening before a wedding or exam); **✅ Set all** or reply the numbers. Weekly classes repeat every week (`repeat` column, `vivid/repeat.py`: when a repeating reminder goes off, the next one is booked).
**Study notes:** every transcript has a **🧠 Study notes** button (or `study notes transcript 3`): summary, key points, practice questions with answers and flashcards, shown in the chat and added to the PDF / Word file.
**Transcriber (Premium):** send `transcribe`, then send or forward voice notes, audio files or videos, short or long, in English, Twi or both. Nobody picks a language: each recording is transcribed with OpenAI (language detected automatically), Claude checks whether it contains Twi, and if it does the recording is translated into English (mainly-Twi recordings are re-heard by the Khaya Twi engine first, when it's set up). The original is kept alongside the translation. Each transcript comes with **📄 PDF** and **📝 Word document** buttons. `stop` closes the transcriber. Other commands: `transcripts`, `transcript 3`, `download transcript 3` (or `... as pdf` / `... as word`), `delete transcript 3`. Standard and trial users are told it's part of Premium.
**Free trial:** every new number gets `TRIAL_DAYS` (default 7) free days of Standard on its first message, with no payment. It's one trial per number, even after `delete my data`; only a hashed code of the number is kept for this. During the trial, `status` shows the end date and *1* subscribes early (the remaining trial days are added on top). When it ends, VIVID says so and offers the plans.

People whose trial or subscription has ended get a payment link instead.

**Going live on the Telecel number:** see [GO_LIVE.md](GO_LIVE.md).

## Code map

| File | Job |
|---|---|
| `app.py` | Flask routes: Meta webhook, Paystack webhook, admin API, scheduler start-up |
| `vivid/bot.py` | Conversation flow, sending reminders, subscriptions |
| `vivid/ai.py` | Claude: reads casual English/Twi messages, rewrites descriptions as "Time to …" |
| `vivid/speech.py` | Speech-to-text: GhanaNLP Khaya (Twi) and OpenAI (English transcriber) |
| `vivid/documents.py` | Transcripts as PDF and Word (.docx) files |
| `vivid/whatsapp.py` | WhatsApp Cloud API client (text, audio, templates, media) |
| `vivid/payments.py` | Paystack checkout and webhook signatures |
| `vivid/sms.py` | Arkesel SMS fallback |
| `vivid/db.py` | SQLite storage |
| `vivid/scheduler.py` | Background loop that checks for due reminders every 20 s |

## Setup

### 1. WhatsApp (Meta)
1. Create a Meta app with the WhatsApp product at developers.facebook.com and add a business phone number.
2. In WhatsApp Manager, set the profile **display name to "VIVID"** and upload the logo as the profile photo. Meta reviews display names.
3. Create a **permanent System User token** with `whatsapp_business_messaging` permission, and copy the Phone Number ID.
4. **Create the reminder template.** WhatsApp only lets a business send free-form messages within 24 hours of the user's last message. Reminders set for later than that must go out as a pre-approved template. Create a *Utility* template named `vivid_reminder`:
   - Body: `⏰ VIVID reminder: {{1}}`
   - Quick-reply buttons, **in this order**: `✅ Done`, then `Open reminder`

   Tapping **✅ Done** marks it done straight away. **Open reminder** opens the full reminder and plays the voice note if there is one (templates can't carry audio).

   When a reminder is marked Done, VIVID puts a ✅ reaction on the reminder bubble (and on every nudge copy) instead of sending another message. WhatsApp's API can't edit or delete sent messages, so this keeps the chat as tidy as possible.
5. Subscribe the webhook to the **`messages`** field. That one subscription also carries the delivered/read statuses the SMS fallback relies on.

### 2. Claude
Get an API key at console.anthropic.com and set `ANTHROPIC_API_KEY`. Speed: the quick jobs people wait on (reading each message, wording reminders, spotting Twi) use `ANTHROPIC_FAST_MODEL` (default `claude-haiku-5-5`, low effort); Twi translation uses `ANTHROPIC_MODEL` (default `claude-opus-5-5`). VIVID also shows WhatsApp's "typing…" the moment a message arrives, and draws and uploads pictures in parallel.

### 3. Voice notes in Twi (optional, recommended)
Claude can't listen to audio, so voice notes are transcribed only to find the task and the time. The recording itself is what gets replayed. Register at the GhanaNLP developer portal for the **Khaya ASR** API, then set `ASR_URL` and `ASR_KEY`.
> ⚠️ The endpoint format in `.env.example` and the response parsing in `vivid/speech.py` haven't been checked against a live key. Confirm the URL and the accepted audio formats (WhatsApp voice notes are OGG/Opus) in the portal.

A voice note sent without any instruction is listened to (OpenAI first; Khaya listens again when it's Twi) and Claude decides: a reminder, a sticky note, or, if it can't tell, VIVID shows what it heard and asks with two buttons. Recordings over about 3 minutes become a full transcript on Premium; on Standard the first part is saved as a note.

Without any speech engine (`OPENAI_API_KEY` or `ASR_URL` + `ASR_KEY`), voice notes still work: VIVID asks the user to type the time and still plays the vivid voice note back.

### 3b. English transcriber (Premium)
Create an OpenAI API key and set `OPENAI_API_KEY` (model: `OPENAI_TRANSCRIBE_MODEL`, default `gpt-transcribe`, about $0.0045 a minute; files up to 25 MB). If a recording is rejected, or the model named there has been retired, VIVID tries `gpt-transcribe` and then `whisper-1`. OpenAI retires `whisper-1` and all the `gpt-4o` transcription models on 26 February 2027, so don't set `OPENAI_TRANSCRIBE_MODEL` to one of those. With only the OpenAI key, Twi is still detected and translated from OpenAI's transcript; adding the Khaya keys gives better Twi transcripts. With only the Khaya keys, every recording is treated as Twi. With neither, the transcriber says it isn't available right now.

### 4. Subscriptions (Paystack)
1. Create a Paystack account (Ghana: cards and mobile money). Use the test secret key first.
2. Set the webhook URL to `https://YOUR-DOMAIN/paystack/webhook`.
3. Set `STANDARD_PRICE_PESEWAS` (3000 = GHS 30), `PREMIUM_PRICE_PESEWAS` (7000 = GHS 70), `STANDARD_DAYS` (30) and `PREMIUM_DAYS` (30). Subscribers reply *1* (Standard) or *2* (Premium) to get a Paystack link; *premium* upgrades.

Grant access by hand (for testers or cash payments):
```bash
curl -X POST https://YOUR-DOMAIN/admin/subscribers -H "X-Admin-Token: $ADMIN_TOKEN" -H "Content-Type: application/json" -d "{\"phone\":\"233241234567\",\"days\":30}"
```

## Run locally

```bash
python -m venv venv
venv\Scripts\pip install -r requirements.txt
copy .env.example .env      # then fill it in
venv\Scripts\python app.py
```
Expose port 5000 with a tunnel (e.g. ngrok), then set the Meta callback URL to `https://<tunnel>/webhook` with your `VERIFY_TOKEN`.

## Test

```bash
venv\Scripts\python -m pytest -q
```
The tests use fake WhatsApp, Claude, ASR and SMS clients. They cover subscriptions, the typed and voice flows, Who capture, delivery inside and outside the 24 h window, SMS fallback (timeout, failed send, failed status, no SMS once delivered), Done/Missed/Upcoming, list/cancel, and duplicate webhooks.

## Website

The same Flask app serves the public site: `/` (home), `/how-it-works`, `/pricing`, plus `/privacy`, `/terms` and `/data-deletion`. Code: `vivid/site.py` (pages) and `vivid/pages.py` (shared layout and legal pages). The prices come from `STANDARD_PRICE_PESEWAS`, `PREMIUM_PRICE_PESEWAS`, `STANDARD_DAYS` and `PREMIUM_DAYS`; the WhatsApp buttons use `WHATSAPP_PUBLIC_NUMBER`. Logos are served from `brand/` at `/logo.png`, `/logo-256.png`, `/logo-64.png`. A QR code that opens the same WhatsApp chat is at `/qr.svg` (website) and `/qr.png` (large, for flyers and posters). Domain and email options: `docs/DOMAIN_AND_EMAIL.md`.

## Deploy

Any Python host with a **persistent disk** (Render with a disk, Railway volume, Fly.io volume, or a VPS). Start command: `gunicorn -w 1 --threads 8 app:app`. Keep **one** worker, because the scheduler runs inside it. Put all `.env` values in the host's secret settings.

## Before going big
- Move SQLite and the saved voice notes to Postgres and object storage (e.g. Supabase) so you can run more than one instance.
- Users' voice notes are personal data. Tell subscribers they are stored, and delete them after delivery if you don't need them.

## Ghana and Nigeria

**Nigeria is switched off** (December 2026): +234 numbers get a short reply saying VIVID works with Ghana numbers, and can't
be added, invited or gifted. Set `COUNTRIES=GH,NG` on Render to bring back everything below, the website wording included.

The country comes from the WhatsApp number (`vivid/countries.py`): +234 is Nigeria, anything else Ghana.

| | Ghana | Nigeria |
|---|---|---|
| Clock | Africa/Accra | Africa/Lagos (1 hour ahead) |
| Language | English or Twi | English |
| Payment | Mobile money or card | Card, in GHS. With a Nigerian Paystack key: OPay, bank or card, in naira |
| SMS backup | Yes | Off until `SMS_COUNTRIES=233,234` |

Until naira is set up, Nigerian cards need **international payments** switched on in the Paystack dashboard.

### OPay and naira
A Ghanaian Paystack business can't take naira, and Paystack only offers OPay for naira. To switch it on:
1. Open a Paystack business registered in **Nigeria** (Paystack asks for Nigerian company papers and a director's BVN).
2. In its dashboard, Settings > Preferences, tick **Bank**. OPay is inside "Pay with Bank".
3. Set its webhook URL to `https://YOUR-DOMAIN/paystack/webhook`, the same as the Ghanaian one.
4. Put its secret key in `PAYSTACK_NG_SECRET_KEY`, and the prices in `STANDARD_PRICE_NAIRA` / `PREMIUM_PRICE_NAIRA`.

VIVID, the website and Kuu then show naira to Nigerians. Anyone in Nigeria on auto-renew in cedis is asked to choose again.

## Two products

- **VIVID Personal**, for one person: Standard, or Premium (`PREMIUM_ENABLED`).
- **VIVID Business**, for a team in a corporate institution, department or business of any size (`vivid/team.py`): one payment covers the owner and their staff, `BUSINESS_PEOPLE` in all. Price: `BUSINESS_PRICE_PESEWAS` / `BUSINESS_PRICE_NAIRA`. `BUSINESS_ENABLED=false` hides it everywhere.

| Command | What it does |
|---|---|
| `business` | The business tools (or the offer, for everyone else) |
| `add staff Ama 0241234567` | Makes an invitation to forward; Ama joins by sending its code |
| `team` · `remove staff Ama` · `leave team` | Who's in the team |
| `remind Ama to ...` · `remind staff to ...` · `tasks` | Staff tasks, and what's done, due or missed |
| `callbacks` · `payments` · `deliveries` · `orders` | What's still open (`done 4` works before it's due too) |
| `projects` · `board Shop opening` · `new project ...` · `delete project ...` | Boards with To do, Doing and Done (`vivid/board.py`), seen by the whole team |
| `add task buy paint to Shop opening for Ama by Friday 5pm` | A new task (typed or a voice note), read by `ReminderAI.read_task`; it gets a number such as T4 |
| `T4` · `T4 doing` · `T4 done` · `T4 for Kofi` · `T4 due Monday 9am` · `T4 check a, b` · `T4 tick 1` · `T4 comment ...` · `T4 urgent` · `T4 rename ...` · `T4 delete` | Everything about one task |
| `my tasks` · `progress` | Your own tasks; how far each project is and who has what |

A task with a due date books an ordinary reminder (`reminders.card_id`), and Done on either finishes both. Someone given a task is told straight away, with the `vivid_reminder` template if they haven't written in 24 hours. Comments and "finished" updates only go to people inside that window, so they cost nothing.

Staff have Standard features while the owner's plan is active. The owner never sees a member's own reminders or notes. Personal and Business days are converted by price when someone changes product (`extend_subscription`).

## WhatsApp, SMS or a phone call

Every reminder goes out on WhatsApp, where the details and the Done button are. People can add an SMS (any plan) or a phone call (Premium and Business): with the buttons under a new reminder, in words (`call me at 5am to pray`, `remind Ama by call to open the shop tomorrow 8am`), or for everything with `alerts`, `calls on` / `calls off`, `sms on` / `sms off`. Code: `vivid/calls.py`.

Calls are off, and not mentioned anywhere, until `CALLS_ENABLED=true` with `ARKESEL_API_KEY` and `GOOGLE_TTS_API_KEY` (a Google Cloud key limited to the Text-to-Speech API) set. Google reads the reminder aloud, Arkesel rings the phone and plays it. With `PUBLIC_BASE_URL` set, Arkesel reports back; an unanswered call is tried once more after 3 minutes. `PREMIUM_CALLS` (30) and `BUSINESS_CALLS` (100, shared by the team) are answered calls per 30 days. `calls off` always wins, even for reminders set by someone else.

## Auto-renew

People choose when they pay: **Auto-renew** (card only) or **Pay once** (mobile money or card). Paystack can't charge mobile money again without the customer approving it, so those subscribers get a reminder 2 days before their plan ends. Code: `vivid/renewals.py`.

- A message goes out up to 48 hours before the end, and the card is charged in the last 24 hours, between 8am and 8pm. If the message can't be delivered, the card is **not** charged. For people who haven't written in 24 hours, delivery needs the approved `vivid_reminder` template (or Arkesel SMS).
- A failed payment is tried again daily, 3 times in all, then auto-renew switches off. An unclear result is looked up at Paystack first, never charged again blindly.
- If you change a plan's price or days, existing auto-renewals switch off and people choose again.
- `AUTO_RENEW=false` stops offering it and stops all automatic charges.
