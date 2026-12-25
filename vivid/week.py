"""The week at a glance for VIVID Business: seven days with each day's projects, tasks and reminders.

It is shown three ways: a private page (dates across the top on a computer, one day under another on a
phone), a picture on WhatsApp, and that picture again each morning so the plan is the newest message.

The page opens with a secret link, one per person, that stops working 30 days after VIVID last sent it.
It is read-only. Everyone in the team sees the projects and tasks; reminders are shown only to the person
who gets them or who set them.
"""

import io
import logging
import re
import secrets
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from html import escape

from PIL import Image, ImageDraw

from . import BOT_NAME
from .calendar_card import BACKDROP, DAY_COLOURS, INK, MUTED, PAPER, _fit, _font, _shade, _tint
from .db import iso, parse_iso, utcnow
from .repeat import next_occurrence
from .stickynote import BOLD, REGULAR

log = logging.getLogger(__name__)

DAYS = 7
LINK_LIFE = timedelta(days=30)
MISSED_SHOWN = timedelta(days=7)
MAX_WEEKS_AWAY = 104
SHOW_WORDS = {"week": 0, "this week": 0, "week table": 0, "our week": 0, "week plan": 0, "work plan": 0, "dashboard": 0,
              "business page": 0, "open page": 0, "my page": 0, "last week": -1, "next week": 1}
NEW_LINK_WORDS = {"new page link", "reset page link", "change page link"}
OFF_WORDS = {"week off", "stop week", "stop week table"}
ON_WORDS = {"week on"}
# Questions only: "Give Ama the audit file next week" and "Show the client the house" are reminders.
ASKING = (r"^(?:so\s+|and\s+|please\s+|pls\s+)?(?:(?:can|could)\s+you\s+)?(?:what|what's|whats|which|how|how's|where|where's|when|did|is|are|"
          r"recall|bring\s+back|status\s+of|(?:any\s+)?update\s+on|show\s+(?:me|us|my|our|last|this|next|everything|all))\b")
WEEK_QUESTION = re.compile(ASKING + r".*\b(last|this|next)\s+week\b", re.I | re.S)
PROJECT_QUESTION = re.compile(ASKING, re.I)
ABOUT_WORK = re.compile(r"\b(?:project|happened|happening|going|doing|far|status|update|progress|stand|with|about|on|back|we|due|done|when)\b", re.I)
OTHER_THINGS = re.compile(r"\b(?:notes?|transcripts?|remind)\b", re.I)
COMMON = {"the", "and", "for", "our", "new", "project", "projects", "work", "plan", "of", "to", "in", "on", "with", "about",
          "what", "how", "is", "last", "this", "next", "week", "year", "month", "team", "happened", "going", "status", "update"}


@dataclass
class Item:
    kind: str            # project | task | reminder
    text: str
    day: date | None = None
    time: str = ""
    who: str = ""
    state: str = ""      # done | late | missed
    ref: str = ""        # "T4"
    project: str = ""
    order: str = ""

    @property
    def label(self) -> str:
        return f"{self.ref} {self.text}".strip()

    @property
    def detail(self) -> str:
        return " · ".join(b for b in (self.time, self.who) if b)


@dataclass
class Table:
    start: date
    today: date
    days: dict[date, list[Item]]
    late: list[Item] = field(default_factory=list)
    undated: list[Item] = field(default_factory=list)
    projects: list[tuple[str, int, int]] = field(default_factory=list)     # name, tasks done, all tasks

    @property
    def end(self) -> date:
        return self.start + timedelta(days=DAYS - 1)

    @property
    def title(self) -> str:
        year = f" {self.end.year}" if self.end.year != self.today.year else ""
        return f"{self.start.day} {self.start:%b} to {self.end.day} {self.end:%b}{year}"

    def count(self, kind: str) -> int:
        return sum(i.kind == kind and i.state != "done" for items in self.days.values() for i in items)

    @property
    def empty(self) -> bool:
        return not (self.late or self.undated or self.projects or any(self.days.values()))


def _clock(when: datetime) -> str:
    return f"{when.hour % 12 or 12}:{when:%M} {'AM' if when.hour < 12 else 'PM'}"


