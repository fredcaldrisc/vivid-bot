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
from .countries import nigeria_open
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


def _wa_button(label: str = f"Message {BOT_NAME} on WhatsApp", text: str = "Hi VIVID") -> str:
    return f'<a class="btn btn-wa" href="{escape(whatsapp_link(text))}" rel="noopener">{escape(label)}</a>'


def _cta() -> str:
    return f"""<div class="cta">
<p><b>Ready?</b> Say hi to {BOT_NAME} and send your first reminder.</p>
{_wa_button()}
{_qr_block()}
</div>"""


WHERE = ("🌍 Ghana and Nigeria", "Write or speak in everyday English; in Ghana, Twi works too. Times follow your own country's clock.") \
    if nigeria_open() else ("🇬🇭 Made for Ghana", "Write or speak in everyday English or Twi, the way you really talk.")

SUSU = "susu or ajo" if nigeria_open() else "susu"

FEATURES = [
    ("💬 Just WhatsApp", "No app to install. Chat with VIVID like you chat with a friend."),
    WHERE,
    ("🎙️ Text or voice notes", "Type it, or just talk. VIVID listens to your voice note and works out whether it's a reminder to set or a note to keep."),
    ("✨ Vivid descriptions", "Add the details that matter (who, where, why) so the reminder tells you exactly what to do."),
    ("👉 Nudges until Done", "VIVID keeps nudging you on WhatsApp until you tap Done, so nothing slips."),
    ("📌 Sticky notes", "Send anything you want to keep and VIVID saves it as a sticky note with the date and time. If it mentions a time, the reminder is set for you."),
    ("🔁 Repeating reminders", "“Every day at 8pm”, “every Monday”, “25th of every month”, “every year on 14 March”: set it once and VIVID keeps reminding."),
    ("⚡ Quick reminders", f"Electricity top-up, rent, school fees, DStv / GOtv, {SUSU}, hospital visits, medicine, and birthdays with a ready-made message to send."),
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
    ("Reminders that work", ["Just WhatsApp", WHERE[0].split(" ", 1)[1], "Text or voice notes", "Vivid descriptions",
                             "Nudges until Done", "SMS backup", "Easy snooze", "Done, Missed, Upcoming"]),
    ("Less typing", ["Photo to reminders", "Repeating reminders", "Quick reminders", "Morning brief"]),
    ("Family, friends and groups", ["Remind someone else", "Group reminders", "Invite & gift"]),
    ("Notes and style", ["Sticky notes", "Your colours", "Strict Auntie mode", "Weekly report card"]),
]


def _cards(names: list[str]) -> str:
    cards = {title.split(" ", 1)[1]: (title, text) for title, text in FEATURES + [SMS_FEATURE]}
    return "\n".join(f'<li class="card"><h3>{cards[n][0]}</h3><p>{cards[n][1]}</p></li>' for n in names)


def _feature_sections() -> str:
    html = []
    for heading, names in FEATURE_GROUPS:
        html.append(f'<h2>{heading}</h2>\n<ul class="cards">\n{_cards(names)}\n</ul>')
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


def _trial_text(trial_days: int) -> str:
    return f"Try it free for {trial_days} days. No payment needed to start." if trial_days > 0 else ""


def _nigeria_answer(naira_plans: dict | None, premium_enabled: bool) -> str:
    if not naira_plans:
        return ("Yes, by card. The price is in Ghana cedis (GHS); your bank converts it to naira, and may add its own "
                "charge. Your card must be allowed to pay abroad.")
    std, pre = naira_plans["standard"], naira_plans["premium"]
    more = f" and {pre.name} is <b>{pre.price_text}</b> for {pre.days} days" if premium_enabled else ""
    if biz := naira_plans.get("business"):
        more += f", and {biz.title} is <b>{biz.price_text}</b> for {biz.days} days"
    return (f"Yes, in naira, with <b>OPay</b>, your bank or a card. On Nigerian numbers {std.name} is "
            f"<b>{std.price_text}</b> for {std.days} days{more}. To use OPay, open the payment link, choose "
            "<b>Bank</b>, then <b>OPay</b>.")


