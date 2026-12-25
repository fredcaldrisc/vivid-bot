"""The public website: home, how it works and pricing.

The "Message VIVID on WhatsApp" button opens a chat with the number in WHATSAPP_PUBLIC_NUMBER
(international format, digits only, e.g. 233201234567). Change that one setting on Render when
VIVID moves to its Ghanaian number; nothing else needs editing.
"""

import io
import os
from html import escape
from urllib.parse import quote

import segno

from . import BOT_NAME, PRODUCT_NAME
from .pages import layout

# VIVID's WhatsApp number (+233 50 628 1109), used unless WHATSAPP_PUBLIC_NUMBER overrides it.
DEFAULT_PUBLIC_NUMBER = "233506281109"


def whatsapp_number() -> str:
    raw = os.environ.get("WHATSAPP_PUBLIC_NUMBER", "") or DEFAULT_PUBLIC_NUMBER
    return "".join(ch for ch in raw if ch.isdigit())


def whatsapp_link(text: str = "Hi VIVID") -> str:
    return f"https://wa.me/{whatsapp_number()}?text={quote(text)}"


def whatsapp_qr(kind: str = "svg") -> bytes:
    """QR code that opens a WhatsApp chat with VIVID (same link as the buttons).
    kind="svg" for the website, "png" for printing on flyers and posters."""
    qr = segno.make(whatsapp_link(), error="m")
    out = io.BytesIO()
    if kind == "png":
        qr.save(out, kind="png", scale=20, border=4, dark="#000", light="#fff")
    else:
        qr.save(out, kind="svg", scale=10, border=4, dark="#000", light="#fff", xmldecl=False,
                title=f"Scan to chat with {BOT_NAME} on WhatsApp")
    return out.getvalue()


def _qr_block() -> str:
    return f"""<div class="qr">
  <img src="/qr.svg" alt="QR code: scan to chat with {BOT_NAME} on WhatsApp" width="180" height="180">
  <p><b>Scan to chat with {BOT_NAME}</b><br>Point your phone camera at the code to open WhatsApp.
  <br><a href="/qr.png" download="vivid-whatsapp-qr.png">Download the QR code</a></p>
</div>"""


def _wa_button(label: str = f"Message {BOT_NAME} on WhatsApp") -> str:
    return f'<a class="btn btn-wa" href="{escape(whatsapp_link())}" rel="noopener">{escape(label)}</a>'


def _cta() -> str:
    return f"""<div class="cta">
<p><b>Ready?</b> Say hi to {BOT_NAME} and send your first reminder.</p>
{_wa_button()}
{_qr_block()}
</div>"""


FEATURES = [
    ("💬 Just WhatsApp", "No app to install. Chat with VIVID like you chat with a friend."),
    ("🌍 Ghana and Nigeria", "Write or speak in everyday English; in Ghana, Twi works too. Times follow your own country's clock."),
    ("🎙️ Text or voice notes", "Type it, or just talk. VIVID listens to your voice note and works out whether it's a reminder to set or a note to keep."),
    ("✨ Vivid descriptions", "Add the details that matter (who, where, why) so the reminder tells you exactly what to do."),
    ("👉 Nudges until Done", "VIVID keeps nudging you on WhatsApp until you tap Done, so nothing slips."),
    ("📌 Sticky notes", "Send anything you want to keep and VIVID saves it as a sticky note with the date and time. If it mentions a time, the reminder is set for you."),
    ("🔁 Repeating reminders", "“Every day at 8pm”, “every Monday”, “25th of every month”, “every year on 14 March”: set it once and VIVID keeps reminding."),
    ("⚡ Quick reminders", "Electricity top-up, rent, school fees, DStv / GOtv, susu or ajo, hospital visits, medicine, and birthdays with a ready-made message to send."),
    ("👥 Remind someone else", "“Remind Kofi to pay the rent on Friday 6pm.” Kofi accepts once, then gets the reminder on his own WhatsApp, and you hear when he's done it."),
    ("📢 Group reminders", "“Remind Choir group to rehearse Saturday 4pm.” At the right time VIVID hands you the message, and one tap posts it in any WhatsApp group you're in. Or make a VIVID group, and every member gets the reminder privately."),
    ("🌅 Morning brief", "Chat with VIVID the day before, and from 6am you get today's reminders plus a Bible verse or a line of motivation."),
    ("🎁 Invite & gift", "Get a free week for every friend who subscribes with your link, or buy VIVID as a gift for someone you care about."),
    ("🎨 Your colours", "Sticky notes in Kente, pastel or dark mode, or your university's colours: KNUST, UG, UCC, UEW, UDS, UMaT, UHAS, UENR, UPSA, ATU, KsTU and every other public university. Your name goes on every note."),
    ("👵🏾 Strict Auntie mode", "Need someone to chase you? Switch Auntie on and the nudges get personal: “Ei! You haven't done it yet?” Ayekoo when it's done."),
    ("📊 Weekly report card", "Send “report card” any time: how many reminders you got done, your streak and a grade, as a picture made for your WhatsApp Status."),
    ("📷 Photo to reminders", "Snap a lecture timetable, exam schedule, hospital appointment card, invitation or poster. VIVID finds every date and sets the reminders, weekly classes included."),
    ("😴 Easy snooze", "Not now? Reply “10 mins”, “later”, “tonight” or “tomorrow morning”, or tap a button, and VIVID reminds you again."),
    ("✅ Done, Missed, Upcoming", "Tap Done when it's done. Send “list” to see what's coming up, done and missed."),
]
SMS_FEATURE = ("📶 SMS backup", "In Ghana, if WhatsApp can't reach your phone, VIVID texts you the reminder: up to 5 times on Standard, unlimited on Premium.")

