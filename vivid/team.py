"""VIVID Business: one payment, one team (a department, an office or a business).

The owner pays, then adds staff by WhatsApp number. Nobody is messaged first: the owner forwards an
invitation and the person joins by sending its code. While the owner's plan is active, each member
has VIVID on their own phone at no cost, and the owner can set reminders for them.

The owner sees only the tasks they set themselves, never a member's own reminders or notes.
Projects and boards, which the whole team sees, are in board.py.
"""

import re
from datetime import timedelta

from . import BOT_NAME
from .board import Board, MINE_WORDS, PROGRESS_WORDS, PROJECT_WORDS
from .countries import find_phone
from .db import parse_iso, utcnow
from .plans import BUSINESS
from .presets import BUSINESS_PRESETS

BUSINESS_WORDS = {"business", "vivid business", "business plan", "business tools", "get business",
                  "subscribe business", "go business", "vivid for business"}
STAFF = r"(?:staff|employee|worker|team\s?mate|team\s+member|team|member)"
ADD_RE = re.compile(rf"^(?:add|invite)\s+(?:a\s+|new\s+)*{STAFF}\b\s*(.*)$", re.I)
REMOVE_RE = re.compile(rf"^(?:remove|delete)\s+{STAFF}\s+(.+)$", re.I)
TEAM_WORDS = {"team", "my team", "staff", "my staff", "employees", "my employees"}
EVERYONE = {"team", "staff", "everyone", "everybody", "all staff", "whole team", "all my staff", "employees"}
TASK_WORDS = {"tasks", "team tasks", "staff tasks", "my team tasks"}
LEAVE_WORDS = {"leave team", "leave the team", "leave my team"}
TOPICS = {  # command -> (topic, heading, how to add one)
    "callbacks": ("callback", "📞 *Customer callbacks*"),
    "payments": ("payment", "💵 *Payments owed to you*"),
    "deliveries": ("delivery", "🚚 *Deliveries*"),
    "orders": ("order", "📦 *Orders*"),
}
ALSO = {"customer callbacks": "callbacks", "payments owed": "payments", "outstanding payments": "payments",
        "debts": "payments", "debtors": "payments", "who owes me": "payments", "customer orders": "orders"}
TASK_DAYS = 7