PRODUCT_CSS = """<style>
  .products { display: grid; grid-template-columns: 1fr; gap: 14px; margin: 1rem 0 2rem; }
  @media (min-width: 620px) { .products { grid-template-columns: 1fr 1fr; } }
  .product { background: var(--card); border: 1px solid var(--line); border-top: 5px solid #ff8a00; border-radius: 18px;
             padding: 18px; display: flex; flex-direction: column; }
  .product.biz { border-top-color: #8b3dff; }
  .product h2 { margin: 0; font-size: 1.35rem; } .product p { margin: .4rem 0; }
  .product ul { margin: .5rem 0 1rem; padding-left: 1.2rem; flex: 1; } .product li { margin: .3rem 0; }
  .product .btn { align-self: flex-start; margin: .4rem 0 0; }
</style>"""


def _product_cards(plans: dict, premium_enabled: bool) -> str:
    """The two products side by side: one person, or an organisation."""
    std, pre, biz = plans["standard"], plans["premium"], plans.get("business")
    personal = f"""<div class="product"><h2>👤 {BOT_NAME} Personal</h2>
  <p class="muted">For you: work, school and home.</p>
  <ul><li>Appointments and personal commitments</li><li>Assignments and deadlines</li><li>Bills and recurring tasks</li>
  <li>Sticky notes and photos turned into reminders</li><li>Lectures and recordings to text (Premium)</li></ul>
  <p><b>{std.name}</b> {std.price_text} for {std.days} days<br><b>{pre.name}</b> {pre.price_text} for {pre.days} days</p>
  <a class="btn btn-ghost" href="/personal">See {BOT_NAME} Personal</a></div>"""
    if not biz:
        return f'{PRODUCT_CSS}\n<div class="products">\n{personal}\n</div>'
    return f"""{PRODUCT_CSS}
<div class="products">
{personal}
<div class="product biz"><h2>🏢 {BOT_NAME} Business</h2>
  <p class="muted">For corporate institutions, departments and growing businesses.</p>
  <ul><li>Projects on a board: To do, Doing, Done</li><li>Tasks with a person, due date, checklist and comments</li>
  <li>Progress: what's done, what's late, who has what</li><li>Reminders to one person, the team or a group</li>
  <li>Customer callbacks, payments, deliveries and orders</li></ul>
  <p><b>{biz.price_text}</b> for {biz.days} days<br>One payment covers up to <b>{biz.people} people</b></p>
  <a class="btn btn-ghost" href="/business">See {BOT_NAME} Business</a></div>
</div>"""


def home_page(plans: dict, premium_enabled: bool = True, trial_days: int = 0, naira_plans: dict | None = None) -> str:
    where = "In Ghana 🇬🇭 and Nigeria 🇳🇬, in English (and Twi)." if nigeria_open() else "In English or Twi, made in Ghana 🇬🇭."
    pay = ("mobile money or card in Ghana, or " + ("with OPay, bank or card" if naira_plans else "by card") + " in Nigeria"
           if nigeria_open() else "mobile money or card")
    trial = f'\n  <p class="trial">🎁 {_trial_text(trial_days)}</p>' if trial_days > 0 else ""
    both = " For you, or for your whole team at work." if "business" in plans else ""
    hero = f"""<section class="hero"><div class="wrap welcome">
  <img class="kuu" src="/kuu.jpg" alt="Kuu, in a dark suit with a {BOT_NAME} pin, arms folded" width="760" height="1000">
  <p class="says">Hello, my name is <b>Kuu</b>.</p>
  <div class="pitch"><h1>Never forget <span class="grad">what matters</span>.</h1>
  <p>{BOT_NAME} reminds you on WhatsApp at exactly the right time, by text or voice note.{both} {where}</p>
  {_wa_button()}<a class="btn btn-ghost" href="/how-it-works">How it works</a>{trial}</div>
</div></section>"""
    work = f"""
<h2>Your office is already on WhatsApp</h2>
<p>With {BOT_NAME} Business, a department plans projects, shares tasks and follows them up in the same WhatsApp its staff already
use, on the phone or the office computer. No new app to download, no new password, no training course.
<a href="/business">See {BOT_NAME} Business</a></p>
""" if "business" in plans else ""
    main = f"""{_product_cards(plans, premium_enabled)}
{work}
<h2>Looks like this</h2>
<div class="chat" aria-label="Example WhatsApp conversation">
  <div class="you">Remind me to call mom at 6:30pm</div>
  <div class="bot">Got it ✅ Tell me the vivid description: what exactly should I remind you?</div>
  <div class="you">Ask her if she has taken her medication</div>
  <div class="bot">⏰ 6:30pm: Call Mom and ask her if she has taken her medication. Tap ✅ Done when you've done it.</div>
</div>

<h2>Why {BOT_NAME}</h2>
<ul class="cards">
{_cards(["Just WhatsApp", "Text or voice notes", "Nudges until Done", "SMS backup"])}
</ul>

<h2>Paying is simple</h2>
<p>Pay with {pay}. <a href="/pricing">See pricing</a>.</p>
{_cta()}"""
    return layout(f"{PRODUCT_NAME} on WhatsApp", main, hero)