class WeekTable:
    def __init__(self, bot, base_url: str = "", template: str = ""):
        self.bot, self.db, self.base_url, self.template = bot, bot.db, base_url.rstrip("/"), template

    def _has_access(self, phone: str) -> bool:
        user = self.db.get_user(phone)
        return bool(user and self.bot.is_subscribed(user) and self.bot.team.board.space(phone))

    # ---- what's in the week ----
    def table(self, phone: str, start: date | None = None) -> Table:
        """Call inside bot._as(phone), so the days follow that person's clock."""
        board, tz, now = self.bot.team.board, self.bot.tz, utcnow()
        today = self.bot.now_local().date()
        start = start or today
        t = Table(start, today, {start + timedelta(days=n): [] for n in range(DAYS)})
        owner = board.space(phone)
        people = board.people(owner) if owner else {}

        def put(item: Item, when: datetime | None) -> None:
            if when:
                local = when.astimezone(tz)
                item.day, item.order = local.date(), local.isoformat()
            if item.day in t.days:
                t.days[item.day].append(item)

        for project in self.db.projects(owner) if owner else []:
            cards = self.db.cards(project["id"])
            t.projects.append((project["name"], sum(c["stage"] == "done" for c in cards), len(cards)))
            put(Item("project", f"{project['name']} started"), parse_iso(project["created_at"]))
            for c in cards:
                due, done = parse_iso(c["due_at"]), c["stage"] == "done"
                late = bool(due and due < now and not done)
                item = Item("task", c["title"], ref=f"T{c['number']}", who=people.get(c["assignee"] or "", ""),
                            project=project["name"], state="done" if done else "late" if late else "",
                            time=_clock(due.astimezone(tz)) if due else "")
                put(item, due or (parse_iso(c["done_at"]) if done else None))
                if late:
                    t.late.append(item)
                elif not due and not done:
                    t.undated.append(item)
        self._reminders(phone, t, people, put, now)
        for items in t.days.values():
            items.sort(key=lambda i: (i.kind != "project", i.order))
        t.late.sort(key=lambda i: i.order)
        return t

    def _reminders(self, phone: str, t: Table, people: dict, put, now: datetime) -> None:
        tz = self.bot.tz
        midnight = datetime.combine(t.start, datetime.min.time(), tzinfo=tz)
        until = midnight + timedelta(days=DAYS)
        same: dict[tuple, Item] = {}         # "remind staff to ..." is one line, not one per person
        for r in self.db.week_reminders(phone, min(midnight, now - MISSED_SHOWN), until):
            due = parse_iso(r["due_at"])
            state = {"done": "done", "missed": "missed"}.get(r["outcome"] or "", "")
            who = "" if r["phone"] == phone else self._name_for(phone, r["phone"], people)
            key = (r["task"], r["due_at"], state)
            if who and key in same:
                same[key].who += f", {who}"
                continue
            item = Item("reminder", r["task"], who=who, state=state, time=_clock(due.astimezone(tz)))
            if who:
                same[key] = item
            put(item, due)
            if state == "missed" and due >= now - MISSED_SHOWN:
                item.day, item.order = due.astimezone(tz).date(), due.isoformat()
                t.late.append(item)
            following = due.astimezone(tz) if r["status"] == "pending" else None
            while following and (following := next_occurrence(following, r["repeat"])) and following < until:
                put(Item("reminder", r["task"], who=who, time=_clock(following)), following)

    def _name_for(self, owner: str, phone: str, people: dict) -> str:
        known = people.get(phone) or (self.db.circle_member(owner, member=phone) or {}).get("label")
        return known or "Someone else"

    # ---- the private link ----
    def link(self, phone: str, fresh: bool = False) -> str:
        """This person's page. Sending it again gives it another 30 days; `fresh` stops the old one."""
        if not self.base_url:
            return ""
        user = self.db.get_user(phone) or {}
        token = user.get("page_token")
        if fresh or not token or self._expired(user):
            token = secrets.token_urlsafe(24)
        self.db.set_page(phone, token, utcnow())
        return f"{self.base_url}/w/{token}"

    @staticmethod
    def _expired(user: dict) -> bool:
        sent = parse_iso(user.get("page_at"))
        return sent is None or utcnow() - sent > LINK_LIFE

    def page(self, token: str, start_text: str = "") -> str | None:
        """The page for this link, or None if it isn't (or is no longer) a good one."""
        user = self.db.user_by_page(token) if token else None
        if not user or self._expired(user) or not self._has_access(user["phone"]):
            return None
        with self.bot._as(user["phone"]):
            today, start = self.bot.now_local().date(), None
            try:
                start = date.fromisoformat(start_text)
                if abs((start - today).days) > MAX_WEEKS_AWAY * DAYS:
                    start = None
            except ValueError:
                pass
            return render_page(self.table(user["phone"], start), token)

    # ---- WhatsApp ----
    def summary(self, t: Table) -> str:
        def some(n: int, word: str) -> str:
            return f"{n} {word}{'' if n == 1 else 's'}"
        bits = [f"⚠️ {len(t.late)} late"] if t.late else []
        bits += [some(t.count(k), k) for k in ("task", "reminder") if t.count(k)]
        return " · ".join(bits) or "Nothing set for these days"

    def send(self, phone: str, weeks: int = 0, morning: bool = False) -> None:
        today = self.bot.now_local().date()
        t = self.table(phone, today + timedelta(days=DAYS * weeks))
        hello = "🌅 *Good morning!* Your week" if morning else "📅 *Your week*"
        text = f"{hello}, {t.title}\n{self.summary(t)}"
        url = self.link(phone)
        if url and weeks:
            url += f"?from={t.start.isoformat()}"
        media = self.bot.wa.upload_media(render_picture(t), "image/png", filename="vivid-week.png")
        if url:
            self.bot.wa.send_link(phone, text + "\n\n_The page is private to you, so please don't forward it._",
                                  "Open the full table", url, image_id=media)
        else:
            self.bot.wa.send_image(phone, media, text)

    def handle(self, phone: str, command: str) -> bool:
        """The set commands: "week", "last week", "next week", "week off"..."""
        command = command.strip(" .!?")
        known = command in SHOW_WORDS or command in NEW_LINK_WORDS | OFF_WORDS | ON_WORDS
        if not known or not self._has_access(phone):
            return False
        if command in SHOW_WORDS:
            self.send(phone, SHOW_WORDS[command])
        elif command in NEW_LINK_WORDS:
            url = self.link(phone, fresh=True)
            self.bot.say(phone, f"🔑 The old link has stopped working. Your new page:\n{url}" if url
                         else "📅 Send *week* to see your table.")
        else:
            off = command in OFF_WORDS
            self.db.set_user_field(phone, "week_off", 1 if off else None)
            self.bot.say(phone, "📅 I won't send your week each morning. Send *week* any time to see it, or *week on* to have it back."
                         if off else "📅 I'll send your week each morning.")
        return True

    def ask(self, phone: str, text: str) -> bool:
        """Plain questions: "what did we do last week?", "what happened with the audit?"."""
        if OTHER_THINGS.search(text) or len(text) > 200 or not PROJECT_QUESTION.match(text) or not self._has_access(phone):
            return False
        if match := WEEK_QUESTION.match(text):
            self.send(phone, {"last": -1, "this": 0, "next": 1}[match.group(1).lower()])
            return True
        if not ABOUT_WORK.search(text):
            return False
        board = self.bot.team.board
        owner = board.space(phone)
        words = _words(text)
        scores = [(len(words & _words(p["name"])), p) for p in self.db.projects(owner)]
        best = max((s for s, _ in scores), default=0)
        found = [p for s, p in scores if s == best and s]
        if not found:
            return False
        if len(found) == 1:
            board.show_board(phone, owner, found[0])
        else:
            self.bot.wa.send_list(phone, "📋 Which project do you mean?", "Pick a project",
                                  [(f"bd:board:{p['id']}", p["name"], "") for p in found], section="Projects")
        return True

    # ---- each morning ----
    def run(self) -> int:
        """6-9am, once a day, for everyone with Business who hasn't sent "week off"."""
        return sum(self._morning(user) for user in self.db.week_people(self.bot.owner_numbers))

    def _morning(self, user: dict) -> int:
        phone = user["phone"]
        with self.bot._as(phone):
            now = self.bot.now_local()
            if not 6 <= now.hour < 9 or user.get("week_date") == now.date().isoformat() or not self._has_access(phone):
                return 0
            open_window = self.bot._in_window(phone)
            if not open_window and not self.template:
                return 0                     # they may still write before 9
            self.db.set_user_field(phone, "week_date", now.date().isoformat())
            try:
                t = self.table(phone)
                if t.empty:
                    return 0
                if open_window:
                    self.send(phone, morning=True)
                else:
                    self.bot.wa.send_template(phone, self.template, self.bot.template_lang, [self.summary(t)],
                                              button_payloads=["wk:show"])
                return 1
            except Exception:
                log.exception("Could not send someone their week")
        return 0


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"\w+", text.lower()) if len(w) > 2} - COMMON


