"""Public pages Meta asks for before an app can be published (privacy policy, terms of service,
data-deletion instructions), plus the shared layout the website uses too."""

import os
from html import escape

from . import BOT_NAME, PRODUCT_NAME, chat_widget
from .countries import nigeria_open

UPDATED = "25 December 2026"
DEFAULT_CONTACT_EMAIL = "vividreminders@gmail.com"
show_business = True   # VIVID Business is on sale: its page is in the menu
show_calls = False     # reminders by phone call are switched on
show_chat = False  # set by create_app when Kuu can answer


def contact_email() -> str:
    """Company email shown on the site. CONTACT_EMAIL on Render overrides it (e.g. after buying the domain)."""
    return os.environ.get("CONTACT_EMAIL", "").strip() or DEFAULT_CONTACT_EMAIL


def _contact_line() -> str:
    email = contact_email()
    whatsapp = f"send a WhatsApp message to {BOT_NAME}"
    if email:
        return f'{whatsapp}, or email <a href="mailto:{escape(email)}">{escape(email)}</a>'
    return whatsapp


# Shared look for every public page (website and legal pages). Colours come from the VIVID logo.
CSS = """
  :root { --bg: #ffffff; --fg: #1d1d1f; --muted: #5f5f66; --card: #f5f5f7; --line: #e4e4e8;
          --link: #6b2bd9; --wa: #1f9d55; --grad: linear-gradient(120deg, #ff8a00, #ff2d7a 40%, #8b3dff 70%, #1fa2ff); }
  @media (prefers-color-scheme: dark) {
    :root { --bg: #0b0b0d; --fg: #f2f2f4; --muted: #a8a8b3; --card: #17171b; --line: #2a2a31; --link: #b79bff; }
  }
  * { box-sizing: border-box; }
  body { font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif; margin: 0; line-height: 1.6;
         color: var(--fg); background: var(--bg); }
  a { color: var(--link); }
  .wrap { max-width: 760px; margin: 0 auto; padding: 0 16px; }
  header.top { background: #000; }
  header.top .wrap { display: flex; align-items: center; justify-content: space-between; gap: 12px;
                     padding-top: 10px; padding-bottom: 10px; flex-wrap: wrap; }
  header.top .brand { display: flex; align-items: center; gap: 10px; color: #fff; text-decoration: none;
                      font-weight: 700; letter-spacing: .12em; }
  header.top .brand img { width: 36px; height: 36px; border-radius: 8px; }
  header.top nav a { color: #e8e8ee; text-decoration: none; margin-left: 14px; font-size: .95rem; }
  header.top nav a:first-child { margin-left: 0; }
  header.top nav a:hover { color: #fff; text-decoration: underline; }
  main { padding: 24px 0 48px; }
  h1 { font-size: 1.8rem; line-height: 1.25; margin: 0 0 .25rem; }
  h2 { font-size: 1.2rem; margin-top: 2rem; }
  .updated, .muted { color: var(--muted); }
  .hero { background: #000; color: #fff; text-align: center; padding: 32px 0 40px; }
  .hero .welcome { display: grid; grid-template-columns: 46% 1fr; gap: 20px 24px; align-items: center; }
  .hero .kuu { width: 100%; height: auto; display: block; border-radius: 18px; }
  .hero .pitch { grid-column: 1 / -1; }
  .hero .says { position: relative; margin: 0; padding: 12px 14px; border-radius: 18px; background: #fff; color: #1d1d1f;
                text-align: left; line-height: 1.3; font-size: clamp(1.05rem, 4.6vw, 1.5rem); font-weight: 600; }
  .hero .says b { color: #a3127a; }
  .hero .says::before { content: ""; position: absolute; right: 100%; top: 18px; border: 9px solid transparent;
                        border-right: 16px solid #fff; border-left: 0; }
  @media (min-width: 720px) {
    .hero .welcome { grid-template-columns: 330px 1fr; gap: 18px 36px; text-align: left; max-width: 860px; }
    .hero .kuu { grid-row: 1 / 3; } .hero .pitch { grid-column: 2; align-self: start; }
    .hero .says { align-self: end; justify-self: start; padding: 14px 20px; } .hero .pitch p { margin-left: 0; }
  }
  .hero h1 { font-size: 2rem; margin-top: 8px; }
  .hero p { color: #d6d6de; font-size: 1.1rem; max-width: 34em; margin: .5rem auto 1.25rem; }
  .grad { background: var(--grad); -webkit-background-clip: text; background-clip: text; color: transparent; }
  .btn { display: inline-block; padding: 14px 22px; border-radius: 999px; font-weight: 700; text-decoration: none;
         font-size: 1.05rem; }
  .btn-wa { background: var(--wa); color: #fff; }
  .btn-wa:hover { filter: brightness(1.1); }
  .btn-ghost { color: inherit; border: 1px solid var(--line); margin-left: 8px; }
  .hero .btn-ghost { border-color: #444; color: #fff; }
  .hero .btn { margin-top: 8px; }
  .hero .trial { font-size: 1rem; color: #ffd76a; margin-top: 1rem; }
  .trial-box { background: var(--card); border: 1px solid var(--line); border-left: 4px solid #ff8a00;
               border-radius: 12px; padding: 12px 16px; }
  .cards { display: grid; grid-template-columns: 1fr; gap: 12px; padding: 0; list-style: none; }
  @media (min-width: 620px) { .cards { grid-template-columns: 1fr 1fr; } .hero h1 { font-size: 2.4rem; } }
  .card { background: var(--card); border: 1px solid var(--line); border-radius: 14px; padding: 16px; }
  .card h3 { margin: 0 0 .25rem; font-size: 1.05rem; }
  .card p { margin: 0; color: var(--muted); }
  .steps { padding-left: 1.2rem; } .steps li { margin-bottom: .9rem; }
  .chat { background: var(--card); border: 1px solid var(--line); border-radius: 14px; padding: 12px 14px;
          font-size: .95rem; }
  .chat .you, .chat .bot { padding: 8px 12px; border-radius: 12px; margin: 6px 0; max-width: 88%; }
  .chat .you { background: #d9fdd3; color: #111; margin-left: auto; }
  .chat .bot { background: var(--bg); border: 1px solid var(--line); }
  .chat .you + .you, .chat .bot + .bot { margin-top: 2px; }
  .pill { display: inline-block; margin-top: 6px; padding: 4px 10px; border: 1px solid var(--line);
          border-radius: 999px; font-size: .85rem; color: #1a8cff; background: var(--card); }
  .tag { display: inline-block; vertical-align: middle; margin-left: .4rem; padding: 2px 10px; border-radius: 999px;
         font-size: .8rem; font-weight: 700; color: #fff; background: linear-gradient(90deg, #7b3fe4, #b0409c); }
  .price { text-align: center; background: var(--card); border: 1px solid var(--line); border-radius: 18px;
           padding: 24px 16px; margin: 1.5rem 0; }
  .price .amount { font-size: 2.6rem; font-weight: 800; margin: 0; }
  .price ul { text-align: left; display: inline-block; margin: 1rem 0 1.25rem; }
  .cta { text-align: center; margin: 2.5rem 0 0; }
  .qr { display: flex; flex-direction: column; align-items: center; gap: 8px; margin-top: 1.5rem; }
  .qr img { width: 180px; height: 180px; background: #fff; border-radius: 12px; padding: 6px;
            border: 1px solid var(--line); }
  .qr p { margin: 0; color: var(--muted); font-size: .95rem; }
  .qr p b { color: var(--fg); }
  footer { border-top: 1px solid var(--line); padding: 20px 0 32px; font-size: .9rem; color: var(--muted); }
  footer a { margin-right: 1rem; display: inline-block; margin-bottom: 6px; }
"""