def personal_page(plans: dict, premium_enabled: bool = True, trial_days: int = 0) -> str:
    std, pre = plans["standard"], plans["premium"]
    main = f"""<h1>👤 {BOT_NAME} Personal</h1>
<p>Everything you have to remember, handled in one WhatsApp chat. {_trial_text(trial_days)}</p>
{_wa_button()}
<h2>What it remembers for you</h2>
<ul class="cards">
  <li class="card"><h3>🗓️ Appointments</h3><p>Hospital reviews, interviews, meetings. Send a photo of the card and {BOT_NAME} reads the date.</p></li>
  <li class="card"><h3>📚 Assignments and deadlines</h3><p>Send your lecture or exam timetable once and get a reminder for every class and paper.</p></li>
  <li class="card"><h3>💡 Bills</h3><p>Electricity, rent, school fees, TV and {SUSU}, before they're due.</p></li>
  <li class="card"><h3>🤝 Personal commitments</h3><p>Birthdays, promises, family duties, with a message ready to send.</p></li>
  <li class="card"><h3>🔁 Recurring tasks</h3><p>Medicine every day, church every Sunday, savings every 25th.</p></li>
  <li class="card"><h3>🎧 Recordings</h3><p>With Premium, lectures and meetings become text and study notes.</p></li>
</ul>

{_feature_sections()}

<h2>A WhatsApp group, one tap</h2>
<div class="chat" aria-label="Example of a group reminder">
  <div class="you">Remind Choir group to come for rehearsal Saturday 4pm</div>
  <div class="bot">✅ <b>Choir</b> group<br>📝 Come for rehearsal<br>🕐 Saturday 4:00 PM</div>
  <div class="bot">⏰ <b>Reminder</b><br>Time to remind <b>Choir</b>: come for rehearsal.<br>
    📢 Tap to post it in Choir</div>
</div>

{TRANSCRIBER_SECTION}

<h2>Price</h2>
<p><b>{std.name}</b> {std.price_text} for {std.days} days, or <b>{pre.name}</b> {pre.price_text} for {pre.days} days with
unlimited SMS backup{", reminders by phone call" if pre.calls else ""} and the transcriber. <a href="/pricing">See pricing</a>.</p>
{_cta()}"""
    return layout(f"{BOT_NAME} Personal", main)


TEAM_FEATURES = [      # planning work together: any institution, department or business
    ("📋 Projects on a board", "Every project has three lists: To do, Doing and Done. Move a task with one tap, and the whole team sees where the work stands, all inside WhatsApp."),
    ("📅 The week in one table", "Send “week” for a private page that opens like a planner: dates across the top, and each day's projects, tasks and reminders under them. Late work stays on top until it's done. Nothing to install, and no password."),
    ("📝 Tasks with everything in them", "“Add task draft the budget to Annual audit for Ama by Friday 5pm.” Each task has a person, a due date, a checklist, comments and an urgent mark. Ama is told, and reminded when it's due."),
    ("📊 Progress at a glance", "Send “progress” to see how far each project is, what's late, and who has too much to do. Send “my tasks” for your own list."),
    ("✅ Follow-up that does itself", "“Remind Kofi to submit the monthly report tomorrow 8am.” Kofi gets it on his own WhatsApp, and you hear when it's done. Send “tasks” to see what's done, due and missed."),
    ("🌅 Your plan each morning", "Chat with VIVID the day before, and the week's table comes as a picture from 6am. You can also ask “what did we do last week?” or “what happened with the audit?”"),
    ("📢 One person, the team or a group", "Remind one person, everyone at once with “remind staff to…”, or post in your WhatsApp group with one tap."),
    ("🧾 The regular duties", "Weekly reports, meetings, renewals, salaries, tax and pension, set once and repeated."),
    ("👥 One payment, whole team", "Add staff by WhatsApp number. Each one gets VIVID for their own reminders too, at no cost to them."),
]
CUSTOMER_FEATURES = [  # for those who serve customers
    ("📞 Customer callbacks", "“Ama 0241234567, about her invoice, Friday 10am.” VIVID reminds you on time, with the details in front of you and her number ready to tap."),
    ("💵 Payments owed", "Keep a list of who owes you and how much, and get reminded to follow up. Mark it done when they pay."),
    ("🚚 Deliveries", "What goes out or comes in, where and when, so no customer is left waiting."),
    ("📦 Orders", "Every order with its pickup time, and a reminder in time to get it ready."),
]
BUSINESS_FEATURES = TEAM_FEATURES + CUSTOMER_FEATURES