# The home page shows the features in these groups (by the words after the emoji).
FEATURE_GROUPS = [
    ("Reminders that work", ["Just WhatsApp", "Ghana and Nigeria", "Text or voice notes", "Vivid descriptions",
                             "Nudges until Done", "SMS backup", "Easy snooze", "Done, Missed, Upcoming"]),
    ("Less typing", ["Photo to reminders", "Repeating reminders", "Quick reminders", "Morning brief"]),
    ("Family, friends and groups", ["Remind someone else", "Group reminders", "Invite & gift"]),
    ("Notes and style", ["Sticky notes", "Your colours", "Strict Auntie mode", "Weekly report card"]),
]


def _feature_sections() -> str:
    cards = {title.split(" ", 1)[1]: (title, text) for title, text in FEATURES + [SMS_FEATURE]}
    html = []
    for heading, names in FEATURE_GROUPS:
        items = "\n".join(f'<li class="card"><h3>{cards[n][0]}</h3><p>{cards[n][1]}</p></li>' for n in names)
        html.append(f'<h2>{heading}</h2>\n<ul class="cards">\n{items}\n</ul>')
    return "\n\n".join(html)


TRANSCRIBER_SECTION = f"""<h2 id="transcriber">🎙️ The transcriber <span class="tag">Premium</span></h2>
<p>Voice notes, lectures, meetings, interviews: short or long, {BOT_NAME} turns them into text you can keep.
Speak English, Twi, or switch between both. You never pick a language: when {BOT_NAME} hears Twi, it
translates it into English and keeps the original too.</p>
<ul class="cards">
  <li class="card"><h3>🎧 Any recording</h3><p>Send a voice note, or forward an audio file or video from another chat.</p></li>
  <li class="card"><h3>🇬🇭 Twi into English</h3><p>Twi is spotted automatically and translated into clear English, even when mixed with English.</p></li>
  <li class="card"><h3>📄 PDF or Word</h3><p>Every transcript comes as a PDF or a Word document, ready to save, print or share.</p></li>
  <li class="card"><h3>🧠 Study notes</h3><p>One tap turns a lecture into a summary, key points, practice questions with answers, and flashcards.</p></li>
</ul>
<div class="chat" aria-label="Example of the transcriber">
  <div class="you">transcribe</div>
  <div class="bot">🎙️ Transcriber on. Send or forward a voice note, audio file or video, short or long.</div>
  <div class="you">🎤 Voice note · 2:14</div>
  <div class="bot">📝 <b>Transcript #4: Family meeting on Saturday</b><br><i>Twi → English</i><br><br>
    Please, on Saturday we will all meet at grandma's house at 10 o'clock. Bring the receipts for the school fees…</div>
  <div class="bot">Save transcript #4 as a file:<br><span class="pill">📄 PDF</span> <span class="pill">📝 Word document</span> <span class="pill">🧠 Study notes</span></div>
</div>"""


def _plans_summary(plans: dict, premium_enabled: bool) -> str:
    std, pre = plans["standard"], plans["premium"]
    return (f"<b>{std.name}</b> {std.price_text} for {std.days} days, or <b>{pre.name}</b> "
            f"{pre.price_text} for {pre.days} days with unlimited SMS backup and the transcriber")