def _base_url() -> str:
    """Full address of the site (PUBLIC_BASE_URL), so link previews on WhatsApp can find the logo."""
    return os.environ.get("PUBLIC_BASE_URL", "").strip().rstrip("/")


def layout(title: str, main: str, hero: str = "") -> str:
    """Wraps a page in the shared header, footer and styles. `hero` is an optional full-width black band."""
    business = '<a href="/business">Business</a>' if show_business else ""
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)} · {BOT_NAME}</title>
<meta name="description" content="{BOT_NAME} reminds you on WhatsApp at exactly the right time, by text or voice note. {_where()}">
<link rel="icon" type="image/png" href="/logo-64.png">
<meta property="og:title" content="{BOT_NAME} · {PRODUCT_NAME}">
<meta property="og:description" content="WhatsApp reminders by text or voice note. {_where()}">
<meta property="og:image" content="{escape(_base_url())}/logo-256.png">
<style>{CSS}{chat_widget.CSS if show_chat else ""}</style></head><body>
<header class="top"><div class="wrap">
  <a class="brand" href="/"><img src="/logo-64.png" alt="" width="36" height="36">{BOT_NAME}</a>
  <nav><a href="/personal">Personal</a>{business}<a href="/how-it-works">How it works</a><a href="/pricing">Pricing</a></nav>