def calls_feature(plans: dict) -> tuple[str, str] | None:
    """Phone call reminders, described only while they're switched on."""
    who = [f"{p.calls} answered calls {'for the team ' if p.key == 'business' else ''}on {p.title}" for p in plans.values() if p.calls]
    if not who:
        return None
    return ("📞 Phone call reminders", "Choose how each reminder comes: WhatsApp only, with an SMS, or with a phone call that rings "
            f"and reads it to you. In Ghana, every 30 days: {', '.join(who)}. If you miss the call, VIVID rings once more.")


SCREENS = {            # pictures of real week pages from three example teams (brand/screens/make.py): width, height, what they show
    "desktop": (2720, 1700, "A finance office's week on a desktop: late work on top, seven days side by side, and three projects below"),
    "laptop": (2360, 1476, "A shop's week on a laptop, in dark colours: customers, deliveries and a new shop opening"),
    "phone": (1170, 2400, "A teacher's week on a phone: Speech Day and mock exams, one day under another"),
}
SCREENS_VERSION = "2"      # raise it when the pictures change: browsers keep them for a day
SCREENS_CSS = """<style>
  .screens { display: grid; grid-template-columns: minmax(0, 1fr) 200px; gap: 30px 34px; align-items: end; margin: 1.2rem 0 1.6rem; }
  .screens figure { margin: 0; } .screens .desktop { grid-column: 1 / -1; }
  .screens img { display: block; width: 100%; height: auto; }
  .screens figcaption { text-align: center; margin-top: 12px; color: var(--muted); font-size: .95rem; }
  .screens .glass { background: #1b1b20; border: 1px solid #4a4a55; padding: 10px; border-radius: 14px; }
  .screens .glass img { border-radius: 5px; }
  .screens .stand { width: 110px; height: 34px; margin: 0 auto; background: #34343c; }
  .screens .foot { width: 230px; max-width: 60%; height: 9px; margin: 0 auto; background: #4a4a55; border-radius: 9px 9px 3px 3px; }
  .screens .laptop .glass { margin: 0 6%; border-radius: 12px 12px 0 0; padding: 8px 8px 10px; }
  .screens .base { height: 13px; background: #4a4a55; border-radius: 3px 3px 14px 14px; }
  .screens .phone .glass { padding: 9px; border-radius: 28px; } .screens .phone .glass img { border-radius: 20px; }
  .screens a { display: block; position: relative; cursor: zoom-in; }
  .screens a::after { content: "🔍 Zoom"; position: absolute; right: 8px; bottom: 8px; padding: 3px 9px; border-radius: 999px;
                      background: rgba(0, 0, 0, .78); color: #fff; font-size: .8rem; }
  .screens a:focus-visible { outline: 3px solid #8b3dff; outline-offset: 3px; }
  .viewer { width: 100vw; height: 100vh; height: 100dvh; max-width: none; max-height: none; margin: 0; padding: 0; border: 0;
            background: #0b0b0d; color: #fff; }
  .viewer[open] { display: flex; flex-direction: column; } .viewer::backdrop { background: #000; }
  .viewer .tools { display: flex; align-items: center; gap: 8px; padding: 10px 12px; background: #1b1b20; }
  .viewer .tools b { flex: 1; min-width: 0; } .viewer output { min-width: 3.6em; text-align: center; }
  .viewer button { min-width: 44px; height: 44px; padding: 0 12px; border: 1px solid #4a4a55; border-radius: 10px; background: #2a2a31;
                   color: #fff; font: inherit; font-size: 1.05rem; cursor: pointer; }
  .viewer button:disabled { opacity: .4; cursor: default; }
  .viewer .view { flex: 1; overflow: auto; display: flex; cursor: grab; } .viewer .view.moving { cursor: grabbing; }
  .viewer .view img { display: block; flex: none; margin: auto; height: auto; max-width: none; user-select: none; }
  @media (max-width: 619px) { .screens { grid-template-columns: minmax(0, 1fr); gap: 26px; }
    .screens .phone { width: 230px; margin: 0 auto; } .screens .glass { padding: 6px; } .screens .stand { height: 22px; width: 70px; } }
</style>"""
# Without JavaScript the link simply opens the picture, which the browser can zoom by itself.
SCREENS_VIEWER = """<dialog class="viewer" aria-label="Picture, larger">
  <div class="tools"><b></b><button type="button" data-zoom="-1" aria-label="Zoom out">−</button><output>100%</output>
  <button type="button" data-zoom="1" aria-label="Zoom in">+</button><button type="button" data-close>Close</button></div>
  <div class="view" tabindex="0"><img alt="" draggable="false"></div>
</dialog>
<script>
(() => {
  const box = document.querySelector(".viewer"), view = box.querySelector(".view"), img = view.querySelector("img");
  const shown = box.querySelector("output"), [out, into] = box.querySelectorAll("[data-zoom]"), MAX = 6;
  let zoom = 1, fit = 1, hold = null, pinch = null;
  if (!box.showModal) return;
  const measure = () => { fit = Math.min(view.clientWidth / img.getAttribute("width"), view.clientHeight / img.getAttribute("height")); };
  function set(next, x = view.clientWidth / 2, y = view.clientHeight / 2) {      // keeps the point under the finger or pointer in place
    const frame = view.getBoundingClientRect(), before = img.getBoundingClientRect();
    const px = (frame.left + x - before.left) / before.width, py = (frame.top + y - before.top) / before.height;
    zoom = Math.min(MAX, Math.max(1, next));
    img.style.width = Math.floor(img.getAttribute("width") * fit * zoom) + "px";
    const after = img.getBoundingClientRect();
    if (before.width) { view.scrollLeft += after.left + px * after.width - frame.left - x; view.scrollTop += after.top + py * after.height - frame.top - y; }
    shown.textContent = Math.round(zoom * 100) + "%"; out.disabled = zoom <= 1; into.disabled = zoom >= MAX;
  }
  document.querySelectorAll(".screens a").forEach(a => a.addEventListener("click", e => {
    if (e.ctrlKey || e.metaKey || e.shiftKey) return;
    e.preventDefault();
    const small = a.querySelector("img");
    for (const name of ["width", "height", "alt", "src"]) img.setAttribute(name, small.getAttribute(name));
    box.querySelector("b").textContent = a.dataset.title;
    document.documentElement.style.overflow = "hidden";
    box.showModal(); measure(); set(1);
  }));
  box.addEventListener("close", () => { document.documentElement.style.overflow = ""; });
  box.querySelector("[data-close]").addEventListener("click", () => box.close());
  out.addEventListener("click", () => set(zoom / 1.5)); into.addEventListener("click", () => set(zoom * 1.5));
  addEventListener("resize", () => { if (box.open) { measure(); set(zoom); } });
  box.addEventListener("keydown", e => { if (e.key === "+" || e.key === "=") set(zoom * 1.5); else if (e.key === "-") set(zoom / 1.5); });
  const at = (x, y) => { const f = view.getBoundingClientRect(); return [x - f.left, y - f.top]; };
  view.addEventListener("wheel", e => { e.preventDefault(); set(zoom * Math.exp(-Math.max(-60, Math.min(60, e.deltaY)) / 300), ...at(e.clientX, e.clientY)); }, {passive: false});
  view.addEventListener("dblclick", e => set(zoom > 1 ? 1 : 2.5, ...at(e.clientX, e.clientY)));
  view.addEventListener("mousedown", e => { hold = [e.clientX + view.scrollLeft, e.clientY + view.scrollTop]; view.classList.add("moving"); e.preventDefault(); });
  addEventListener("mousemove", e => { if (hold) { view.scrollLeft = hold[0] - e.clientX; view.scrollTop = hold[1] - e.clientY; } });
  addEventListener("mouseup", () => { hold = null; view.classList.remove("moving"); });
  const apart = t => Math.hypot(t[0].clientX - t[1].clientX, t[0].clientY - t[1].clientY);
  view.addEventListener("touchstart", e => { if (e.touches.length === 2) pinch = [apart(e.touches), zoom]; }, {passive: true});
  view.addEventListener("touchmove", e => { if (!pinch || e.touches.length !== 2) return; e.preventDefault(); const t = e.touches;
    set(pinch[1] * apart(t) / pinch[0], ...at((t[0].clientX + t[1].clientX) / 2, (t[0].clientY + t[1].clientY) / 2)); }, {passive: false});
  view.addEventListener("touchend", e => { if (e.touches.length < 2) pinch = null; });
})();
</script>"""