def _trial_text(trial_days: int) -> str:
    return f"Try it free for {trial_days} days. No payment needed to start." if trial_days > 0 else ""


def _nigeria_answer(naira_plans: dict | None, premium_enabled: bool) -> str:
    if not naira_plans:
        return ("Yes, by card. The price is in Ghana cedis (GHS); your bank converts it to naira, and may add its own "
                "charge. Your card must be allowed to pay abroad.")
    std, pre = naira_plans["standard"], naira_plans["premium"]
    more = f" and {pre.name} is <b>{pre.price_text}</b> for {pre.days} days" if premium_enabled else ""
    return (f"Yes, in naira, with <b>OPay</b>, your bank or a card. On Nigerian numbers {std.name} is "
            f"<b>{std.price_text}</b> for {std.days} days{more}. To use OPay, open the payment link, choose "
            "<b>Bank</b>, then <b>OPay</b>.")


def home_page(plans: dict, premium_enabled: bool = True, trial_days: int = 0, naira_plans: dict | None = None) -> str:
    trial = f'\n  <p class="trial">🎁 {_trial_text(trial_days)}</p>' if trial_days > 0 else ""
    hero = f"""<section class="hero"><div class="wrap welcome">
  <img class="kuu" src="/kuu.jpg" alt="Kuu, in a dark suit with a {BOT_NAME} pin, arms folded" width="760" height="1000">
  <p class="says">Hello, my name is <b>Kuu</b>.</p>
  <div class="pitch"><h1>Never forget <span class="grad">what matters</span>.</h1>
  <p>{BOT_NAME} reminds you on WhatsApp at exactly the right time, by text or voice note. For Ghana 🇬🇭 and Nigeria 🇳🇬, in English (and Twi).</p>
  {_wa_button()}<a class="btn btn-ghost" href="/how-it-works">How it works</a>{trial}</div>
</div></section>"""
    main = f"""<h2>Looks like this</h2>
<div class="chat" aria-label="Example WhatsApp conversation">
  <div class="you">Remind me to call mom at 6:30pm</div>
  <div class="bot">Got it ✅ Tell me the vivid description: what exactly should I remind you?</div>
  <div class="you">Ask her if she has taken her medication</div>
  <div class="bot">⏰ 6:30pm: Call Mom and ask her if she has taken her medication. Tap ✅ Done when you've done it.</div>
</div>

{_feature_sections()}

<h2>Your whole group, one tap</h2>
<div class="chat" aria-label="Example of a group reminder">
  <div class="you">Remind Choir group to come for rehearsal Saturday 4pm</div>
  <div class="bot">✅ <b>Choir</b> group<br>📝 Come for rehearsal<br>🕐 Saturday 4:00 PM</div>
  <div class="bot">⏰ <b>Reminder</b><br>Time to remind <b>Choir</b>: come for rehearsal.<br>
    📢 Tap to post it in Choir</div>
</div>

{TRANSCRIBER_SECTION}

<h2>Simple pricing</h2>
<p>{_trial_text(trial_days) + " Then " if trial_days > 0 else ""}{_plans_summary(plans, premium_enabled)}.
Pay with mobile money or card in Ghana, or {"with OPay, bank or card" if naira_plans else "by card"} in Nigeria. <a href="/pricing">See pricing</a>.</p>
{_cta()}"""
    return layout(f"{PRODUCT_NAME} on WhatsApp", main, hero)