</div></header>
{hero}
<main><div class="wrap">
{main}
</div></main>
<footer><div class="wrap">
  <a href="/">Home</a><a href="/personal">{BOT_NAME} Personal</a>{business.replace("Business", BOT_NAME + " Business")}<a href="/how-it-works">How it works</a><a href="/pricing">Pricing</a>
  <a href="/privacy">Privacy policy</a><a href="/terms">Terms of service</a><a href="/data-deletion">Delete your data</a>
  <div>Contact: <a href="mailto:{escape(contact_email())}">{escape(contact_email())}</a></div>
  <div>© {UPDATED[-4:]} {PRODUCT_NAME}</div>
</div></footer>{chat_widget.HTML if show_chat else ""}
</body></html>"""


def _page(title: str, body: str) -> str:
    return layout(title, f"""<h1>{escape(title)}</h1>
<p class="updated">{BOT_NAME} ({PRODUCT_NAME}) · Last updated {UPDATED}</p>
{body}""")


def privacy_page() -> str:
    calls = (" If you choose a phone call, Google turns the reminder into speech and Arkesel rings your number and plays it. "
             "We keep a record of each call and whether it was answered, not its sound. Anyone who picks up your phone will hear it."
             if show_calls else "")
    return _page("Privacy policy", f"""
<p>{BOT_NAME} is a WhatsApp reminder assistant. This page explains what we collect, why, and how you can delete it.</p>

<h2>What we collect</h2>
<ul>
  <li><b>Your WhatsApp number and profile name</b>, to know who a reminder belongs to and reply to you.</li>
  <li><b>Your reminders</b>: the messages you send (what, when, who) and the vivid description, as text or voice notes.</li>
  <li><b>Voice notes</b> you send as reminders, so we can play them back to you at the right time.</li>
  <li><b>Sticky notes and transcripts</b> you ask us to keep, including translations and study notes.</li>
  <li><b>Photos and recordings</b> you send for {BOT_NAME} to read or transcribe. We keep the reminders or the
      transcript that come out of them, not the photo or recording itself.</li>
  <li><b>Your settings</b>, such as your sticky-note theme and morning brief.</li>
  <li><b>Delivery and status information</b>: whether a reminder was delivered, read, marked Done or Missed.</li>
  <li><b>Subscription and payment records</b>: a payment reference and the dates your subscription is active.
      We never see or store your card number or mobile-money details; the payment provider handles those.
      If you choose auto-renew, Paystack gives us a code that lets us charge that card for your plan, and we keep it
      with the card's type and last four digits until you switch auto-renew off or delete your data.</li>
  <li><b>Numbers you share with us</b>: when you set a reminder for someone else, add someone to a group,
      invite a friend or buy a gift, we keep the number you give. {BOT_NAME} never messages that person
      until they contact {BOT_NAME} themselves (for reminders and groups, by sending the code you forwarded),
      and they can reply <b>stop others</b> at any time to stop all reminders set by other people.</li>