# ------------------------------------------------------------------ the picture
KIND_COLOURS = {"project": (123, 63, 228), "task": (30, 116, 210), "reminder": (176, 112, 0)}
LATE = (198, 40, 40)
DONE = (46, 125, 50)
W, PAD, DATE_W, ROW = 1080, 40, 150, 62
PER_DAY, LATE_SHOWN = 6, 5


def _plain(text: str) -> str:
    """The font has no emoji."""
    return " ".join("".join(c for c in text if ord(c) < 0x2000 or c in "–—‘’“”•…").split())


def render_picture(t: Table) -> bytes:
    """One day under another, so it can be read on a phone."""
    late = t.late[:LATE_SHOWN]
    heights = [max(1, min(len(items), PER_DAY) + (len(items) > PER_DAY)) * ROW + 28 for items in t.days.values()]
    late_h = (len(late) + (len(t.late) > len(late))) * ROW + 84 if late else 0
    height = 230 + late_h + sum(heights) + 10 * DAYS + 20
    img = Image.new("RGB", (W, height), BACKDROP)
    d = ImageDraw.Draw(img)
    d.text((PAD, 34), f"{BOT_NAME} Business", font=_font(BOLD, 34), fill=MUTED)
    d.text((PAD, 78), t.title, font=_font(BOLD, 58), fill=INK)
    x = PAD
    for kind, name in (("project", "Project"), ("task", "Task"), ("reminder", "Reminder")):
        d.ellipse((x, 172, x + 22, 194), fill=KIND_COLOURS[kind])
        d.text((x + 32, 164), name, font=_font(REGULAR, 30), fill=INK)
        x += 70 + int(d.textlength(name, font=_font(REGULAR, 30)))
    y = 224

    def line(item: Item, x0: int, y0: int, dated: bool = False) -> None:
        colour = DONE if item.state == "done" else LATE if item.state else KIND_COLOURS[item.kind]
        d.ellipse((x0, y0 + 20, x0 + 20, y0 + 40), fill=colour)
        detail = _plain(item.detail)
        if dated and item.day:
            detail = f"{item.day.day} {item.day:%b}" + (f" · {_plain(item.who)}" if item.who else "")
        elif item.state:
            detail = f"{item.state} · {detail}" if detail else item.state
        detail, small = _fit(d, detail, REGULAR, 28, 330, min_size=24)
        width = d.textlength(detail, font=small)
        d.text((W - PAD - 24 - width, y0 + 14), detail, font=small, fill=_shade(colour) if item.state else MUTED)
        text, font = _fit(d, _plain(item.label), BOLD if item.kind == "project" else REGULAR, 34,
                          W - PAD - 24 - width - 24 - (x0 + 34), min_size=30)
        d.text((x0 + 34, y0 + 8), text, font=font, fill=MUTED if item.state == "done" else INK)

    if late:
        d.rounded_rectangle((PAD, y, W - PAD, y + late_h - 12), 20, fill=_tint(LATE, 0.1))
        d.text((PAD + 24, y + 14), "Late", font=_font(BOLD, 34), fill=LATE)
        yy = y + 60
        for item in late:
            line(item, PAD + 24, yy, dated=True)
            yy += ROW
        if len(t.late) > len(late):
            d.text((PAD + 58, yy + 10), f"+{len(t.late) - len(late)} more", font=_font(REGULAR, 28), fill=LATE)
        y += late_h
    for (day, items), h in zip(t.days.items(), heights):
        colour = DAY_COLOURS[day.weekday()]
        now = day == t.today
        d.rounded_rectangle((PAD, y, W - PAD, y + h), 20, fill=PAPER, outline=colour if now else None, width=5)
        d.rounded_rectangle((PAD, y, PAD + DATE_W, y + h), 20, fill=colour if now else _tint(colour, 0.16))
        ink = PAPER if now else _shade(colour)
        name, number = "TODAY" if now else f"{day:%a}".upper(), str(day.day)
        for text, font, dy in ((name, _font(BOLD, 24), 8), (number, _font(BOLD, 44), 32)):
            d.text((PAD + (DATE_W - d.textlength(text, font=font)) / 2, y + dy), text, font=font, fill=ink)
        yy = y + 14
        for item in items[:PER_DAY]:
            line(item, PAD + DATE_W + 24, yy)
            yy += ROW
        if len(items) > PER_DAY:
            d.text((PAD + DATE_W + 58, yy + 10), f"+{len(items) - PER_DAY} more", font=_font(REGULAR, 28), fill=MUTED)
        y += h + 10
    out = io.BytesIO()
    img.save(out, "PNG", optimize=True)
    return out.getvalue()