def _screens() -> str:
    """How VIVID Business looks on a desktop, a laptop and a phone."""
    def screen(name: str, under: str, title: str, text: str) -> str:
        w, h, alt = SCREENS[name]
        url = f"/screens/{name}.webp?v={SCREENS_VERSION}"
        return (f'<figure class="{name}"><div class="glass"><a href="{url}" data-title="{title}"><img src="{url}" '
                f'width="{w}" height="{h}" alt="{alt}" loading="lazy"></a></div>{under}<figcaption><b>{title}</b><br>{text}</figcaption></figure>')
    return f"""{SCREENS_CSS}
<h2>See it on your desktop, laptop and phone</h2>
<p>Three teams, three kinds of work, one simple message: “week”. Tap any screen to look closer, then zoom in and out.</p>
<div class="screens">
{screen("desktop", '<div class="stand"></div><div class="foot"></div>', "Finance office, on a desktop", "The audit, the budget and payroll, with late work on top.")}
{screen("laptop", '<div class="base"></div>', "Shop owner, on a laptop", "Customers, deliveries and a new shop opening.")}
{screen("phone", "", "Teacher, on a phone", "Speech Day, mock exams and personal reminders.")}
</div>
<p class="muted">Real {BOT_NAME} pages, made from example messages. The names and work are examples.</p>
{SCREENS_VIEWER}"""