class Team:
    def __init__(self, bot):
        self.bot, self.db = bot, bot.db
        self.board = Board(self)

    # ---- who has what ----
    def runs(self, user: dict | None) -> bool:
        """They pay for Business (or own VIVID): they can add staff."""
        if not user or BUSINESS not in self.bot.plans:
            return False
        return user["phone"] in self.bot.owner_numbers or (
            user.get("plan") == BUSINESS and self.bot._own_active(user))

    def boss_of(self, phone: str | None) -> dict | None:
        """Whoever's active Business plan covers this person, if any."""
        row = self.db.team_of(phone) if phone else None
        boss = self.db.get_user(row["owner"]) if row else None
        return boss if self.runs(boss) else None

    def seats(self) -> int:
        return self.bot.plans[BUSINESS].people

    def seats_line(self, owner: str) -> str:
        return f"👥 Team: {1 + len(self.db.team_members(owner))} of {self.seats()} people. Send *team* to see them."

    def everyone(self, phone: str, user: dict, label: str) -> list[str] | None:
        """"remind staff to ...": every member who takes the owner's reminders. None if it isn't about a team."""
        if label.lower() not in EVERYONE or not self.runs(user):
            return None
        return [m["member"] for m in self.db.team_members(phone) if self.db.circle_member(phone, member=m["member"])]

    # ---- wording ----
    def menu_line(self) -> str:
        if BUSINESS not in self.bot.plans:
            return ""
        plan = self.bot.plans[BUSINESS]
        return (f"🏢 *{plan.title}*: {plan.price_text} for {plan.days} days, up to {plan.people} people\n"
                "   Projects, staff tasks and follow-up for your office, department or business\n\n")

    def menu_reply(self) -> str:
        return ", or *business* for your team" if BUSINESS in self.bot.plans else ""

    def help_line(self, phone: str) -> str:
        if BUSINESS not in self.bot.plans:
            return ""
        if self.runs(self.db.get_user(phone)) or self.boss_of(phone):
            return ("🏢 *Business:* send *week* for your week in one table, *business* for callbacks, payments owed, deliveries, orders and your team, "
                    "or *projects* for your team's boards.\n")
        return f"🏢 *Lead a team at work?* Send *business* to see {BOT_NAME} Business.\n"

    def first_steps(self) -> str:
        return (f"👥 Add your staff: *add staff {self.bot.country.example}* (up to {self.seats() - 1} people)\n"
                "📋 Start a project: _new project Shop opening_\n"
                "📅 See your week in one table: *week*\n"
                "🧰 Send *business* for callbacks, payments owed, deliveries and orders.")

    def describe(self, phone: str) -> None:
        plan = self.bot.plans[BUSINESS]
        self.bot.wa.send_buttons(
            phone,
            f"🏢 *{plan.title}*: {plan.price_text} for {plan.days} days\n"
            "Projects, tasks and follow-up for your office, department or business, inside WhatsApp.\n"
            f"One payment covers up to {plan.people} people, you included.\n\n"
            "📋 Projects on a board: To do, Doing, Done\n"
            "📝 Tasks with a person, due date, checklist and comments\n"
            "✅ Staff tasks: you hear when each one is done\n"
            "📢 Reminders to one person, the whole team or your WhatsApp groups\n"
            "📞 Customer callbacks, 💵 payments owed, 🚚 deliveries and 📦 orders\n"
            + (f"📞 Reminders by phone call: {plan.calls} every 30 days\n" if plan.calls else "") + "\n"
            f"Everyone also gets {BOT_NAME} Personal Standard on their own WhatsApp.",
            [("buy:business", "🏢 Get Business")])

    def tools(self, phone: str, runs: bool) -> None:
        extra = "\n👥 *team* · *tasks* · *add staff*" if runs else ""
        self.bot.wa.send_list(
            phone, "🏢 *Business tools*: pick one to add it.\n\nTo see what's open, send:\n"
                   f"*callbacks* · *payments* · *deliveries* · *orders*\n📅 *week* · 📋 *projects* · *my tasks* · *progress*{extra}", "Add one",
            [("wk:show", "📅 The week in one table", "Projects, tasks and reminders by date")]
            + [("bd:projects", "📋 Projects and boards", "Plan work, share tasks, see what's done")]
            + [(f"gh:{p.key}", p.title, p.description) for p in BUSINESS_PRESETS])

    # ---- commands ----
    def handle(self, phone: str, user: dict, text: str, command: str) -> bool:
        """Business commands from someone with access to VIVID. False if it isn't one."""
        if BUSINESS not in self.bot.plans:
            return False
        runs, boss = self.runs(user), self.boss_of(phone)
        if command in BUSINESS_WORDS:
            if runs or boss:
                self.tools(phone, runs)
            else:
                self.describe(phone)
            return True
        if command in LEAVE_WORDS:
            self._leave(phone, user)
            return True
        topic = ALSO.get(command, command)
        if topic in TOPICS and (runs or boss):
            self._open_items(phone, topic)
            return True
        if self.bot.week.handle(phone, command):
            return True
        if command in PROJECT_WORDS | MINE_WORDS | PROGRESS_WORDS and self.board.handle(phone, text, command):
            return True
        if user.get("state") != "idle":      # they may be answering a question
            return False
        if self.board.handle(phone, text, command) or self.bot.week.ask(phone, text):
            return True
        add, remove = ADD_RE.match(text), REMOVE_RE.match(text)
        if not (add or remove or command in TEAM_WORDS or command in TASK_WORDS):
            return False
        if not runs:
            if boss:
                name = self.bot._first_name(boss, "your employer")
                self.bot.say(phone, f"👥 You're in *{name}*'s team. Only {name} can change it. "
                                    "Send *leave team* to leave.")
            elif add and not find_phone(add.group(1)):
                return False                 # "add team meeting to my list": not about staff
            elif remove or command in TASK_WORDS:
                return False
            else:
                self.describe(phone)
            return True
        if add:
            return self._add(phone, user, add.group(1))
        if remove:
            self._remove(phone, user, remove.group(1).strip())
        elif command in TASK_WORDS:
            self._tasks(phone)
        else:
            self._show(phone)
        return True

    def _add(self, phone: str, user: dict, who: str) -> bool:
        from .site import whatsapp_link

        say, example = self.bot.say, self.bot.country.example
        found = find_phone(who)
        if not found:
            if len(who.split()) > 4:
                return False
            say(phone, f"📱 Send their name and WhatsApp number, e.g. *add staff {example}*.")
            return True
        number, start, end = found
        if self.bot.refuse_number(phone, number):
            return True
        label = " ".join((who[:start] + who[end:]).replace(",", " ").split())[:30]
        if number == phone:
            say(phone, "That's your own number. You're already counted in the team. 🙂")
            return True
        if not label:
            say(phone, f"What's their name? Send e.g. *add staff {example}*.")
            return True
        members, waiting = self.db.team_members(phone), self.db.team_invites(phone)
        if any(m["member"] == number for m in members):
            say(phone, f"*{label}* is already in your team. Send *team* to see everyone.")
            return True
        same_name = self.db.circle_member(phone, label)
        if (any(p["label"].lower() == label.lower() and p["member"] != number for p in members + waiting)
                or label.lower() in EVERYONE or (same_name and same_name["member"] != number)):
            say(phone, f"You already use the name *{label}*. Add something to tell them apart, e.g. *{label} shop*.")
            return True
        invite = next((i for i in waiting if i["member"] == number), None)
        if invite is None:
            if 1 + len(members) + len(waiting) >= self.seats():
                say(phone, f"👥 Your team is full ({self.seats()} people, you included). Send *team* to see everyone, "
                           "or *remove staff* and a name to free a place.")
                return True
            code = self.bot._new_code()
            self.db.add_invite(code, phone, "team", label, number)
        else:
            code, label = invite["code"], invite["label"]
        say(phone, f"📨 Forward the next message to *{label}*. They're in your team as soon as they tap the link and send.")
        say(phone, f"Hi {label}! {self.bot._first_name(user)} added you to their team on {BOT_NAME} Business. You get "
                   f"{BOT_NAME} on WhatsApp free, and they can send you work reminders. They can't see your own reminders or "
                   f"notes. Tap to join: {whatsapp_link(f'OK VIVID {code}')}")
        return True

    def accept(self, phone: str, invite: dict, owner: dict) -> None:
        say, name = self.bot.say, self.bot._first_name(owner, "Your employer")
        if invite["member"] != phone or invite.get("used_by"):
            say(phone, f"This invitation isn't for this number, or it was already used. Ask {name} to add you again. 🙏")
            return
        if not self.runs(owner):
            say(phone, f"{name}'s {BOT_NAME} Business plan isn't active right now. Ask them to renew it. 🙏")
            return
        boss = self.boss_of(phone)
        if boss and boss["phone"] != owner["phone"]:
            say(phone, "You're already in another team. Send *leave team* first, then tap the link again.")
            return
        self.db.use_invite(invite["code"], phone)
        self.db.join_team(owner["phone"], phone, invite["label"])
        say(phone, f"✅ You're in *{name}*'s team on {BOT_NAME} Business. There's nothing for you to pay.\n\n"
                   f"{name} can send you work reminders. Tap *✅ Done* when you've done one, and they'll know. They can't "
                   "see your own reminders or notes.\n\nTry your own: *Remind me to call mom at 6:30pm*\n"
                   "_Send *leave team* any time to leave._")
        self.bot._notify(owner["phone"], f"👥 *{invite['label']}* joined your team. Try: _remind {invite['label']} to "
                                         "open the shop tomorrow 8am_")

    def _remove(self, phone: str, user: dict, who: str) -> None:
        found = find_phone(who)
        people = [(p, True) for p in self.db.team_members(phone)] + [(p, False) for p in self.db.team_invites(phone)]
        for person, joined in people:
            if person["label"].lower() == who.lower() or (found and person["member"] == found[0]):
                freed = self.db.leave_team(phone, person["member"])
                self.bot.say(phone, f"🗑️ *{person['label']}* is out of your team, and the reminders you set for them "
                                    f"are cancelled.{self._freed(freed)}")
                if joined:
                    self.bot._notify(person["member"], f"You're no longer in {self.bot._first_name(user)}'s team on "
                                                       f"{BOT_NAME} Business. Your own reminders and notes are still yours.")
                return
        self.bot.say(phone, "I couldn't find that person. Send *team* to see everyone.")

    def _leave(self, phone: str, user: dict) -> None:
        row = self.db.team_of(phone)
        if not row:
            self.bot.say(phone, "You're not in anyone's team.")
            return
        freed = self.db.leave_team(row["owner"], phone)
        self.bot.say(phone, "👋 You've left the team, and their reminders for you are cancelled. Your own reminders "
                            "and notes are still yours.")
        self.bot._notify(row["owner"], f"👥 *{row['label']}* left your team.{self._freed(freed)}")

    @staticmethod
    def _freed(count: int) -> str:
        return (f"\n📋 {count} project {'task has' if count == 1 else 'tasks have'} nobody now. Send *projects* to share "
                f"{'it' if count == 1 else 'them'} out.") if count else ""

    def _show(self, phone: str) -> None:
        members, waiting = self.db.team_members(phone), self.db.team_invites(phone)
        lines = [f"👥 *Your team* ({1 + len(members)} of {self.seats()} people)", "• You"]
        lines += [f"• *{m['label']}*" for m in members]
        lines += [f"• *{i['label']}* (hasn't joined yet)" for i in waiting]
        lines.append(f"\n*add staff {self.bot.country.example}* · *remove staff* and a name\n"
                     "_remind staff to close the till at 6pm_ · *tasks*")
        self.bot.say(phone, "\n".join(lines))

    def _tasks(self, phone: str) -> None:
        names = {m["member"]: m["label"] for m in self.db.team_members(phone)}
        by_person: dict[str, list[str]] = {}
        for r in self.db.tasks_set(phone, utcnow() - timedelta(days=TASK_DAYS)):
            if r["phone"] not in names:
                known = self.db.circle_member(phone, member=r["phone"])
                names[r["phone"]] = known["label"] if known else f"+{r['phone']}"
            mark = {"done": "✅", "missed": "❌"}.get(r.get("outcome") or "") or (
                "📨" if r["status"] == "awaiting_ok" else "⏳" if r.get("fired_at") else "🔜")
            by_person.setdefault(names[r["phone"]], []).append(
                f"{mark} {r['task']} · {self.bot.local_time(parse_iso(r['due_at']))}")
        if not by_person:
            self.bot.say(phone, "📋 No tasks yet. Send e.g. _remind staff to close the till at 6pm_.")
            return
        lines = [f"📋 *Tasks you set* (last {TASK_DAYS} days and upcoming)"]
        for name in sorted(by_person, key=str.lower):
            items = by_person[name]
            lines += [f"\n👤 *{name}*"] + items[-8:]
        lines.append("\n✅ done · ⏳ due now · 🔜 upcoming · ❌ missed")
        self.bot.say(phone, "\n".join(lines)[:4000])

    def _open_items(self, phone: str, name: str) -> None:
        topic, heading = TOPICS[name]
        items = self.db.open_by_topic(phone, topic)
        if not items:
            self.bot.say(phone, f"{heading}\nNothing open. Send *business* to add one.")
            return
        lines = [heading]
        for r in items[:20]:
            late = "❌ missed · " if r.get("outcome") == "missed" else "⏳ due now · " if r.get("fired_at") else ""
            lines.append(f"*{r['id']}*. {late}{r['task']} · {self.bot.local_time(parse_iso(r['due_at']))}")
        if len(items) > 20:
            lines.append(f"…and {len(items) - 20} more")
        lines.append("\nFinished one? Send *done* and its number. Not needed? *cancel* and its number.")
        self.bot.say(phone, "\n".join(lines))