</ul>

<h2>Teams on {BOT_NAME} Business</h2>
<p>If someone adds you to their team, we keep your number and the name they gave you, and they see that you're in the
team. They see the reminders they set for you and whether each is upcoming, done or missed. They <b>can't</b> see
your own reminders, notes, voice notes or transcripts. You can leave at any time by sending <b>leave team</b>.</p>
<p>Projects are shared: everyone in the team sees the tasks on them, who has each one, and the comments. If you leave the team,
what you wrote there stays with it. If you delete your data, your comments are deleted and your name comes off the tasks; if
the owner deletes theirs, the projects are deleted.</p>
<p>The week table is a web page with a secret link that we send only to you on WhatsApp. It shows the team's projects and tasks,
and the reminders that are for you or that you set. Anyone who has the link can see it, so please don't forward it. It stops working 30 days after
we last sent it, when you leave the team, or when you send <b>new page link</b> to replace it.</p>
<p>Details a business writes in its reminders and projects, such as a customer's name or what they owe, are kept like any other
entry. {BOT_NAME} never contacts those customers.</p>

<h2>Kuu, the website chatbot</h2>
<p>When you ask Kuu a question on our website, your question and the last few messages of that chat are sent to
Anthropic (Claude) to write the answer. We don't save the chat; it disappears when you leave or reload the page. To stop misuse,
we count questions per internet address, in memory only, for up to a day. Please don't share private details with Kuu.</p>

