"""Projects for VIVID Business, all inside WhatsApp.

A project is a board with three lists (To do, Doing, Done). A task ("T4") has a person, a due date, a checklist,
comments and an urgent mark. Everyone in the team sees every project; personal reminders and notes stay private.
A task with a due date books an ordinary reminder, so nudges, snooze and SMS backup work as usual.
"""

import logging
import re
from datetime import timedelta
from difflib import get_close_matches

from . import BOT_NAME
from .ai import AIError
from .countries import find_phone
from .db import iso, parse_iso, utcnow
from .plans import BUSINESS

log = logging.getLogger(__name__)

STAGES = {"todo": "🔵 *To do*", "doing": "🟡 *Doing*", "done": "🟢 *Done*"}
STAGE_WORDS = {"todo": "todo", "to do": "todo", "to-do": "todo", "reopen": "todo", "not started": "todo", "back": "todo",
               "doing": "doing", "in progress": "doing", "start": "doing", "started": "doing", "busy": "doing",
               "done": "done", "finished": "done", "finish": "done", "complete": "done", "completed": "done"}
PROJECT_WORDS = {"projects", "my projects", "project", "boards", "board", "my boards", "team projects", "project board"}
MINE_WORDS = {"my tasks", "my task", "my work", "tasks for me"}
PROGRESS_WORDS = {"progress", "team progress", "project progress", "workload", "team workload"}
REF = r"(?:task\s*#?\s*|#?t\s*#?\s*)(\d{1,6})\b"
NEW_PROJECT_RE = re.compile(r"^(?:new|add|create|make)\s+(?:an?\s+)?(?:new\s+)?(?:project|board)\b\s*(?:called|named)?\s*[:,-]?\s*(.*)$",
                            re.I | re.S)
NEW_TASK_RE = re.compile(r"^(?:new|add|create)\s+(?:an?\s+)?(?:new\s+)?(?:task|card)\b\s*[:,.-]?\s*(.*)$", re.I | re.S)
OPEN_RE = re.compile(r"^(open\s+|show\s+)?(?:the\s+)?(?:board|project)\s+(.+)$", re.I)
DELETE_PROJECT_RE = re.compile(r"^(?:delete|remove)\s+(?:the\s+)?(?:project|board)\s+(.+)$", re.I)
MOVE_RE = re.compile(rf"^(?:move|shift)\s+(?:{REF}|(\d{{1,6}}))\s+(?:to|into)\s+(.+)$", re.I)
VERB_FIRST_RE = re.compile(rf"^(start|begin|done|finish|finished|complete|completed|reopen|assign|give|comment|tick|untick|"
                           rf"rename|delete|remove|open|show)\s+(?:on\s+)?{REF}\s*[:,-]?\s*(.*)$", re.I | re.S)
TASK_RE = re.compile(rf"^{REF}\s*[:,-]?\s*(.*)$", re.I | re.S)
ASSIGN_RE = re.compile(r"^(?:assign(?:ed)?\s+to|assign|give\s+to|give|for|to)\s+(.+)$", re.I)
DUE_RE = re.compile(r"^(?:is\s+)?(?:due|deadline|by)\s+(.+)$", re.I)
CHECK_RE = re.compile(r"^(?:add\s+)?(?:check\s?list|check|items?|steps?|subtasks?)\s*[:,-]?\s+(.+)$", re.I | re.S)
TICK_RE = re.compile(r"^(tick|untick)\s+(?:item\s+)?(\d+(?:[\s,&]+(?:and\s+)?\d+)*)$", re.I)
COMMENT_RE = re.compile(r"^(?:add\s+)?(?:comment|note|say)\s*[:,-]?\s+(.+)$", re.I | re.S)
RENAME_RE = re.compile(r"^rename\s*(?:to\s+)?[:,-]?\s*(.+)$", re.I)
NO_DATE = {"no date", "no due date", "no deadline", "remove date", "clear date"}
NOBODY = {"nobody", "no one", "noone", "unassigned", "none"}
MAX_PROJECTS, MAX_TASKS, MAX_CHECKS, SHOWN = 50, 1000, 30, 12