def business_page(plans: dict) -> str:
    biz = plans["business"]
    calls = [calls_feature(plans)] if biz.calls else []
    cards = lambda items: "\n".join(f'<li class="card"><h3>{t}</h3><p>{x}</p></li>' for t, x in items)
    main = f"""<h1>🏢 {BOT_NAME} Business</h1>
<p><b>Projects, tasks and follow-up for your whole team, inside WhatsApp.</b> For corporate institutions and their departments,
and for businesses of every size. <b>{biz.price_text}</b> for {biz.days} days covers up to <b>{biz.people} people</b>,
you included.</p>
{_wa_button(f"Get {biz.title} on WhatsApp", biz.title)}

<h2>Open WhatsApp. Your team is ready to work.</h2>
<p><b>No account to create. No password to remember. No login.</b> Your projects, tasks, deadlines and follow-up are ready
inside the app your staff already use every day. Send a message, and the work begins.</p>
<ul class="cards">
  <li class="card"><h3>📋 “new project Annual audit”</h3><p>Your board is ready, with To do, Doing and Done already set up.</p></li>
  <li class="card"><h3>📝 “add task draft the budget to Annual audit for Ama by Friday 5pm”</h3><p>Ama is told, and reminded when it's due.</p></li>
  <li class="card"><h3>📢 “remind staff to submit their reports tomorrow 8am”</h3><p>Everyone on the team gets it on their own WhatsApp.</p></li>
  <li class="card"><h3>📅 “week”</h3><p>The whole week in one table: projects, tasks and reminders under each day.</p></li>
  <li class="card"><h3>📊 “progress”</h3><p>How far each project is, what's late and who has too much to do.</p></li>
  <li class="card"><h3>🎙️ Or just say it</h3><p>Send a voice note, and VIVID turns your words into a reminder.</p></li>
</ul>
{_screens()}

<h2>Moving from another platform?</h2>
<p>Start with the project you're working on today. Name it, add its tasks and invite your staff. Each person joins with one tap,
with nothing to install and no new system to learn. From then on the work comes to them as WhatsApp messages, and {BOT_NAME}
reminds each person when their task is due.</p>

<h2>Plan and follow up work</h2>
<ul class="cards">
{cards(TEAM_FEATURES[:4] + calls + TEAM_FEATURES[4:])}
</ul>

<h2>Looks like this</h2>
<div class="chat" aria-label="Example of {BOT_NAME} Business in an office">
  <div class="you">Remind Kofi to submit the monthly report tomorrow 2pm</div>
  <div class="bot">✅ I'll remind <b>Kofi</b><br>📝 submit the monthly report<br>🕐 Tomorrow 2:00 PM</div>
  <div class="bot">✅ <b>Kofi</b> did it: submit the monthly report</div>
  <div class="you">board Annual audit</div>
  <div class="bot">📋 <b>Annual audit</b><br>▓▓▓░░░ 2 of 4 done<br><br>🔵 <b>To do</b> (1)<br><b>T4</b> 🔴 Send files to the auditors · Kofi · Fri 5:00 PM<br>
    🟡 <b>Doing</b> (1)<br><b>T2</b> Draft the budget report · Ama · ☑️ 1/3<br>🟢 <b>Done</b> (2)<br><b>T1</b> Collect the receipts · Yaw<br><b>T3</b> Book the meeting room · Kofi</div>
</div>

<h2>Who it's for</h2>
<ul class="cards">
  <li class="card"><h3>🏛️ Corporate institutions</h3><p>Finance, HR, administration, operations or sales: each department runs its projects, deadlines and reports on its own boards.</p></li>
  <li class="card"><h3>🎓 Schools, hospitals, churches and NGOs</h3><p>Events, rosters, meetings, renewals and reports, shared out and followed up.</p></li>
  <li class="card"><h3>🏪 Small and growing businesses</h3><p>Staff tasks and projects, plus the customer tools below.</p></li>
</ul>

<h2>For those who serve customers</h2>
<ul class="cards">
{cards(CUSTOMER_FEATURES)}
</ul>

<h2>For larger institutions</h2>
<p>Everyone pays the same price and gets the same tools, whatever their size. One subscription is one team of up to {biz.people}
people, so each department or unit takes its own: its head subscribes and adds the staff. Each team sees only its own projects,
and a person can be in one team at a time.</p>

<h2>Start in three steps</h2>
<ol class="steps">
  <li><b>Send “business”</b> to {BOT_NAME} on WhatsApp and tap <b>Get Business</b> to pay.</li>
  <li><b>Add your staff.</b> Send “add staff Ama 0241234567” and forward the invitation. Ama joins with one tap.</li>
  <li><b>Set the work.</b> Send “new project Annual audit” to start a board, and “remind Ama to…” or “remind staff to…”.
      Send “business” to add a callback, payment, delivery or order.</li>
</ol>

<h2>What you see, and what you don't</h2>
<p>Everyone in the team sees the projects and the tasks on them. You also see the reminders <b>you</b> set for staff and
whether they're done or missed. The same goes for the week table: your own reminders appear only on your page. You never see a staff member's own reminders,
notes or voice notes. Everyone chooses to join, and can leave at any time.</p>
<div class="cta">{_wa_button(f"Get {biz.title} on WhatsApp", biz.title)}</div>"""
    return layout(biz.title, main)