<h2>How we use it</h2>
<p>Only to run the reminder service: understand your reminder, send it to you on time on WhatsApp
(or by SMS if you choose it or WhatsApp can't reach your phone{", or by phone call if you choose that" if show_calls else ""}), and manage your subscription. We do not sell your data
or use it for advertising.</p>

<h2>Services that process your data for us</h2>
<ul>
  <li><b>Meta (WhatsApp)</b> carries the messages between you and {BOT_NAME}.</li>
  <li><b>Anthropic (Claude)</b> reads the text of your messages to find the time and write reminders and notes,
      reads the photos you send to find dates, and writes translations and study notes. It also answers questions put to Kuu
      on the website.</li>
  <li><b>OpenAI</b> turns the voice notes and recordings you send into text, so {BOT_NAME} can tell whether you want
      a reminder or a note, and for the Premium transcriber.</li>
  <li><b>GhanaNLP (Khaya)</b> does the same when you speak Twi.</li>
  <li><b>Arkesel</b> receives your number and the reminder text to send an SMS when you choose one or WhatsApp can't reach your phone.{calls}</li>
  <li><b>Paystack</b> processes subscription payments.</li>
  <li><b>Render</b> hosts the {BOT_NAME} server and its storage.</li>
</ul>

<h2>How long we keep it</h2>
<p>Your reminders, voice notes, sticky notes and transcripts are kept while you use {BOT_NAME}, so you can see your Done, Missed and
Upcoming list. You can delete everything at any time (see below). Payment references are kept for our
accounting records.</p>

<h2>Deleting your data</h2>
<p>Send <b>delete my data</b> to {BOT_NAME} on WhatsApp and confirm with <b>DELETE ALL</b>. This removes your
profile, all reminders (including ones you set for others), groups, sticky notes, transcripts and all saved voice notes straight away. Details: <a href="/data-deletion">Delete your data</a>.
We keep only a scrambled code made from your number, used for one thing: making sure the free trial is
used once per number.</p>

<h2>Contact</h2>
<p>For any privacy question, {_contact_line()}.</p>
""")


def _where() -> str:
    return "For Ghana and Nigeria." if nigeria_open() else "Made in Ghana."


def terms_page(naira: bool = False) -> str:
    prices = "in Ghana cedis (GHS), or in naira (₦) for Nigerian numbers" if naira else "in Ghana cedis (GHS)"
    example = "" if naira or not nigeria_open() else ", such as Nigeria"
    return _page("Terms of service", f"""
<p>By using {BOT_NAME} you agree to these terms.</p>
<h2>The service</h2>
<p>{BOT_NAME} sends you reminders you create on WhatsApp, at the time you choose. On Ghana numbers it also
uses SMS when WhatsApp can't reach your phone. You need an active {PRODUCT_NAME} subscription, a free trial or a gift
to set reminders. People you set reminders for don't need one.</p>
<h2>Reminders are a help, not a guarantee</h2>
<p>We work to deliver every reminder on time, but delivery depends on WhatsApp, mobile networks and your
phone. Do not rely on {BOT_NAME} alone for anything where a missed reminder could cause harm, such as
critical medication timing or emergencies.</p>
<h2>Your content</h2>
<p>You are responsible for the reminders and voice notes you send. Don't use {BOT_NAME} to store anything
unlawful or to harass anyone. Only set reminders for people who know you and are happy to get them; they can
stop them at any time by sending <b>stop others</b>.</p>
<h2>Automatic text can be wrong</h2>
<p>{BOT_NAME} uses AI to read photos, transcribe and translate recordings, and write study notes. Check dates,
names and figures before you rely on them.</p>
<h2>Subscriptions</h2>
<p>A subscription gives access for the period shown when you pay. If you paid once, it ends by itself
unless you pay again.</p>
<p>Prices are {prices}. If you pay with a card from another country{example}, your bank converts
the amount and may add its own charges.</p>
<h2>{BOT_NAME} Business</h2>
<p>A {BOT_NAME} Business plan covers the person who pays and the staff they add, up to the number shown when you pay. Only
add people who work with you. Each person has to accept before they join, and can leave at any time. When the plan ends,
the team's free access ends with it; everyone keeps their own reminders and notes. If you move from {BOT_NAME} Personal, the
days you have left are turned into Business days of the same value.</p>
<p>If you record customers' names, numbers or debts, you are responsible for having a good reason to keep them.</p>
<h2>Auto-renew</h2>
<p>Auto-renew is optional and works with cards only. If you choose it when you pay, you allow us to take the same price
from that card for each new period, shortly before the current one ends, until you stop it. We message you before every
payment. To stop, send <b>auto-renew off</b> to {BOT_NAME} on WhatsApp before the payment is taken; your plan then runs to
its end date. If the price or length of your plan changes, auto-renew is switched off and you choose again. If a payment
fails, we may try up to three times over the following days.</p>
<h2>Changes</h2>
<p>We may update these terms; the date at the top shows the latest version.</p>
<h2>Contact</h2>
<p>To contact us, {_contact_line()}.</p>
""")


def data_deletion_page() -> str:
    return _page("Delete your data", f"""
<p>You can delete everything {BOT_NAME} holds about you, at any time, from WhatsApp:</p>
<ol>
  <li>Send <b>delete my data</b> to {BOT_NAME}.</li>
  <li>{BOT_NAME} explains what will be deleted. Reply <b>DELETE ALL</b> to confirm.</li>
  <li>Your profile, all reminders (upcoming and past, including ones you set for others), groups, sticky notes,
      transcripts and all saved voice notes are deleted immediately, and {BOT_NAME} confirms on WhatsApp.</li>
</ol>
<p>Payment references are kept for accounting records. If you can't use WhatsApp, {_contact_line()} and we
will delete your data for you.</p>
""")