class Board:
    def __init__(self, team):
        self.team, self.bot, self.db = team, team.bot, team.db

    # ---- who's working together ----
    def space(self, phone: str) -> str | None:
        """The number of the owner whose projects this person works in."""
        if BUSINESS not in self.bot.plans:
            return None
        if self.team.runs(self.db.get_user(phone)):
            return phone
        boss = self.team.boss_of(phone)
        return boss["phone"] if boss else None

    def people(self, owner: str) -> dict[str, str]:
        names = {m["member"]: m["label"] for m in self.db.team_members(owner)}
        own = self.bot._first_name(self.db.get_user(owner), "Owner")
        taken = own.lower() in {n.lower() for n in names.values()}
        return {owner: f"{own} (owner)" if taken else own, **names}

    def _find_person(self, owner: str, phone: str, who: str) -> str | None:
        who = " ".join(who.strip(" .!").lower().split())
        if who in {"me", "myself", "i"}:
            return phone
        people = self.people(owner)
        if found := find_phone(who):
            return found[0] if found[0] in people else None
        if who in {"owner", "boss", "the owner", "the boss"}:
            return owner
        exact = [p for p, name in people.items() if name.lower() == who]
        first = [p for p, name in people.items() if name.lower().split()[0] == who.split()[0]] if who else []
        match = exact or first
        return match[0] if len(match) == 1 or exact else None

    def _reachable(self, owner: str, sender: str, person: str) -> bool:
        """Themselves, the owner, or someone who still accepts the team's reminders ("stop others" is respected)."""
        return person in (sender, owner) or self.db.circle_member(owner, member=person) is not None

    def _find_project(self, owner: str, name: str) -> dict | None:
        projects = self.db.projects(owner)
        by_name = {p["name"].lower(): p for p in projects}
        wanted = " ".join(name.strip(" .!").lower().split())
        close = [wanted] if wanted in by_name else get_close_matches(wanted, by_name, n=1, cutoff=0.8)
        return by_name[close[0]] if close else None

    # ---- typed and spoken commands ----
    def handle(self, phone: str, text: str, command: str) -> bool:
        """False if it isn't about projects (then it's handled as any other message)."""
        text = text.strip().rstrip(".!").strip()
        command = command.rstrip(".!").strip()
        owner = self.space(phone)
        if owner is None:
            if command in {"projects", "my projects", "boards", "board"} and BUSINESS in self.bot.plans:
                self.team.describe(phone)
                return True
            return False
        if command in PROJECT_WORDS:
            self.show_projects(phone, owner)
        elif command in MINE_WORDS:
            self._mine(phone, owner)
        elif command in PROGRESS_WORDS:
            self._progress(phone, owner)
        elif match := NEW_PROJECT_RE.match(text):
            return self._new_project(phone, owner, match.group(1))
        elif match := NEW_TASK_RE.match(text):
            self._new_task(phone, owner, match.group(1).strip())
        elif match := DELETE_PROJECT_RE.match(text):
            project = self._find_project(owner, match.group(1))
            if not project:
                self.bot.say(phone, "I couldn't find that project. Send *projects* to see them all.")
            else:
                self._ask_delete_project(phone, owner, project)
        elif match := MOVE_RE.match(text):
            if match.group(2) and not self.db.card_by_number(owner, int(match.group(2))):
                return False
            return self._move_to(phone, owner, int(match.group(1) or match.group(2)), match.group(3))
        elif match := VERB_FIRST_RE.match(text):
            verb, number, rest = match.group(1).lower(), int(match.group(2)), match.group(3).strip()
            verb = {"open": "", "show": "", "begin": "start", "remove": "delete"}.get(verb, verb)
            return self._change(phone, owner, number, f"{verb} {rest}".strip())
        elif match := TASK_RE.match(text):
            return self._change(phone, owner, int(match.group(1)), match.group(2).strip())
        elif match := OPEN_RE.match(text):
            project = self._find_project(owner, match.group(2))
            if project:
                self.show_board(phone, owner, project)
            elif match.group(1):
                self.bot.say(phone, "I couldn't find that project. Send *projects* to see them all.")
            else:
                return False        # "Board meeting Friday 10am" is a note
        else:
            return False
        return True

    def _change(self, phone: str, owner: str, number: int, what: str) -> bool:
        """Everything that can follow a task's number: "T4 done", "T4 for Ama", "T4 due Friday 5pm"..."""
        card = self.db.card_by_number(owner, number)
        words = " ".join(what.lower().split())
        if words.startswith("to ") and words[3:] in STAGE_WORDS:
            words = words[3:]       # "T4 to doing"
        if not card:
            if len(words.split()) > 6:
                return False        # "Task 5 questions for tomorrow's meeting..." is a note
            self.bot.say(phone, f"I couldn't find *T{number}*. Send *projects* to see your boards.")
            return True
        if not words:
            self.show_task(phone, owner, card)
        elif words in STAGE_WORDS:
            self.move(phone, owner, card, STAGE_WORDS[words])
        elif words in {"urgent", "not urgent", "normal"}:
            self.db.set_card(card["id"], urgent=int(words == "urgent"))
            self.bot.say(phone, f"{'🔴' if words == 'urgent' else '⚪'} *T{number}* is {'urgent' if words == 'urgent' else 'normal'} now.")
        elif words in NO_DATE:
            self.db.set_card(card["id"], due_at=None)
            self._book(owner, phone, self.db.card(card["id"]))
            self.bot.say(phone, f"🕐 *T{number}* has no due date now, and its reminder is off.")
        elif words == "delete":
            self._ask_delete_task(phone, owner, card)
        elif match := TICK_RE.match(what):
            self._tick(phone, owner, card, [int(n) for n in re.findall(r"\d+", match.group(2))], match.group(1).lower() == "tick")
        elif match := CHECK_RE.match(what):
            items = [i.strip(" .-•") for i in re.split(r"[,;\n]+", match.group(1)) if i.strip(" .-•")]
            room = MAX_CHECKS - len(self.db.card_checks(card["id"]))
            for item in items[:max(0, room)]:
                self.db.add_check(card["id"], item[:200])
            self.show_task(phone, owner, card)
        elif match := COMMENT_RE.match(what):
            self._comment(phone, owner, card, match.group(1).strip())
        elif match := RENAME_RE.match(what):
            self.db.set_card(card["id"], title=match.group(1).strip()[:120])
            due = parse_iso(card["due_at"])
            if due and due > utcnow():
                self._book(owner, phone, self.db.card(card["id"]))
            self.show_task(phone, owner, card)
        elif match := DUE_RE.match(what):
            self._set_due(phone, owner, card, match.group(1))
        elif match := ASSIGN_RE.match(what):
            self._assign(phone, owner, card, match.group(1))
        elif len(words.split()) > 6:
            return False
        else:
            self.bot.say(phone, self._how(number))
        return True

    @staticmethod
    def _how(number: int) -> str:
        return (f"With *T{number}* you can send:\n_T{number} doing_ · _T{number} done_\n_T{number} for Ama_\n"
                f"_T{number} due Friday 5pm_\n_T{number} check buy nails, buy paint_ · _T{number} tick 1_\n"
                f"_T{number} comment the paint is finished_\n_T{number} urgent_ · _T{number} rename ..._ · _T{number} delete_")

    # ---- buttons ----
    def button(self, phone: str, raw: str) -> None:
        action, _, target = raw.partition(":")
        owner = self.space(phone)
        if owner is None:
            self.bot.say(phone, f"Projects are part of {BOT_NAME} Business, and that plan isn't active for you now.")
            return
        if action == "projects":
            self.show_projects(phone, owner)
            return
        if action == "keep":
            self.bot.say(phone, "👍 Nothing was deleted.")
            return
        if not target.isdigit():
            return
        if action in ("board", "into", "delp"):
            project = self.db.project(int(target))
            if not project or project["owner"] != owner:
                self.bot.say(phone, "That project is gone. Send *projects* to see them all.")
            elif action == "board":
                self.show_board(phone, owner, project)
            elif action == "delp":
                if self._may_delete(phone, owner, project):
                    self.db.delete_project(project["id"])
                    self.bot.say(phone, f"🗑️ Project *{project['name']}* and its tasks are deleted.")
            else:
                user = self.db.get_user(phone) or {}
                draft = (user.get("draft") or {}).get("card")
                if user.get("state") != "idle" or not draft:
                    self.bot.say(phone, "Please send that task again. 🙏")
                    return
                self.db.set_state(phone, "idle")
                self._save_task(phone, owner, project, draft)
            return
        card = self.db.card(int(target))
        if not card or card["owner"] != owner:
            self.bot.say(phone, "That task is gone. Send *projects* to see your boards.")
        elif action in STAGES:
            self.move(phone, owner, card, action)
        elif action == "del":
            if self._may_delete(phone, owner, card):
                self.db.delete_card(card["id"])
                self.bot.say(phone, f"🗑️ *T{card['number']}* is deleted.")
        else:
            self.show_task(phone, owner, card)

    # ---- projects ----
    def _new_project(self, phone: str, owner: str, name: str) -> bool:
        name = " ".join(name.split()).strip(" .\"'“”*")
        if not name:
            self.bot.say(phone, "📋 What's it called? Send e.g. _new project Shop opening_.")
            return True
        if len(name) > 40 or len(name.split()) > 6:
            return False            # a sentence, not a name
        if any(p["name"].lower() == name.lower() for p in self.db.projects(owner)):
            self.bot.say(phone, f"You already have a project called *{name}*. Send _board {name}_ to open it.")
            return True
        if len(self.db.projects(owner)) >= MAX_PROJECTS:
            self.bot.say(phone, f"You have {MAX_PROJECTS} projects, the most I can keep. Delete one first: _delete project_ and its name.")
            return True
        self.db.add_project(owner, name, phone)
        self.bot.say(phone, f"📋 Project *{name}* is ready. Your whole team can see it.\n\nAdd the first task:\n"
                            f"_add task buy paint to {name} for {self._example_person(owner, phone)} by Friday 5pm_")
        return True

    def _example_person(self, owner: str, phone: str) -> str:
        return next((n for p, n in self.people(owner).items() if p != phone), "me")

    @staticmethod
    def _bar(done: int, total: int) -> str:
        full = round(6 * done / total) if total else 0
        return "▓" * full + "░" * (6 - full)

    def _late(self, card: dict) -> bool:
        due = parse_iso(card["due_at"])
        return bool(due and due < utcnow() and card["stage"] != "done")

    def show_projects(self, phone: str, owner: str) -> None:
        projects = self.db.projects(owner)
        if not projects:
            self.bot.say(phone, "📋 *Projects*: plan the work, share out the tasks and see what's done.\n\n"
                                "Start one: _new project Shop opening_")
            return
        lines, rows = ["📋 *Projects*"], []
        for p in projects:
            cards = self.db.cards(p["id"])
            done, late = sum(c["stage"] == "done" for c in cards), sum(map(self._late, cards))
            lines.append(f"{self._bar(done, len(cards))} *{p['name']}* · {done} of {len(cards)} done"
                         + (f" · ⚠️ {late} late" if late else ""))
            rows.append((f"bd:board:{p['id']}", p["name"], f"{len(cards) - done} open, {done} done"))
        hint = "\n\n*my tasks* · *progress* · _new project_ and a name"
        self._list(phone, "\n".join(lines) + hint, "Open a board", rows, "Projects")

    def _list(self, phone: str, text: str, button: str, rows: list, section: str) -> None:
        """A list message holds 1,024 characters; a longer text goes first, as its own message."""
        if len(text) > 1024:
            self.bot.say(phone, text[:4000])
            text = "Tap to pick one 👇"
        self.bot.wa.send_list(phone, text, button, rows, section=section)

    def _line(self, card: dict, people: dict, project: str = "") -> str:
        bits = [people.get(card["assignee"] or "", "")] + ([project] if project else [])
        if card["due_at"] and card["stage"] != "done":
            bits.append(("⚠️ late, " if self._late(card) else "") + self.bot.local_time(parse_iso(card["due_at"])))
        checks = self.db.card_checks(card["id"])
        if checks:
            bits.append(f"☑️ {sum(c['done'] for c in checks)}/{len(checks)}")
        if card["comments"]:
            bits.append(f"💬 {card['comments']}")
        return f"*T{card['number']}* {'🔴 ' if card['urgent'] else ''}{card['title']}" + "".join(f" · {b}" for b in bits if b)

    def show_board(self, phone: str, owner: str, project: dict) -> None:
        cards, people = self.db.cards(project["id"]), self.people(owner)
        if not cards:
            self.bot.say(phone, f"📋 *{project['name']}* has no tasks yet.\n\nAdd one: _add task buy paint to {project['name']} "
                                f"for {self._example_person(owner, phone)} by Friday 5pm_")
            return
        done = sum(c["stage"] == "done" for c in cards)
        lines = [f"📋 *{project['name']}*\n{self._bar(done, len(cards))} {done} of {len(cards)} done"]
        for stage, heading in STAGES.items():
            here = [c for c in cards if c["stage"] == stage]
            if stage == "done":
                here.sort(key=lambda c: c["done_at"] or "", reverse=True)
            shown = here[:5 if stage == "done" else SHOWN]
            lines.append(f"\n{heading} ({len(here)})")
            lines += [self._line(c, people) for c in shown] or ["_none_"]
            if len(here) > len(shown):
                lines.append(f"…and {len(here) - len(shown)} more")
        rows = [(f"bd:open:{c['id']}", f"T{c['number']} {c['title']}",
                 " · ".join(b for b in ("Doing" if c["stage"] == "doing" else "Done" if c["stage"] == "done" else "To do",
                                        people.get(c["assignee"] or "", "")) if b))
                for c in sorted(cards, key=lambda c: ("doing", "todo", "done").index(c["stage"]))]
        self._list(phone, "\n".join(lines), "Open a task", rows[:10], "Tasks")

    def _mine(self, phone: str, owner: str) -> None:
        cards = self.db.cards_of(owner, phone)
        if not cards:
            self.bot.say(phone, "✅ No project tasks are waiting for you.")
            return
        names = {p["id"]: p["name"] for p in self.db.projects(owner)}
        lines = ["👤 *Your tasks*"]
        for title, some in (("⚠️ *Late*", [c for c in cards if self._late(c)]),
                            ("🟡 *Doing*", [c for c in cards if c["stage"] == "doing" and not self._late(c)]),
                            ("🔵 *To do*", [c for c in cards if c["stage"] == "todo" and not self._late(c)])):
            if some:
                lines += [f"\n{title}"] + [self._line(c, {}, names[c["project_id"]]) for c in some[:SHOWN]]
                if len(some) > SHOWN:
                    lines.append(f"…and {len(some) - SHOWN} more")
        self._list(phone, "\n".join(lines), "Open a task",
                   [(f"bd:open:{c['id']}", f"T{c['number']} {c['title']}", names[c["project_id"]]) for c in cards[:10]], "Tasks")

    def _progress(self, phone: str, owner: str) -> None:
        projects = self.db.projects(owner)
        if not projects:
            self.show_projects(phone, owner)
            return
        lines, all_cards = ["📊 *Progress*"], []
        for p in projects:
            cards = self.db.cards(p["id"])
            all_cards += cards
            done, late = sum(c["stage"] == "done" for c in cards), sum(map(self._late, cards))
            lines.append(f"{self._bar(done, len(cards))} *{p['name']}* · {done} of {len(cards)}" + (f" · ⚠️ {late} late" if late else ""))
        week = iso(utcnow() - timedelta(days=7))
        lines.append("\n👥 *Who has what*")
        for person, name in [*self.people(owner).items(), (None, "Nobody yet")]:
            theirs = [c for c in all_cards if (c["assignee"] or None) == person]
            still, late = [c for c in theirs if c["stage"] != "done"], sum(map(self._late, theirs))
            recent = sum(c["stage"] == "done" and (c["done_at"] or "") >= week for c in theirs)
            if person or still:
                lines.append(f"*{name}*: {len(still)} open" + (f", ⚠️ {late} late" if late else "")
                             + (f", ✅ {recent} done this week" if recent else ""))
        self.bot.say(phone, "\n".join(lines)[:4000])

    # ---- tasks ----
    def _new_task(self, phone: str, owner: str, words: str) -> None:
        projects, people = self.db.projects(owner), self.people(owner)
        if not words:
            self.bot.say(phone, f"📝 What's the task? e.g. _add task buy paint for {self._example_person(owner, phone)} by Friday 5pm_")
            return
        if self.db.count_cards(owner) >= MAX_TASKS:
            self.bot.say(phone, f"Your team has {MAX_TASKS} tasks, the most I can keep. Delete some first.")
            return
        try:
            read = self.bot.ai.read_task(words, self.bot.now_local(), [p["name"] for p in projects], list(people.values()))
        except AIError:
            self.bot.say(phone, "Sorry, I'm having trouble right now. Please send that task again in a minute. 🙏")
            return
        draft = {"title": (read.title.strip() or words)[:120], "urgent": read.urgent, "repeats": read.repeats,
                 "checklist": [c.strip()[:200] for c in read.checklist if c.strip()][:MAX_CHECKS],
                 "person": read.person.strip(), "due_at": None, "past": False}
        if due := self.bot._to_utc(read.due_local):
            if due > utcnow() + timedelta(seconds=30):
                draft["due_at"] = iso(due)
            else:
                draft["past"] = True
        name = " ".join(read.project.split())[:40]
        project = self._find_project(owner, name) if name else None
        if not project and (name or not projects):
            if len(projects) >= MAX_PROJECTS:
                self.bot.say(phone, "I couldn't find that project. Send *projects* to see them all.")
                return
            project = self.db.project(self.db.add_project(owner, name or "General", phone))
        elif not project and len(projects) == 1:
            project = projects[0]
        if not project:
            self.db.set_state(phone, "idle", {"card": draft})
            self._list(phone, f"📝 *{draft['title']}*\nWhich project is it for?", "Choose",
                       [(f"bd:into:{p['id']}", p["name"], "") for p in projects[:10]], "Projects")
            return
        self._save_task(phone, owner, project, draft)

    def _save_task(self, phone: str, owner: str, project: dict, draft: dict) -> None:
        person = self._find_person(owner, phone, draft["person"]) if draft["person"] else None
        card = self.db.card(self.db.add_card(
            owner=owner, project_id=project["id"], title=draft["title"], assignee=person, due_at=draft["due_at"],
            urgent=int(draft["urgent"]), created_by=phone))
        for item in draft["checklist"]:
            self.db.add_check(card["id"], item)
        booked = self._book(owner, phone, card)
        people, extra = self.people(owner), []
        if draft["person"] and not person:
            extra.append(f"👤 I don't see *{draft['person']}* in your team, so nobody has it yet. "
                         f"Send e.g. _T{card['number']} for {self._example_person(owner, phone)}_.")
        if draft["past"]:
            extra.append(f"⏳ That time has passed, so there's no due date yet. Send e.g. _T{card['number']} due Friday 5pm_.")
        if draft["repeats"]:
            extra.append("🔁 This task happens once. For a duty that repeats, send e.g. _remind staff to close the till every day 6pm_.")
        if booked:
            extra.append(f"🔔 I'll remind {'you' if booked == phone else people.get(booked, 'them')} then.")
        self.bot.wa.send_buttons(
            phone, f"✅ *T{card['number']}* is on *{project['name']}*\n" + self._facts(owner, card)
            + ("\n\n" + "\n".join(extra) if extra else ""),
            [(f"bd:open:{card['id']}", "📝 Open task"), (f"bd:board:{project['id']}", "📋 Open board")])
        self._tell_assignee(owner, phone, card)

    def _facts(self, owner: str, card: dict) -> str:
        lines = [f"📝 {'🔴 ' if card['urgent'] else ''}{card['title']}",
                 f"👤 {self.people(owner).get(card['assignee'] or '', 'Nobody yet')}"]
        if card["due_at"]:
            lines.append(f"🕐 {self.bot.local_time(parse_iso(card['due_at']))}" + (" ⚠️ late" if self._late(card) else ""))
        checks = self.db.card_checks(card["id"])
        lines += [f"{'☑️' if c['done'] else '⬜'} {i}. {c['text']}" for i, c in enumerate(checks, 1)]
        return "\n".join(lines)

    def show_task(self, phone: str, owner: str, card: dict) -> None:
        card = self.db.card(card["id"])
        project, people = self.db.project(card["project_id"]), self.people(owner)
        text = f"*T{card['number']}* · {project['name']} · {STAGES[card['stage']]}\n{self._facts(owner, card)}"
        comments = self.db.card_comments(card["id"])
        if comments:
            text += "\n\n💬 *Comments*" + "".join(f"\n*{people.get(c['author'], 'Someone')}*: {c['text']}" for c in comments[-5:])
        n = card["number"]
        hint = f"\n\n_T{n} for Ama_ · _T{n} due Friday 5pm_\n_T{n} comment ..._ · _T{n} check ..._"
        if len(text) + len(hint) > 1024:
            self.bot.say(phone, text[:4000])
            text = f"*T{n}* {card['title']}"
        buttons = {"todo": [("doing", "🟡 Start"), ("done", "✅ Done")], "doing": [("done", "✅ Done"), ("todo", "↩️ Back to To do")],
                   "done": [("todo", "🔵 Reopen")]}[card["stage"]]
        self.bot.wa.send_buttons(phone, text + hint, [(f"bd:{s}:{card['id']}", t) for s, t in buttons]
                                 + [(f"bd:board:{project['id']}", "📋 Board")])

    def _move_to(self, phone: str, owner: str, number: int, where: str) -> bool:
        card = self.db.card_by_number(owner, number)
        if not card:
            self.bot.say(phone, f"I couldn't find *T{number}*. Send *projects* to see your boards.")
            return True
        stage = STAGE_WORDS.get(" ".join(where.lower().split()))
        if stage:
            self.move(phone, owner, card, stage)
        elif project := self._find_project(owner, where):
            self.db.set_card(card["id"], project_id=project["id"])
            self.bot.say(phone, f"📋 *T{number}* is on *{project['name']}* now.")
        else:
            self.bot.say(phone, f"Move it to *to do*, *doing*, *done* or one of your projects, e.g. _move T{number} to doing_.")
        return True

    def move(self, phone: str, owner: str, card: dict, stage: str) -> None:
        heading = STAGES[stage].replace("*", "")
        if card["stage"] == stage:
            self.bot.say(phone, f"*T{card['number']}* is already in {heading}.")
            return
        self._set_stage(phone, owner, card, stage)
        project = self.db.project(card["project_id"])
        self.bot.wa.send_buttons(phone, f"{heading}: *T{card['number']}* {card['title']}",
                                 [(f"bd:board:{project['id']}", "📋 Open board")])

    def _set_stage(self, phone: str, owner: str, card: dict, stage: str) -> None:
        self.db.set_card(card["id"], stage=stage, done_at=iso(utcnow()) if stage == "done" else None)
        if stage == "done":
            self.db.finish_card_reminders(card["id"])
        elif card["stage"] == "done":
            self._book(owner, phone, self.db.card(card["id"]))
        if stage == "done" or card["stage"] == "done":
            what = "finished" if stage == "done" else "reopened"
            for person in {owner, card["created_by"], card["assignee"]} - {phone, None, ""}:
                self._tell(owner, person, f"{'✅' if stage == 'done' else '🔵'} *{self._name(owner, phone)}* {what} "
                                          f"*T{card['number']}*: {card['title']}")

    def reminder_done(self, phone: str, reminder: dict) -> None:
        """They tapped Done on a task's reminder: the task moves to Done too."""
        card = self.db.card(reminder["card_id"])
        if card and card["stage"] != "done":
            self._set_stage(phone, card["owner"], card, "done")

    def _assign(self, phone: str, owner: str, card: dict, who: str) -> None:
        nobody = who.strip().lower() in NOBODY
        person = None if nobody else self._find_person(owner, phone, re.sub(r"^to\s+", "", who.strip(), flags=re.I))
        if not person and not nobody:
            names = ", ".join(self.people(owner).values())
            self.bot.say(phone, f"👤 I don't see *{who.strip()}* in your team. You have: {names}.")
            return
        changed = person != card["assignee"]
        self.db.set_card(card["id"], assignee=person)
        card = self.db.card(card["id"])
        if changed:
            self._book(owner, phone, card)
        name = "Nobody" if nobody else "You" if person == phone else self.people(owner)[person]
        note = ""
        if person and not self._reachable(owner, phone, person):
            note = f"\n{name} has switched off reminders from others, so please tell them yourself."
        self.bot.say(phone, f"👤 *{name}* {'have' if name == 'You' else 'has'} *T{card['number']}*: {card['title']}{note}")
        if changed:
            self._tell_assignee(owner, phone, card)

    def _set_due(self, phone: str, owner: str, card: dict, when: str) -> None:
        try:
            due = self.bot._to_utc(self.bot.ai.understand(f"Remind me {when}", self.bot.now_local()).due_local)
        except AIError:
            self.bot.say(phone, "Sorry, I'm having trouble right now. Please try again in a minute. 🙏")
            return
        if due is None or due <= utcnow() + timedelta(seconds=30):
            self.bot.say(phone, f"⏰ Send a future date or time, e.g. _T{card['number']} due Friday 5pm_.")
            return
        self.db.set_card(card["id"], due_at=iso(due))
        card = self.db.card(card["id"])
        booked = self._book(owner, phone, card)
        who = "you" if booked == phone else self.people(owner).get(booked or "", "")
        self.bot.say(phone, f"🕐 *T{card['number']}* is due {self.bot.local_time(due)}." + (f" I'll remind {who} then." if who else ""))
        if card["assignee"] and card["assignee"] != phone:
            with self.bot._as(card["assignee"]):
                self._tell(owner, card["assignee"], f"🕐 *T{card['number']}* {card['title']} is now due {self.bot.local_time(due)}.")

    def _tick(self, phone: str, owner: str, card: dict, numbers: list[int], done: bool) -> None:
        checks = self.db.card_checks(card["id"])
        for n in numbers:
            if 1 <= n <= len(checks):
                self.db.tick(checks[n - 1]["id"], done)
        if not checks:
            self.bot.say(phone, f"*T{card['number']}* has no checklist yet. Send e.g. _T{card['number']} check buy nails, buy paint_.")
            return
        self.show_task(phone, owner, card)

    def _comment(self, phone: str, owner: str, card: dict, text: str) -> None:
        self.db.add_comment(card["id"], phone, text[:500])
        self.bot.say(phone, f"💬 Added to *T{card['number']}*: {card['title']}")
        for person in {card["created_by"], card["assignee"]} - {phone, None, ""}:
            self._tell(owner, person, f"💬 *{self._name(owner, phone)}* on *T{card['number']}* ({card['title']}): {text[:500]}\n"
                                      f"_Reply: T{card['number']} comment ..._")

    # ---- deleting: the owner, or whoever made it ----
    def _may_delete(self, phone: str, owner: str, thing: dict) -> bool:
        if phone in (owner, thing["created_by"]):
            return True
        self.bot.say(phone, f"Only {self.people(owner)[owner]} or the person who made it can delete it.")
        return False

    def _ask_delete_task(self, phone: str, owner: str, card: dict) -> None:
        if self._may_delete(phone, owner, card):
            self.bot.wa.send_buttons(phone, f"🗑️ Delete *T{card['number']}*: {card['title']}? Its checklist and comments go too.",
                                     [(f"bd:del:{card['id']}", "🗑️ Delete"), ("bd:keep", "Keep it")])

    def _ask_delete_project(self, phone: str, owner: str, project: dict) -> None:
        if self._may_delete(phone, owner, project):
            count = len(self.db.cards(project["id"]))
            self.bot.wa.send_buttons(phone, f"🗑️ Delete *{project['name']}* for the whole team? {count} "
                                            f"{'task' if count == 1 else 'tasks'} will be deleted too. This can't be undone.",
                                     [(f"bd:delp:{project['id']}", "🗑️ Delete"), ("bd:keep", "Keep it")])

    # ---- reminders and messages ----
    def _name(self, owner: str, phone: str) -> str:
        return self.people(owner).get(phone, "Someone")

    def _book(self, owner: str, sender: str, card: dict) -> str | None:
        """(Re)books the task's reminder, for whoever has it, else whoever made it. Returns who gets it."""
        self.db.cancel_card_reminders(card["id"])
        due, person = parse_iso(card["due_at"]), card["assignee"] or card["created_by"]
        if not due or due <= utcnow() or card["stage"] == "done" or person not in self.people(owner) \
                or not self._reachable(owner, sender, person):
            return None
        project = self.db.project(card["project_id"])["name"]
        self.db.add_reminder(phone=person, task=card["title"], vivid_kind="text", vivid_text=None, topic="task",
                             reminder_text=f"📋 {project} · T{card['number']}: {card['title']}. It's due now.",
                             due_at=card["due_at"], card_id=card["id"], from_phone=sender if sender != person else None)
        return person

    def _tell(self, owner: str, person: str, text: str) -> None:
        """A short update, only to someone who chatted in the last day; the board shows it to everyone else."""
        if person in self.people(owner) and self._reachable(owner, "", person) and self.bot._in_window(person):
            self.bot._notify(person, text)

    def _tell_assignee(self, owner: str, sender: str, card: dict) -> None:
        person = card["assignee"]
        if not person or person == sender or not self._reachable(owner, sender, person):
            return
        project = self.db.project(card["project_id"])["name"]
        with self.bot._as(person):
            due = f", due {self.bot.local_time(parse_iso(card['due_at']))}" if card["due_at"] else ""
            text = f"📋 *{self._name(owner, sender)}* gave you *T{card['number']}*: {card['title']} ({project}{due})"
            try:
                if self.bot._in_window(person):
                    self.bot.wa.send_buttons(person, text + "\n\nSend *my tasks* to see all of yours.",
                                             [(f"bd:doing:{card['id']}", "🟡 Start"), (f"bd:done:{card['id']}", "✅ Done"),
                                              (f"bd:open:{card['id']}", "📝 Open task")])
                else:
                    self.bot.wa.send_template(person, self.bot.template_name, self.bot.template_lang, [text.replace("*", "")],
                                              button_payloads=[f"bd:done:{card['id']}", f"bd:open:{card['id']}"])
            except Exception:
                log.warning("Could not tell someone about their new task", exc_info=True)