def how_it_works_page(trial_days: int = 0, business: bool = False) -> str:
    biz_card = ("""  <li class="card"><h3>business · add staff · tasks</h3><p>VIVID Business: your tools, your team and the tasks you set.</p></li>
  <li class="card"><h3>projects · my tasks · progress</h3><p>VIVID Business: your team's boards, what's yours to do, and how far each project is.</p></li>
""" if business else "")
    new_here = (f"New here? Your first <b>{trial_days} days are free</b>, with no payment needed. After that, "
                f"{BOT_NAME} sends you a link to subscribe with mobile money or card."
                if trial_days > 0 else
                f"New here? {BOT_NAME} sends you a link to subscribe with mobile money or card.")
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
  <li class="card"><h3>👥 One person</h3><p>Send “remind Kofi 0241234567 to pay rent Friday 6pm”{" (Nigerian numbers work too)" if nigeria_open() else ""} and forward the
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
  <li class="card"><h3>ghana{" · nigeria" if nigeria_open() else ""}</h3><p>Quick reminders: electricity top-up, rent, school fees, DStv / GOtv, {SUSU}, birthdays and more.</p></li>
{biz_card}  <li class="card"><h3>status</h3><p>Check your plan and when it ends.</p></li>
  <li class="card"><h3>renew · auto-renew on · auto-renew off</h3><p>Pay for the next period, or let your card renew it. Stop whenever you like.</p></li>
  <li class="card"><h3>transcribe</h3><p>Premium: turn voice notes and recordings into text (Twi translated into English), as PDF or Word.</p></li>
  <li class="card"><h3>premium</h3><p>See what Premium adds: unlimited SMS backup and the transcriber.</p></li>
  <li class="card"><h3>help</h3><p>Show the menu again.</p></li>
  <li class="card"><h3>delete my data</h3><p>Erase everything {BOT_NAME} holds about you.</p></li>
</ul>
{_cta()}"""
    return layout("How it works", main)


def _plan_card(plan, then: str, text: str = "Hi VIVID") -> str:
    items = "\n".join(f"    <li>{escape(f)}</li>" for f in plan.features)
    return f"""<div class="price">
  <p class="muted">{escape(plan.title)}</p>
  <p class="amount">{plan.price_text}</p>
  <p class="muted">for {plan.days} days{f", up to {plan.people} people" if plan.people > 1 else ""}</p>
  <ul>
{items}
  </ul><br>
  {_wa_button(f"Get {plan.name} on WhatsApp", text)}
  <p class="muted">{then}</p>