# ------------------------------------------------------------------ the page
CSS = """
:root{--bg:#f5f4f9;--card:#fff;--fg:#1d1d1f;--muted:#5f5f66;--line:#e2e0ea;--p:#f0e9fe;--pt:#55279f;--t:#e5f0fc;--tt:#0d4b8c;
--r:#fdf1d6;--rt:#714800;--late:#fde8e8;--latet:#a11c1c;--done:#e6f4e8;--donet:#1f6326;--now:#6b2bd9}
@media (prefers-color-scheme:dark){:root{--bg:#0e0e12;--card:#18181d;--fg:#f2f2f4;--muted:#a8a8b3;--line:#2c2c35;--p:#2f2150;--pt:#d6c3ff;
--t:#14304d;--tt:#b4d7fb;--r:#3d2e0c;--rt:#f7d58c;--late:#451a1a;--latet:#ffb9b9;--done:#17331b;--donet:#a9dcb0;--now:#9a6bf2}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.45 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
header{background:#000;color:#fff}.in{max-width:1500px;margin:0 auto;padding:12px 20px}
header .in{display:flex;align-items:center;gap:10px;font-weight:700;letter-spacing:.06em}header img{border-radius:7px}
.bar{display:flex;flex-wrap:wrap;align-items:center;gap:10px 16px;margin:8px 0 14px}h1{font-size:1.6rem;margin:0}h2{font-size:1.05rem;margin:22px 0 8px}
nav{display:flex;gap:6px;margin-left:auto}nav a,.add{border:1px solid var(--line);background:var(--card);color:var(--fg);padding:8px 12px;border-radius:8px;text-decoration:none}
.add{background:#1a7f45;border-color:#1a7f45;color:#fff}
.key span{display:inline-block;padding:2px 9px;border-radius:6px;margin-right:4px;font-size:.85rem}
.week{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));border:1px solid var(--line);border-radius:12px;overflow:hidden;background:var(--card)}
.day{border-left:1px solid var(--line);min-height:300px;padding:0 8px 10px}.day:first-child{border-left:0}
.day h3{margin:0 -8px 8px;padding:8px;font-size:.85rem;font-weight:500;color:var(--muted);border-bottom:1px solid var(--line)}
.day h3 b{display:block;font-size:1.6rem;line-height:1.1;color:var(--fg)}.day.now h3,.day.now h3 b{background:var(--now);color:#fff}
.it{display:block;padding:6px 8px;border-radius:7px;margin-bottom:6px;color:inherit;text-decoration:none;overflow-wrap:anywhere}
.it small{display:block;font-size:.8rem}a.it:hover{text-decoration:underline}
.project{background:var(--p);color:var(--pt);font-weight:600}.task{background:var(--t);color:var(--tt)}.reminder{background:var(--r);color:var(--rt)}
.is-late,.is-missed{background:var(--late);color:var(--latet)}.is-done{background:var(--done);color:var(--donet)}
.row{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:8px}.row .it{margin:0}
.box{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px 12px}.box small{color:var(--muted)}
.meter{height:6px;border-radius:3px;background:var(--line);margin-top:6px;overflow:hidden}.meter i{display:block;height:100%;background:#2e8b45}
.none,footer{color:var(--muted)}.day .none{display:none}footer{font-size:.85rem;padding:14px 0 28px}
@media (max-width:860px){.in{padding:12px 14px}nav{margin-left:0}.week{display:block}.day{border-left:0;border-top:1px solid var(--line);min-height:0;
display:grid;grid-template-columns:64px minmax(0,1fr);gap:0 10px;padding:0 10px 0 0}.day:first-child{border-top:0}
.day h3{margin:0;border:0;grid-row:1/span 60;text-align:center}.day .it{margin:8px 0 0}.day .it:last-child{margin-bottom:8px}.day .none{display:block;padding:14px 0}}
"""