def how_it_works_page(trial_days: int = 0) -> str:
    new_here = (f"New here? Your first <b>{trial_days} days are free</b>, with no payment needed. After that, "
                f"{BOT_NAME} sends you a link to subscribe with mobile money (Ghana) or card."
                if trial_days > 0 else
                f"New here? {BOT_NAME} sends you a link to subscribe with mobile money (Ghana) or card.")
    main = f"""<h1>How it works</h1>
<p class="muted">Four steps, all inside WhatsApp.</p>
<ol class="steps">
  <li><b>Say hi.</b> Open WhatsApp and message {BOT_NAME}. {new_here}</li>
  <li><b>Tell {BOT_NAME} what, when and who.</b> Type it or send a voice note.<br>
      <i>“Remind me to call driver Kwame on Friday 1pm.”</i></li>
  <li><b>Add the vivid description.</b> {BOT_NAME} asks for the details: what exactly to say, bring or do.
      You can answer by text or voice note.</li>
  <li><b>Get reminded, then tap Done.</b> At the right time {BOT_NAME} sends your reminder on WhatsApp
      (with your voice note, if you recorded one) and keeps <b>nudging</b> you until you tap <b>✅ Done</b>.
      If your phone is offline, it texts you by SMS.
      Reminders you never mark become <b>Missed</b>.</li>
</ol>

<h2 id="transcriber">🎙️ The transcriber <span class="tag">Premium</span></h2>
<ol class="steps">
  <li><b>Send “transcribe”.</b> The transcriber turns on.</li>
  <li><b>Send or forward recordings.</b> Voice notes, audio files or videos, short or long, in English, Twi or both.
      No need to say which language.</li>
  <li><b>Get the text.</b> {BOT_NAME} types it all out. If it hears Twi, it translates it into English and keeps
      the original as well.</li>
  <li><b>Save it.</b> Tap <b>📄 PDF</b> or <b>📝 Word document</b> to get the transcript as a file, or
      <b>🧠 Study notes</b> for a summary, practice questions and flashcards.
      Send <b>stop</b> when you're done, and <b>transcripts</b> to see them all again.</li>
</ol>

<h2>Reminding other people</h2>
<ul class="cards">
  <li class="card"><h3>👥 One person</h3><p>Send “remind Kofi 0241234567 to pay rent Friday 6pm” (Nigerian numbers work too) and forward the
      message {BOT_NAME} gives you. Kofi accepts once, for free. After that, just use the name.</p></li>
  <li class="card"><h3>📢 Your WhatsApp group</h3><p>Send “remind Choir group to rehearse Saturday 4pm”. When it's
      due, {BOT_NAME} sends you the message with a link. Tap it, pick the group, send.</p></li>
  <li class="card"><h3>📋 A private list</h3><p>Send “new group choir” and share the link. Everyone who joins gets
      your reminders in their own chat with {BOT_NAME}.</p></li>
  <li class="card"><h3>🔕 Always their choice</h3><p>Anyone can send “stop others” to stop reminders set by
      other people.</p></li>
</ul>

<h2>Handy commands</h2>
<ul class="cards">
  <li class="card"><h3>list</h3><p>See your Upcoming, Done and Missed reminders.</p></li>
  <li class="card"><h3>done</h3><p>Mark the reminder you just got as done.</p></li>
  <li class="card"><h3>cancel 3</h3><p>Cancel upcoming reminder number 3.</p></li>
  <li class="card"><h3>notes from Monday 7 December</h3><p>Bring out the sticky notes from any day, week or month. “notes yesterday” works too.</p></li>
  <li class="card"><h3>10 mins · later · tomorrow morning</h3><p>Snooze the reminder you just got.</p></li>
  <li class="card"><h3>📷 a photo</h3><p>Send a timetable, appointment card or invitation and VIVID sets the reminders.</p></li>
  <li class="card"><h3>remind Kofi 024… to …</h3><p>Set a reminder for someone else. <b>groups</b> shows the groups you've made.</p></li>
  <li class="card"><h3>morning brief · invite · gift 024…</h3><p>Your 6am brief, free weeks for invites, and gifts.</p></li>
  <li class="card"><h3>themes · theme knust</h3><p>See the themes, then pick one: kente, pastel, dark, or your university.</p></li>
  <li class="card"><h3>auntie on · report card</h3><p>Strict Auntie nudges, and your week as a shareable picture.</p></li>
  <li class="card"><h3>ghana · nigeria</h3><p>Quick reminders: electricity top-up, rent, school fees, DStv / GOtv, susu or ajo, birthdays and more.</p></li>
  <li class="card"><h3>status</h3><p>Check your plan and when it ends.</p></li>
  <li class="card"><h3>renew · auto-renew on · auto-renew off</h3><p>Pay for the next period, or let your card renew it. Stop whenever you like.</p></li>
  <li class="card"><h3>transcribe</h3><p>Premium: turn voice notes and recordings into text (Twi translated into English), as PDF or Word.</p></li>
  <li class="card"><h3>premium</h3><p>See what Premium adds: unlimited SMS backup and the transcriber.</p></li>
  <li class="card"><h3>help</h3><p>Show the menu again.</p></li>
  <li class="card"><h3>delete my data</h3><p>Erase everything {BOT_NAME} holds about you.</p></li>
</ul>
{_cta()}"""
    return layout("How it works", main)