</div>"""


def pricing_page(plans: dict, premium_enabled: bool = True, trial_days: int = 0, naira_plans: dict | None = None) -> str:
    std, pre, biz = plans["standard"], plans["premium"], plans.get("business")
    trial = (f'<p class="trial-box">🎁 <b>{trial_days}-day free trial.</b> Message {BOT_NAME} on WhatsApp and '
             f"start straight away. No payment, no card. Subscribe when the trial ends.</p>"
             if trial_days > 0 else "")
    if premium_enabled:
        personal = f"""<div class="cards">
{_plan_card(std, f"Then reply <b>1</b> to {BOT_NAME}.")}
{_plan_card(pre, f"Then reply <b>2</b> to {BOT_NAME}.")}
</div>"""
        reply = f"reply <b>1</b> for {std.name} or <b>2</b> for {pre.name}"
        upgrade = f" Already on {std.name}? Send <b>premium</b> to upgrade."
    else:
        premium_items = "\n".join(f"    <li>{escape(f)}</li>" for f in pre.features)
        personal = f"""<style>
  .premium-info {{ margin-top: 1rem; background: var(--card); border: 1px solid var(--line); border-radius: 18px;
                  padding: .9rem 1.2rem; }}
  .premium-info summary {{ cursor: pointer; font-weight: 700; list-style-position: inside; }}
  .premium-info ul {{ margin: .75rem 0 .25rem; }}
</style>
{_plan_card(std, f"Then reply <b>1</b> to {BOT_NAME}.")}
<details class="premium-info">
  <summary>{escape(pre.title)}: {pre.price_text} for {pre.days} days</summary>
  <ul>
{premium_items}
  </ul>
</details>"""
        reply = f"reply <b>1</b> for {BOT_NAME} Personal"
        upgrade = ""
    business = team = ""
    if biz:
        business = f"""<h2 id="business">🏢 {BOT_NAME} Business</h2>
<p class="muted">For corporate institutions, departments and businesses of every size. <a href="/business">See what it does</a></p>
{_plan_card(biz, "Then tap <b>Get Business</b>.", biz.title)}"""
        reply += ", or send <b>business</b>"
        team = f"""<h2>How does the Business team work?</h2>
<p>One person pays {biz.price_text}, then adds up to {biz.people - 1} staff by WhatsApp number. Each person accepts once and
pays nothing. You can add or remove people at any time.</p>
<h2>What if our institution has more than {biz.people} people?</h2>
<p>Each department or unit takes its own subscription at the same price, with its own team and projects.</p>
<h2>Can I move from Personal to Business?</h2>
<p>Yes, at any time. The days you have left are turned into Business days of the same value and added on top.</p>
"""
    nigeria = (f"<h2>Can I pay from Nigeria?</h2>\n<p>{_nigeria_answer(naira_plans, premium_enabled)}</p>\n"
               if nigeria_open() else "")
    main = f"""<h1>Pricing</h1>
<p class="muted">{"Two products. " if biz else ""}No app, no contract.</p>
{trial}
<h2 id="personal">👤 {BOT_NAME} Personal</h2>
<p class="muted">For one person. <a href="/personal">See what it does</a></p>
{personal}
{business}
<h2>How do I pay?</h2>
<p>Message {BOT_NAME} on WhatsApp and {reply}. {BOT_NAME} sends you a secure Paystack link where you pay
with mobile money or card, and confirms on WhatsApp as soon as the payment goes through.{upgrade}</p>
{team}{nigeria}<h2>Can it renew by itself?</h2>
<p>Yes, if you choose it. {BOT_NAME} asks when you pay: <b>Auto-renew</b> takes the same amount from your card at the
end of each period until you stop it, and {BOT_NAME} messages you before every payment. <b>Pay once</b> never takes
anything again. Auto-renew works with cards only, because mobile money payments must be approved on your phone each
time.</p>
<h2>Can I stop?</h2>
<p>Yes. If you paid once, your plan simply ends on its last day unless you pay again, and {BOT_NAME} reminds you
before it does. If you chose auto-renew, send <b>auto-renew off</b> at any time: no more payments are taken and
your plan runs to its end date. You can also
<a href="/data-deletion">delete all your data</a> at any time.</p>"""
    return layout("Pricing", main)