def _shell(title: str, body: str, refresh: bool = False) -> str:
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow"><title>{escape(title)}</title>{'<meta http-equiv="refresh" content="120">' if refresh else ''}
<link rel="icon" type="image/png" href="/logo-64.png"><style>{CSS}</style></head><body>
<header><div class="in"><img src="/logo-64.png" alt="" width="30" height="30">{BOT_NAME} Business</div></header>
<main class="in">{body}</main></body></html>"""


def closed_page() -> str:
    from .site import whatsapp_link
    return _shell("This link has closed", f"""<h1>This link has closed</h1>
<p>Page links are private and last 30 days. Send <b>week</b> to {BOT_NAME} on WhatsApp for a new one.</p>
<p><a class="add" href="{escape(whatsapp_link('week'))}" rel="noopener noreferrer">Get a new link</a></p>""")


def render_page(t: Table, token: str) -> str:
    from .site import whatsapp_link

    def block(i: Item, dated: bool = False) -> str:
        small = [f"{i.day.day} {i.day:%b}"] if dated and i.day else []
        small += [b for b in (i.state.capitalize(), i.detail, i.project) if b]
        inner = f"{escape(i.label)}<small>{escape(' · '.join(small))}</small>"
        css = f"it {i.kind}" + (f" is-{i.state}" if i.state else "")
        if i.ref:                            # opens WhatsApp with "T4" ready to send: the task and its buttons
            return f'<a class="{css}" href="{escape(whatsapp_link(i.ref))}" rel="noopener noreferrer" target="_blank">{inner}</a>'
        return f'<div class="{css}">{inner}</div>'

    def go(start: date, label: str) -> str:
        return f'<a href="/w/{escape(token)}?from={start.isoformat()}">{label}</a>'

    days = "".join(
        f'<section class="day{" now" if day == t.today else ""}"><h3>{"Today" if day == t.today else f"{day:%a}"}<b>{day.day}</b></h3>'
        + ("".join(map(block, items)) or '<div class="none">Nothing set</div>') + "</section>"
        for day, items in t.days.items())
    late = f'<h2>⚠️ Late</h2><div class="row">{"".join(block(i, True) for i in t.late)}</div>' if t.late else ""
    undated = f'<h2>No date yet</h2><div class="row">{"".join(map(block, t.undated))}</div>' if t.undated else ""
    projects = "".join(
        f'<div class="box"><b>{escape(name)}</b><br><small>{done} of {total} tasks done</small>'
        f'<div class="meter"><i style="width:{round(100 * done / total) if total else 0}%"></i></div></div>'
        for name, done, total in t.projects) or '<p class="none">No projects yet. Send “new project Annual audit” on WhatsApp.</p>'
    step = timedelta(days=DAYS)
    return _shell(f"{t.title} · {BOT_NAME} Business", f"""<div class="bar"><h1>{t.title}</h1>
<div class="key"><span class="project">Project</span><span class="task">Task</span><span class="reminder">Reminder</span><span class="is-done">Done</span></div>
<nav aria-label="Weeks">{go(t.start - step, "← Earlier")}<a href="/w/{escape(token)}">Today</a>{go(t.start + step, "Later →")}</nav></div>
{late}{'<h2>The week</h2>' if late else ''}<div class="week">{days}</div>{undated}
<h2>Projects</h2><div class="row">{projects}</div>
<footer><p><a class="add" href="{escape(whatsapp_link('business'))}" rel="noopener noreferrer" target="_blank">Add something on WhatsApp</a></p>
<p>Tap a task to open it on WhatsApp. Your team sees the projects and tasks too; reminders here are only the ones for you or set by you.
This link is private to you, so please don't share it. Send “new page link” to {BOT_NAME} to change it.</p></footer>""", refresh=True)