def _plan_card(plan, number: int) -> str:
    items = "\n".join(f"    <li>{escape(f)}</li>" for f in plan.features)
    return f"""<div class="price">
  <p class="muted">{PRODUCT_NAME} {escape(plan.name)}</p>
  <p class="amount">{plan.price_text}</p>
  <p class="muted">for {plan.days} days</p>
  <ul>
{items}
  </ul><br>
  {_wa_button(f"Get {plan.name} on WhatsApp")}
  <p class="muted">Then reply <b>{number}</b> to {BOT_NAME}.</p>
</div>"""


def pricing_page(plans: dict, premium_enabled: bool = True, trial_days: int = 0, naira_plans: dict | None = None) -> str:
    std, pre = plans["standard"], plans["premium"]
    trial = (f'<p class="trial-box">🎁 <b>{trial_days}-day free trial.</b> Message {BOT_NAME} on WhatsApp and '
             f"start straight away. No payment, no card. Subscribe when the trial ends.</p>"
             if trial_days > 0 else "")
    if not premium_enabled:
        premium_items = "\n".join(f"    <li>{escape(f)}</li>" for f in pre.features)
        main = f"""<h1>Pricing</h1>
<p class="muted">No app, no contract.</p>
{trial}
<style>
  .premium-info {{ margin-top: 1rem; background: var(--card); border: 1px solid var(--line); border-radius: 18px;
                  padding: .9rem 1.2rem; }}
  .premium-info summary {{ cursor: pointer; font-weight: 700; list-style-position: inside; }}
  .premium-info ul {{ margin: .75rem 0 .25rem; }}
</style>
{_plan_card(std, 1)}
<details class="premium-info">
  <summary>{PRODUCT_NAME} {escape(pre.name)}: {pre.price_text} for {pre.days} days</summary>
  <ul>
{premium_items}
  </ul>
</details>
<h2>How do I pay?</h2>
<p>Message {BOT_NAME} on WhatsApp and reply <b>1</b>. {BOT_NAME} sends you a secure Paystack link where you pay
with mobile money or card, and confirms on WhatsApp as soon as the payment goes through.</p>
<h2>Can I pay from Nigeria?</h2>
<p>{_nigeria_answer(naira_plans, premium_enabled)}</p>
<h2>Can it renew by itself?</h2>
<p>Yes, if you choose it. {BOT_NAME} asks when you pay: <b>Auto-renew</b> takes the same amount from your card at the
end of each period until you stop it, and {BOT_NAME} messages you before every payment. <b>Pay once</b> never takes
anything again. Auto-renew works with cards only, because mobile money payments must be approved on your phone each
time.</p>
<h2>Can I stop?</h2>
<p>Yes. If you paid once, your plan simply ends after {std.days} days unless you pay again, and {BOT_NAME} reminds you
before it does. If you chose auto-renew, send <b>auto-renew off</b> at any time: no more payments are taken and
your plan runs to its end date. You can also
<a href="/data-deletion">delete all your data</a> at any time.</p>"""
        return layout("Pricing", main)
    main = f"""<h1>Pricing</h1>
<p class="muted">Two simple plans. No app, no contract.</p>
{trial}
<div class="cards">
{_plan_card(std, 1)}
{_plan_card(pre, 2)}
</div>
<h2>How do I pay?</h2>
<p>Message {BOT_NAME} on WhatsApp and reply <b>1</b> for {std.name} or <b>2</b> for {pre.name}. {BOT_NAME}
sends you a secure Paystack link where you pay with mobile money or card, and confirms on WhatsApp as soon as
the payment goes through. Already on {std.name}? Send <b>premium</b> to upgrade.</p>
<h2>Can I pay from Nigeria?</h2>
<p>{_nigeria_answer(naira_plans, premium_enabled)}</p>
<h2>Can it renew by itself?</h2>
<p>Yes, if you choose it. {BOT_NAME} asks when you pay: <b>Auto-renew</b> takes the same amount from your card at the
end of each period until you stop it, and {BOT_NAME} messages you before every payment. <b>Pay once</b> never takes
anything again. Auto-renew works with cards only, because mobile money payments must be approved on your phone each
time.</p>
<h2>Can I stop?</h2>
<p>Yes. If you paid once, your plan simply ends after its {std.days} days ({std.name}) or {pre.days} days ({pre.name}) unless you pay again, and {BOT_NAME} reminds you
before it does. If you chose auto-renew, send <b>auto-renew off</b> at any time: no more payments are taken and
your plan runs to its end date. You can also
<a href="/data-deletion">delete all your data</a> at any time.</p>"""
    return layout("Pricing", main)
