"""SQLite storage for subscribers, reminders and payments.

Fine for one server with a persistent disk. Move to Postgres (e.g. Supabase)
before running more than one instance.
"""

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    phone TEXT PRIMARY KEY,
    name TEXT,
    state TEXT NOT NULL DEFAULT 'idle',
    draft TEXT,
    subscribed_until TEXT,
    last_inbound_at TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reminders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    phone TEXT NOT NULL,
    task TEXT NOT NULL,
    casual_text TEXT,
    vivid_kind TEXT NOT NULL,            -- 'text' or 'voice'
    vivid_text TEXT,                     -- what the user typed (or transcript of the voice note)
    reminder_text TEXT NOT NULL,         -- reporting form, e.g. "Time to call mom to ..."
    audio_path TEXT,
    audio_mime TEXT,
    due_at TEXT NOT NULL,                -- UTC ISO-8601
    status TEXT NOT NULL DEFAULT 'pending', -- pending|sending|awaiting_play|sent|cancelled|failed
    error TEXT,
    created_at TEXT NOT NULL,
    sent_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_reminders_due ON reminders(status, due_at);
CREATE TABLE IF NOT EXISTS message_map (
    wa_message_id TEXT PRIMARY KEY,      -- WhatsApp message id -> reminder it belongs to
    reminder_id INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS processed_messages (
    id TEXT PRIMARY KEY,
    received_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    phone TEXT NOT NULL,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    reminder_id INTEGER,                 -- set when the note mentioned a date/time
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_notes_phone ON notes(phone, id);
CREATE TABLE IF NOT EXISTS transcripts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    phone TEXT NOT NULL,
    title TEXT NOT NULL,
    language TEXT NOT NULL,              -- 'en', 'tw' or 'mixed' (Twi and English)
    text TEXT NOT NULL,                  -- what was said, as recognised
    translation TEXT,                    -- English translation (Twi recordings)
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_transcripts_phone ON transcripts(phone, id);
CREATE TABLE IF NOT EXISTS trial_claims (
    phone_hash TEXT PRIMARY KEY,         -- one-way code of the number: one free trial per number,
    claimed_at TEXT NOT NULL             -- kept after "delete my data" so the trial can't be repeated
);
CREATE TABLE IF NOT EXISTS payments (
    reference TEXT PRIMARY KEY,
    phone TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS invites (     -- codes someone forwards: "OK VIVID ABCDE" (a person) / a group link
    code TEXT PRIMARY KEY,
    owner TEXT NOT NULL,
    kind TEXT NOT NULL,                  -- person | group
    label TEXT NOT NULL,                 -- "Kofi" / "choir"
    member TEXT,                         -- the number the owner typed (person invites)
    used_by TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS circle (      -- people who agreed to get reminders from someone
    owner TEXT NOT NULL,
    member TEXT NOT NULL,
    label TEXT NOT NULL,
    grp TEXT NOT NULL DEFAULT '',        -- '' = one person; otherwise the group's name
    created_at TEXT NOT NULL,
    PRIMARY KEY (owner, member, grp)
);
CREATE TABLE IF NOT EXISTS team (        -- VIVID Business: people covered by the owner's plan
    member TEXT PRIMARY KEY,             -- one team per person
    owner TEXT NOT NULL,
    label TEXT NOT NULL,                 -- what the owner calls them
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS calls (       -- reminders by phone call
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    reminder_id INTEGER NOT NULL,
    payer TEXT NOT NULL,                 -- whose monthly calls it counts against
    campaign TEXT,                       -- Arkesel's id
    status TEXT NOT NULL,                -- SUBMITTED | ANSWERED | NO ANSWER | BUSY | FAILED
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_calls_payer ON calls(payer, created_at);
CREATE TABLE IF NOT EXISTS projects (    -- VIVID Business boards; everyone in the owner's team sees them
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner TEXT NOT NULL,
    name TEXT NOT NULL,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_projects_owner ON projects(owner);
CREATE TABLE IF NOT EXISTS cards (       -- the tasks on a board
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner TEXT NOT NULL,
    project_id INTEGER NOT NULL,
    number INTEGER NOT NULL,             -- "T4", counted per team
    title TEXT NOT NULL,
    stage TEXT NOT NULL DEFAULT 'todo',  -- todo | doing | done
    assignee TEXT,
    due_at TEXT,
    urgent INTEGER NOT NULL DEFAULT 0,
    created_by TEXT NOT NULL,            -- '' once that person deleted their data
    created_at TEXT NOT NULL,
    done_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_cards_number ON cards(owner, number);
CREATE INDEX IF NOT EXISTS idx_cards_project ON cards(project_id);
CREATE TABLE IF NOT EXISTS card_checks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    card_id INTEGER NOT NULL,
    text TEXT NOT NULL,
    done INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_checks_card ON card_checks(card_id);
CREATE TABLE IF NOT EXISTS card_comments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    card_id INTEGER NOT NULL,
    author TEXT NOT NULL,
    text TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_comments_card ON card_comments(card_id);
"""


# Columns added after the first release; added to older databases on start-up.
REMINDER_MIGRATIONS = {
    "who": "TEXT",              # person involved, e.g. "driver Kwame"
    "fired_at": "TEXT",
    "delivery": "TEXT",         # WhatsApp: sent | delivered | read | failed
    "sms_sent_at": "TEXT",
    "outcome": "TEXT",          # done | missed (NULL while upcoming or waiting)
    "outcome_at": "TEXT",
    "sms_count": "INTEGER NOT NULL DEFAULT 0",   # SMS backups sent for this reminder
    "nudge_count": "INTEGER NOT NULL DEFAULT 0",   # extra WhatsApp repeats sent (until Done)
    "last_sent_at": "TEXT",                      # last time the reminder went out on WhatsApp
    "repeat": "TEXT",                            # daily | weekdays | weekly | monthly | yearly (NULL: once)
    "from_phone": "TEXT",                        # set someone else up this reminder ("remind Kofi to...")
    "invite_code": "TEXT",                       # waiting for that person to accept this invite
    "group_id": "TEXT",                          # post it in this WhatsApp group (Groups API)
    "topic": "TEXT",                             # business tools: callback | payment | delivery | order | task
    "alert": "TEXT",                             # chosen for this one: whatsapp | sms | call (NULL: their usual)
    "call_count": "INTEGER NOT NULL DEFAULT 0",  # times the phone was rung
    "card_id": "INTEGER",                        # the project task this reminder is for
    "share_group": "TEXT",                       # name of their own group: they post it with one tap
}
INVITE_MIGRATIONS = {"wa_state": "TEXT",         # real WhatsApp group: creating | ready | NULL (private list)
                     "request_id": "TEXT", "wa_group_id": "TEXT", "invite_link": "TEXT",
                     "window_at": "TEXT",        # last message from anyone in the group (24h window)
                     "wa_members": "INTEGER NOT NULL DEFAULT 0"}
USER_MIGRATIONS = {"plan": "TEXT",               # standard | premium | business (the one who pays)
                   "theme": "TEXT",              # sticky-note theme key (vivid/themes.py)
                   "personality": "TEXT",        # None (friendly) | "auntie"
                   "report_week": "TEXT",        # ISO week of the last weekly report card sent
                   "ref_code": "TEXT",           # their invite code for friends
                   "referred_by": "TEXT",        # phone of the friend who invited them
                   "ref_rewarded": "INTEGER",    # 1 once the inviter got their free week
                   "gift_note": "TEXT",          # "Ama gifted you..." waiting to be shown
                   "brief": "TEXT",              # morning brief: bible | motivation | NULL
                   "alert": "TEXT",              # how they usually want reminders: sms | call | NULL (WhatsApp)
                   "no_calls": "INTEGER",        # 1: never ring this phone
                   "brief_date": "TEXT",         # last day a morning brief went out
                   "page_token": "TEXT", "page_at": "TEXT",       # private Business page: secret in the link, when last sent
                   "week_off": "INTEGER",        # 1: no week table in the morning
                   "week_date": "TEXT",          # last day the morning week table went out
                   # Auto-renew by card (vivid/renewals.py); renew_auth is NULL when it's off
                   "renew_auth": "TEXT",         # Paystack's code for the card (useless without the secret key)
                   "renew_email": "TEXT", "renew_card": "TEXT",   # "Visa ending 4081"
                   "renew_plan": "TEXT", "renew_terms": "TEXT",   # what they agreed to: "3000/30" pesewas/days
                   "renew_notice": "TEXT",       # "<end date>|<when they were told>"
                   "renew_ref": "TEXT",          # a charge whose result isn't known yet
                   "renew_tries": "INTEGER", "renew_tried_at": "TEXT"}
PAYMENT_MIGRATIONS = {"plan": "TEXT", "gift_to": "TEXT", "auto": "TEXT"}   # auto: start | renew | NULL
TRANSCRIPT_MIGRATIONS = {"study": "TEXT"}         # study notes (JSON): summary, key points, questions, flashcards
DELIVERY_RANK = {"failed": 0, "sent": 1, "delivered": 2, "read": 3}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def parse_iso(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


class Database:
    def __init__(self, path: str):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.executescript(SCHEMA)
        # Download links were tried briefly and removed; clear any that are still stored.
        self._conn.execute("DROP TABLE IF EXISTS download_links")
        for table, migrations in (("invites", INVITE_MIGRATIONS), ("reminders", REMINDER_MIGRATIONS), ("users", USER_MIGRATIONS),
                                  ("payments", PAYMENT_MIGRATIONS), ("transcripts", TRANSCRIPT_MIGRATIONS)):
            existing = {row["name"] for row in self._conn.execute(f"PRAGMA table_info({table})")}
            for column, kind in migrations.items():
                if column not in existing:
                    self._conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
        self._lock = RLock()

    def _exec(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        with self._lock:
            return self._conn.execute(sql, params)

    # ---- de-duplication (Meta re-delivers webhooks) ----
    def mark_processed(self, message_id: str) -> bool:
        """Returns False if this WhatsApp message id was already handled."""
        cur = self._exec(
            "INSERT OR IGNORE INTO processed_messages (id, received_at) VALUES (?, ?)",
            (message_id, iso(utcnow())),
        )
        return cur.rowcount == 1

    # ---- users ----
    def get_or_create_user(self, phone: str, name: str | None = None) -> dict:
        self._exec(
            "INSERT OR IGNORE INTO users (phone, name, created_at) VALUES (?, ?, ?)",
            (phone, name, iso(utcnow())),
        )
        if name:
            self._exec("UPDATE users SET name = ? WHERE phone = ?", (name, phone))
        return self.get_user(phone)

    def get_user(self, phone: str) -> dict | None:
        row = self._exec("SELECT * FROM users WHERE phone = ?", (phone,)).fetchone()
        if not row:
            return None
        user = dict(row)
        user["draft"] = json.loads(user["draft"]) if user["draft"] else None
        return user

    def set_user_field(self, phone: str, field: str, value) -> None:
        if field not in ("theme", "personality", "report_week", "ref_code", "referred_by", "ref_rewarded",
                         "gift_note", "brief", "brief_date", "alert", "no_calls", "week_off", "week_date"):
            raise ValueError(field)
        self._exec(f"UPDATE users SET {field} = ? WHERE phone = ?", (value, phone))

    def users_active_since(self, since: datetime) -> list[dict]:
        rows = self._exec("SELECT * FROM users WHERE last_inbound_at >= ?", (iso(since),)).fetchall()
        return [dict(r) for r in rows]

    def count_notes_since(self, phone: str, since: datetime) -> int:
        return self._exec("SELECT COUNT(*) FROM notes WHERE phone = ? AND created_at >= ?",
                          (phone, iso(since))).fetchone()[0]

    def touch_inbound(self, phone: str) -> None:
        self._exec("UPDATE users SET last_inbound_at = ? WHERE phone = ?", (iso(utcnow()), phone))

    def set_state(self, phone: str, state: str, draft: dict | None = None) -> None:
        self._exec(
            "UPDATE users SET state = ?, draft = ? WHERE phone = ?",
            (state, json.dumps(draft) if draft is not None else None, phone),
        )

    def claim_trial(self, phone: str) -> bool:
        """True the first time a number claims its free trial; False ever after."""
        phone_hash = hashlib.sha256(f"vivid-trial:{phone}".encode()).hexdigest()
        cur = self._exec(
            "INSERT OR IGNORE INTO trial_claims (phone_hash, claimed_at) VALUES (?, ?)", (phone_hash, iso(utcnow()))
        )
        return cur.rowcount == 1

    def set_subscribed_until(self, phone: str, until: datetime, plan: str | None = None) -> None:
        self.get_or_create_user(phone)
        self._exec(
            "UPDATE users SET subscribed_until = ?, plan = COALESCE(?, plan) WHERE phone = ?",
            (iso(until), plan, phone),
        )

    # ---- reminders ----
    def add_reminder(self, **fields) -> int:
        fields.setdefault("created_at", iso(utcnow()))
        columns = ", ".join(fields)
        placeholders = ", ".join("?" for _ in fields)
        cur = self._exec(f"INSERT INTO reminders ({columns}) VALUES ({placeholders})", tuple(fields.values()))
        return cur.lastrowid

    def get_reminder(self, reminder_id: int) -> dict | None:
        row = self._exec("SELECT * FROM reminders WHERE id = ?", (reminder_id,)).fetchone()
        return dict(row) if row else None

    def pending_reminders(self, phone: str) -> list[dict]:
        rows = self._exec(
            "SELECT * FROM reminders WHERE phone = ? AND status = 'pending' ORDER BY due_at", (phone,)
        ).fetchall()
        return [dict(r) for r in rows]

    def awaiting_play(self, phone: str) -> list[dict]:
        rows = self._exec(
            "SELECT * FROM reminders WHERE phone = ? AND status = 'awaiting_play' ORDER BY due_at", (phone,)
        ).fetchall()
        return [dict(r) for r in rows]

    def cancel_reminder(self, phone: str, reminder_id: int) -> bool:
        """The person it's for, or the person who set it for them, can cancel it."""
        cur = self._exec(
            "UPDATE reminders SET status = 'cancelled' WHERE id = ? AND (phone = ? OR from_phone = ?)"
            " AND status IN ('pending', 'awaiting_ok')",
            (reminder_id, phone, phone),
        )
        return cur.rowcount == 1

    def claim_due(self, now: datetime) -> list[dict]:
        """Atomically moves due reminders to 'sending' so each fires once."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT id FROM reminders WHERE status = 'pending' AND due_at <= ? ORDER BY due_at", (iso(now),)
            ).fetchall()
            claimed = []
            for row in rows:
                cur = self._conn.execute(
                    "UPDATE reminders SET status = 'sending' WHERE id = ? AND status = 'pending'", (row["id"],)
                )
                if cur.rowcount == 1:
                    claimed.append(self.get_reminder(row["id"]))
            return claimed

    def set_reminder_status(self, reminder_id: int, status: str, error: str | None = None) -> None:
        sent_at = iso(utcnow()) if status == "sent" else None
        fired_at = iso(utcnow()) if status in ("sent", "awaiting_play", "failed") else None
        last_sent = iso(utcnow()) if status in ("sent", "awaiting_play") else None
        self._exec(
            "UPDATE reminders SET status = ?, error = ?, sent_at = COALESCE(?, sent_at),"
            " fired_at = COALESCE(fired_at, ?), last_sent_at = COALESCE(?, last_sent_at) WHERE id = ?",
            (status, error, sent_at, fired_at, last_sent, reminder_id),
        )

    # ---- WhatsApp delivery tracking ----
    def messages_of(self, reminder_id: int) -> list[str]:
        """WhatsApp ids of every message that carried this reminder (first send and each nudge)."""
        rows = self._exec(
            "SELECT wa_message_id FROM message_map WHERE reminder_id = ? ORDER BY rowid", (reminder_id,),
        ).fetchall()
        return [row[0] for row in rows]

    def link_message(self, wa_message_id: str | None, reminder_id: int) -> None:
        if not wa_message_id:
            return
        self._exec(
            "INSERT OR REPLACE INTO message_map (wa_message_id, reminder_id) VALUES (?, ?)",
            (wa_message_id, reminder_id),
        )
        self._exec("UPDATE reminders SET delivery = COALESCE(delivery, 'sent') WHERE id = ?", (reminder_id,))

    def record_delivery(self, wa_message_id: str, status: str) -> dict | None:
        """Applies a WhatsApp status update; never downgrades (read > delivered > sent)."""
        with self._lock:
            row = self._conn.execute(
                "SELECT r.* FROM message_map m JOIN reminders r ON r.id = m.reminder_id WHERE m.wa_message_id = ?",
                (wa_message_id,),
            ).fetchone()
            if not row:
                return None
            current = DELIVERY_RANK.get(row["delivery"] or "", -1)
            new = DELIVERY_RANK.get(status, -1)
            if status == "failed" and current >= DELIVERY_RANK["delivered"]:
                return dict(row)
            if new > current or status == "failed":
                self._conn.execute("UPDATE reminders SET delivery = ? WHERE id = ?", (status, row["id"]))
            return self.get_reminder(row["id"])

    def undelivered_open(self) -> list[dict]:
        """Fired, not yet Done/Missed reminders that WhatsApp hasn't delivered to the phone."""
        rows = self._exec(
            "SELECT * FROM reminders WHERE fired_at IS NOT NULL AND outcome IS NULL"
            " AND status IN ('sent', 'awaiting_play', 'failed') AND group_id IS NULL"
            " AND COALESCE(delivery, 'none') NOT IN ('delivered', 'read')",
        ).fetchall()
        return [dict(r) for r in rows]

    def claim_sms(self, reminder_id: int, expected_count: int) -> bool:
        """Reserves the next SMS backup so it is sent once, even if two ticks overlap."""
        cur = self._exec(
            "UPDATE reminders SET sms_count = sms_count + 1, sms_sent_at = ? WHERE id = ? AND sms_count = ?",
            (iso(utcnow()), reminder_id, expected_count),
        )
        return cur.rowcount == 1

    def release_sms(self, reminder_id: int) -> None:
        self._exec("UPDATE reminders SET sms_count = MAX(sms_count - 1, 0) WHERE id = ?", (reminder_id,))

    # ---- SMS and calls people chose (vivid/calls.py) ----
    def set_alert(self, reminder_id: int, alert: str) -> None:
        self._exec("UPDATE reminders SET alert = ? WHERE id = ?", (alert, reminder_id))

    def just_fired(self, since: datetime) -> list[dict]:
        rows = self._exec("SELECT * FROM reminders WHERE fired_at >= ? AND outcome IS NULL AND group_id IS NULL"
                          " AND status IN ('sent', 'awaiting_play', 'failed') ORDER BY fired_at", (iso(since),)).fetchall()
        return [dict(r) for r in rows]

    def claim_call(self, reminder_id: int, expected: int, new: int) -> bool:
        return self._exec("UPDATE reminders SET call_count = ? WHERE id = ? AND call_count = ?",
                          (new, reminder_id, expected)).rowcount == 1

    def add_call(self, reminder_id: int, payer: str, campaign: str | None, status: str) -> None:
        self._exec("INSERT INTO calls (reminder_id, payer, campaign, status, created_at) VALUES (?, ?, ?, ?, ?)",
                   (reminder_id, payer, campaign, status, iso(utcnow())))

    def last_call(self, reminder_id: int) -> dict | None:
        row = self._exec("SELECT * FROM calls WHERE reminder_id = ? ORDER BY id DESC LIMIT 1", (reminder_id,)).fetchone()
        return dict(row) if row else None

    def set_call_status(self, campaign: str, status: str) -> None:
        self._exec("UPDATE calls SET status = ? WHERE campaign = ? AND status != 'ANSWERED'", (status, campaign))

    def calls_used(self, payer: str, since: datetime) -> int:
        """Answered calls, and those whose result isn't known: the ones that may cost money."""
        return self._exec("SELECT COUNT(*) FROM calls WHERE payer = ? AND created_at >= ? AND status IN ('ANSWERED', 'SUBMITTED')",
                          (payer, iso(since))).fetchone()[0]

    # ---- nudge: repeat delivered reminders until Done ----
    def nudge_due(self, sent_before: datetime, max_repeats: int) -> list[dict]:
        """Reminders that reached the phone, aren't Done yet, and were last sent long enough ago."""
        rows = self._exec(
            "SELECT * FROM reminders WHERE status = 'sent' AND outcome IS NULL AND nudge_count < ?"
            " AND delivery IN ('delivered', 'read') AND last_sent_at IS NOT NULL AND last_sent_at <= ?",
            (max_repeats, iso(sent_before)),
        ).fetchall()
        return [dict(r) for r in rows]

    def claim_nudge(self, reminder_id: int, expected_count: int) -> bool:
        cur = self._exec(
            "UPDATE reminders SET nudge_count = nudge_count + 1, last_sent_at = ? WHERE id = ? AND nudge_count = ?",
            (iso(utcnow()), reminder_id, expected_count),
        )
        return cur.rowcount == 1

    # ---- Done / Missed / Upcoming ----
    def set_outcome(self, phone: str, reminder_id: int, outcome: str) -> bool:
        cur = self._exec(
            "UPDATE reminders SET outcome = ?, outcome_at = ? WHERE id = ? AND phone = ?"
            " AND fired_at IS NOT NULL AND status != 'cancelled'",
            (outcome, iso(utcnow()), reminder_id, phone),
        )
        return cur.rowcount == 1

    def finish_early(self, phone: str, reminder_id: int) -> dict | None:
        """A business item dealt with before it was due (they've already paid, already collected...)."""
        cur = self._exec("UPDATE reminders SET status = 'sent', fired_at = ?, outcome = 'done', outcome_at = ?"
                         " WHERE id = ? AND phone = ? AND status = 'pending' AND topic IS NOT NULL",
                         (iso(utcnow()), iso(utcnow()), reminder_id, phone))
        return self.get_reminder(reminder_id) if cur.rowcount == 1 else None

    def snooze_reminder(self, phone: str, reminder_id: int, due: datetime) -> bool:
        """Puts a reminder that already went off back in the queue for a new time."""
        cur = self._exec(
            "UPDATE reminders SET status = 'pending', due_at = ?, fired_at = NULL, sent_at = NULL, delivery = NULL,"
            " nudge_count = 0, last_sent_at = NULL, sms_count = 0, call_count = 0, outcome = NULL, outcome_at = NULL"
            " WHERE id = ? AND phone = ? AND status != 'cancelled' AND fired_at IS NOT NULL"
            " AND (outcome IS NULL OR outcome = 'missed')",
            (iso(due), reminder_id, phone),
        )
        return cur.rowcount == 1

    def latest_snoozable(self, phone: str) -> dict | None:
        """The most recent reminder that went off and isn't Done (Missed ones can be snoozed too)."""
        row = self._exec(
            "SELECT * FROM reminders WHERE phone = ? AND fired_at IS NOT NULL AND status != 'cancelled'"
            " AND (outcome IS NULL OR outcome = 'missed') ORDER BY fired_at DESC LIMIT 1",
            (phone,),
        ).fetchone()
        return dict(row) if row else None

    def latest_open(self, phone: str) -> dict | None:
        row = self._exec(
            "SELECT * FROM reminders WHERE phone = ? AND fired_at IS NOT NULL AND outcome IS NULL"
            " AND status != 'cancelled' ORDER BY fired_at DESC LIMIT 1",
            (phone,),
        ).fetchone()
        return dict(row) if row else None

    def sweep_missed(self, fired_before: datetime) -> int:
        cur = self._exec(
            "UPDATE reminders SET outcome = 'missed', outcome_at = ? WHERE outcome IS NULL"
            " AND fired_at IS NOT NULL AND fired_at <= ? AND status != 'cancelled'",
            (iso(utcnow()), iso(fired_before)),
        )
        return cur.rowcount

    def finished_since(self, phone: str, since: datetime) -> list[dict]:
        rows = self._exec(
            "SELECT * FROM reminders WHERE phone = ? AND fired_at IS NOT NULL AND status != 'cancelled'"
            " AND fired_at >= ? ORDER BY fired_at DESC",
            (phone, iso(since)),
        ).fetchall()
        return [dict(r) for r in rows]

    # ---- data deletion ----
    def delete_user_data(self, phone: str) -> list[str]:
        """Deletes a subscriber's profile and reminders. Returns saved voice-note paths to remove.

        Payment records (reference + phone) are kept for accounting, as the privacy page says.
        """
        with self._lock:
            paths = [
                r["audio_path"] for r in self._conn.execute(
                    "SELECT audio_path FROM reminders WHERE phone = ? AND audio_path IS NOT NULL", (phone,)
                ).fetchall()
            ]
            self._conn.execute(
                "DELETE FROM message_map WHERE reminder_id IN (SELECT id FROM reminders WHERE phone = ?)", (phone,)
            )
            self._conn.execute("DELETE FROM calls WHERE payer = ? OR reminder_id IN"
                               " (SELECT id FROM reminders WHERE phone = ?)", (phone, phone))
            self._conn.execute("DELETE FROM reminders WHERE phone = ?", (phone,))
            self._conn.execute("DELETE FROM notes WHERE phone = ?", (phone,))
            self._conn.execute("DELETE FROM transcripts WHERE phone = ?", (phone,))
            self._conn.execute("DELETE FROM circle WHERE owner = ? OR member = ?", (phone, phone))
            self._conn.execute("DELETE FROM invites WHERE owner = ?", (phone,))
            self._conn.execute("DELETE FROM team WHERE owner = ? OR member = ?", (phone, phone))
            for project in self.projects(phone):
                self.delete_project(project["id"])
            # In someone else's team, their tasks stay on the board without them.
            self._conn.execute("UPDATE cards SET assignee = NULL WHERE assignee = ?", (phone,))
            self._conn.execute("UPDATE cards SET created_by = '' WHERE created_by = ?", (phone,))
            self._conn.execute("UPDATE projects SET created_by = '' WHERE created_by = ?", (phone,))
            self._conn.execute("DELETE FROM card_comments WHERE author = ?", (phone,))
            self._conn.execute("UPDATE reminders SET status = 'cancelled' WHERE from_phone = ?"
                               " AND status IN ('pending', 'awaiting_ok')", (phone,))
            self._conn.execute("DELETE FROM users WHERE phone = ?", (phone,))
            return paths

    # ---- sticky notes ----
    def add_note(self, phone: str, title: str, body: str, reminder_id: int | None = None) -> int:
        cur = self._exec(
            "INSERT INTO notes (phone, title, body, reminder_id, created_at) VALUES (?, ?, ?, ?, ?)",
            (phone, title, body, reminder_id, iso(utcnow())),
        )
        return cur.lastrowid

    # ---- transcripts ----
    def add_transcript(self, phone: str, title: str, language: str, text: str, translation: str | None) -> int:
        cur = self._exec(
            "INSERT INTO transcripts (phone, title, language, text, translation, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (phone, title, language, text, translation, iso(utcnow())),
        )
        return cur.lastrowid

    def get_transcript(self, phone: str, transcript_id: int) -> dict | None:
        row = self._exec("SELECT * FROM transcripts WHERE id = ? AND phone = ?", (transcript_id, phone)).fetchone()
        return dict(row) if row else None

    def list_transcripts(self, phone: str, limit: int = 15) -> list[dict]:
        rows = self._exec("SELECT * FROM transcripts WHERE phone = ? ORDER BY id DESC LIMIT ?", (phone, limit))
        return [dict(r) for r in rows.fetchall()]

    def set_transcript_study(self, transcript_id: int, study_json: str) -> None:
        self._exec("UPDATE transcripts SET study = ? WHERE id = ?", (study_json, transcript_id))

    def delete_transcript(self, phone: str, transcript_id: int) -> bool:
        cur = self._exec("DELETE FROM transcripts WHERE id = ? AND phone = ?", (transcript_id, phone))
        return cur.rowcount == 1

    def get_note(self, phone: str, note_id: int) -> dict | None:
        row = self._exec("SELECT * FROM notes WHERE id = ? AND phone = ?", (note_id, phone)).fetchone()
        return dict(row) if row else None

    def list_notes(self, phone: str, limit: int = 15) -> list[dict]:
        rows = self._exec(
            "SELECT * FROM notes WHERE phone = ? ORDER BY id DESC LIMIT ?", (phone, limit)
        ).fetchall()
        return [dict(r) for r in rows]

    def notes_with_reminders(self, phone: str, limit: int = 2000) -> list[dict]:
        """Notes, newest first, each with its reminder's due time (reminder_due) if it has a live one."""
        rows = self._exec(
            "SELECT n.*, CASE WHEN r.status != 'cancelled' THEN r.due_at END AS reminder_due "
            "FROM notes n LEFT JOIN reminders r ON r.id = n.reminder_id "
            "WHERE n.phone = ? ORDER BY n.id DESC LIMIT ?", (phone, limit),
        ).fetchall()
        return [dict(r) for r in rows]

    def count_notes(self, phone: str) -> int:
        return self._exec("SELECT COUNT(*) FROM notes WHERE phone = ?", (phone,)).fetchone()[0]

    def delete_note(self, phone: str, note_id: int) -> dict | None:
        """Deletes a note; returns it (so a linked reminder can be cancelled), or None if not found."""
        note = self.get_note(phone, note_id)
        if note:
            self._exec("DELETE FROM notes WHERE id = ? AND phone = ?", (note_id, phone))
        return note

    # ---- payments ----
    def add_payment(self, reference: str, phone: str, plan: str = "standard", gift_to: str | None = None,
                    auto: str | None = None) -> None:
        self._exec(
            "INSERT OR IGNORE INTO payments (reference, phone, status, created_at, plan, gift_to, auto)"
            " VALUES (?, ?, 'initialized', ?, ?, ?, ?)",
            (reference, phone, iso(utcnow()), plan, gift_to, auto),
        )

    def get_payment(self, reference: str) -> dict | None:
        row = self._exec("SELECT * FROM payments WHERE reference = ?", (reference,)).fetchone()
        return dict(row) if row else None

    def set_renewal(self, phone: str, **fields) -> None:
        if not all(f.startswith("renew_") and f in USER_MIGRATIONS for f in fields):
            raise ValueError(fields)
        self._exec(f"UPDATE users SET {', '.join(f + ' = ?' for f in fields)} WHERE phone = ?", (*fields.values(), phone))

    def users_to_renew(self, ends_before: datetime, ended_after: datetime) -> list[dict]:
        """Subscribers whose plan ends soon (or just ended), and anyone with a charge still unsettled."""
        rows = self._exec("SELECT * FROM users WHERE renew_ref IS NOT NULL OR (plan IN ('standard', 'premium', 'business')"
                          " AND subscribed_until < ? AND subscribed_until > ?)", (iso(ends_before), iso(ended_after)))
        return [dict(r) for r in rows.fetchall()]

    def paid_count(self, phone: str) -> int:
        """Payments a number made for itself (gifts it bought for others don't count)."""
        return self._exec("SELECT COUNT(*) FROM payments WHERE phone = ? AND status = 'paid' AND gift_to IS NULL",
                          (phone,)).fetchone()[0]

    # ---- sharing: invites, circles, groups ----
    def add_invite(self, code: str, owner: str, kind: str, label: str, member: str | None = None) -> None:
        self._exec("INSERT INTO invites (code, owner, kind, label, member, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                   (code, owner, kind, label, member, iso(utcnow())))

    def get_invite(self, code: str) -> dict | None:
        row = self._exec("SELECT * FROM invites WHERE code = ?", (code.upper(),)).fetchone()
        return dict(row) if row else None

    def update_group(self, code: str, **fields) -> None:
        if not set(fields) <= set(INVITE_MIGRATIONS):
            raise ValueError(fields)
        sets = ", ".join(f"{f} = ?" for f in fields)
        self._exec(f"UPDATE invites SET {sets} WHERE code = ?", (*fields.values(), code))

    def creating_group(self, request_id: str, subject: str) -> dict | None:
        """The group a "created" webhook is about: by request id, else by name if only one is waiting."""
        rows = [dict(r) for r in self._exec("SELECT * FROM invites WHERE wa_state = 'creating'").fetchall()]
        match = [r for r in rows if request_id and r["request_id"] == request_id]
        match = match or [r for r in rows if not r["request_id"] and r["label"] == subject]
        return match[0] if len(match) == 1 else None

    def wa_group(self, group_id: str) -> dict | None:
        row = self._exec("SELECT * FROM invites WHERE wa_group_id = ?", (group_id,)).fetchone()
        return dict(row) if row else None

    def group_to_share(self, reminder_id: int, name: str) -> dict:
        """A group post that couldn't go out: the organiser posts it themselves instead."""
        self._exec("UPDATE reminders SET group_id = NULL, share_group = ? WHERE id = ?", (name, reminder_id))
        return self.get_reminder(reminder_id)

    def use_invite(self, code: str, phone: str) -> None:
        self._exec("UPDATE invites SET used_by = ? WHERE code = ?", (phone, code.upper()))

    def group_invite(self, owner: str, name: str) -> dict | None:
        row = self._exec("SELECT * FROM invites WHERE owner = ? AND kind = 'group' AND lower(label) = lower(?)",
                         (owner, name)).fetchone()
        return dict(row) if row else None

    def groups_of(self, owner: str) -> list[dict]:
        rows = self._exec(
            "SELECT i.label, i.code, i.wa_state, i.wa_members, (SELECT COUNT(*) FROM circle c WHERE c.owner = i.owner AND c.grp = i.label)"
            " AS members FROM invites i WHERE i.owner = ? AND i.kind = 'group' ORDER BY i.label", (owner,)).fetchall()
        return [dict(r) for r in rows]

    def delete_group(self, owner: str, name: str) -> bool:
        group = self.group_invite(owner, name)
        if not group:
            return False
        self._exec("DELETE FROM circle WHERE owner = ? AND grp = ?", (owner, group["label"]))
        self._exec("DELETE FROM invites WHERE code = ?", (group["code"],))
        if group.get("wa_group_id"):
            self._exec("UPDATE reminders SET status = 'cancelled' WHERE group_id = ? AND status = 'pending'",
                       (group["wa_group_id"],))
        return True

    def add_to_circle(self, owner: str, member: str, label: str, grp: str = "") -> None:
        self._exec("INSERT OR REPLACE INTO circle (owner, member, label, grp, created_at) VALUES (?, ?, ?, ?, ?)",
                   (owner, member, label, grp, iso(utcnow())))

    def circle_member(self, owner: str, label: str = "", member: str = "") -> dict | None:
        """Someone who accepted `owner`'s reminders, by name ("Kofi") or by number."""
        row = self._exec(
            "SELECT * FROM circle WHERE owner = ? AND grp = '' AND (lower(label) = lower(?) OR member = ?)",
            (owner, label, member)).fetchone()
        return dict(row) if row else None

    def group_members(self, owner: str, group: str) -> list[str]:
        rows = self._exec("SELECT member FROM circle WHERE owner = ? AND grp = ?", (owner, group)).fetchall()
        return [r["member"] for r in rows]

    def leave_circles(self, member: str) -> int:
        """Stops all reminders from other people: leaves every circle and cancels what they set."""
        cur = self._exec("DELETE FROM circle WHERE member = ?", (member,))
        self._exec("UPDATE reminders SET status = 'cancelled' WHERE phone = ? AND from_phone IS NOT NULL"
                   " AND status IN ('pending', 'awaiting_ok')", (member,))
        return cur.rowcount

    # ---- VIVID Business teams ----
    def team_of(self, member: str) -> dict | None:
        row = self._exec("SELECT * FROM team WHERE member = ?", (member,)).fetchone()
        return dict(row) if row else None

    def team_members(self, owner: str) -> list[dict]:
        rows = self._exec("SELECT * FROM team WHERE owner = ? ORDER BY lower(label)", (owner,)).fetchall()
        return [dict(r) for r in rows]

    def team_invites(self, owner: str) -> list[dict]:
        """Staff who were added but haven't accepted yet."""
        rows = self._exec("SELECT * FROM invites WHERE owner = ? AND kind = 'team' AND used_by IS NULL"
                          " ORDER BY lower(label)", (owner,)).fetchall()
        return [dict(r) for r in rows]

    def join_team(self, owner: str, member: str, label: str) -> None:
        self._exec("INSERT OR REPLACE INTO team (member, owner, label, created_at) VALUES (?, ?, ?, ?)",
                   (member, owner, label, iso(utcnow())))
        self.add_to_circle(owner, member, label)

    def leave_team(self, owner: str, member: str) -> int:
        """Out of the team (or no longer invited): the owner's reminders for them stop too.
        Returns how many unfinished project tasks nobody has now."""
        with self._lock:
            self._conn.execute(
                "UPDATE reminders SET status = 'cancelled' WHERE phone = ? AND COALESCE(outcome, '') != 'done'"
                " AND card_id IN (SELECT id FROM cards WHERE owner = ?)", (member, owner))
            freed = self._conn.execute("UPDATE cards SET assignee = NULL WHERE owner = ? AND assignee = ? AND stage != 'done'",
                                       (owner, member)).rowcount
        self._exec("DELETE FROM team WHERE owner = ? AND member = ?", (owner, member))
        self._exec("DELETE FROM invites WHERE owner = ? AND member = ? AND kind = 'team'", (owner, member))
        self._exec("DELETE FROM circle WHERE owner = ? AND member = ? AND grp = ''", (owner, member))
        self._exec("UPDATE reminders SET status = 'cancelled' WHERE phone = ? AND from_phone = ?"
                   " AND status IN ('pending', 'awaiting_ok')", (member, owner))
        return freed

    # ---- projects (boards) and their tasks ----
    def add_project(self, owner: str, name: str, created_by: str) -> int:
        return self._exec("INSERT INTO projects (owner, name, created_by, created_at) VALUES (?, ?, ?, ?)",
                          (owner, name, created_by, iso(utcnow()))).lastrowid

    def project(self, project_id: int) -> dict | None:
        row = self._exec("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        return dict(row) if row else None

    def projects(self, owner: str) -> list[dict]:
        return [dict(r) for r in self._exec("SELECT * FROM projects WHERE owner = ? ORDER BY id DESC", (owner,)).fetchall()]

    def delete_project(self, project_id: int) -> None:
        with self._lock:
            for card in self.cards(project_id):
                self.delete_card(card["id"])
            self._conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))

    def add_card(self, owner: str, **fields) -> int:
        with self._lock:
            number = self._conn.execute("SELECT COALESCE(MAX(number), 0) + 1 FROM cards WHERE owner = ?", (owner,)).fetchone()[0]
            fields |= {"owner": owner, "number": number, "created_at": iso(utcnow())}
            return self._conn.execute(f"INSERT INTO cards ({', '.join(fields)}) VALUES ({', '.join('?' for _ in fields)})",
                                      tuple(fields.values())).lastrowid

    _CARD = "SELECT c.*, (SELECT COUNT(*) FROM card_comments m WHERE m.card_id = c.id) AS comments FROM cards c WHERE "
    _CARD_ORDER = " ORDER BY c.urgent DESC, c.due_at IS NULL, c.due_at, c.number"

    def card(self, card_id: int) -> dict | None:
        row = self._exec(self._CARD + "c.id = ?", (card_id,)).fetchone()
        return dict(row) if row else None

    def card_by_number(self, owner: str, number: int) -> dict | None:
        row = self._exec(self._CARD + "c.owner = ? AND c.number = ?", (owner, number)).fetchone()
        return dict(row) if row else None

    def cards(self, project_id: int) -> list[dict]:
        return [dict(r) for r in self._exec(self._CARD + "c.project_id = ?" + self._CARD_ORDER, (project_id,)).fetchall()]

    def cards_of(self, owner: str, person: str) -> list[dict]:
        """What this person still has to do, in every project."""
        return [dict(r) for r in self._exec(self._CARD + "c.owner = ? AND c.assignee = ? AND c.stage != 'done'"
                                            + self._CARD_ORDER, (owner, person)).fetchall()]

    def count_cards(self, owner: str) -> int:
        return self._exec("SELECT COUNT(*) FROM cards WHERE owner = ?", (owner,)).fetchone()[0]

    def set_card(self, card_id: int, **fields) -> None:
        if not set(fields) <= {"title", "stage", "assignee", "due_at", "urgent", "project_id", "done_at"}:
            raise ValueError(fields)
        self._exec(f"UPDATE cards SET {', '.join(f + ' = ?' for f in fields)} WHERE id = ?", (*fields.values(), card_id))

    def delete_card(self, card_id: int) -> None:
        with self._lock:
            self.cancel_card_reminders(card_id)
            self._conn.execute("DELETE FROM card_checks WHERE card_id = ?", (card_id,))
            self._conn.execute("DELETE FROM card_comments WHERE card_id = ?", (card_id,))
            self._conn.execute("DELETE FROM cards WHERE id = ?", (card_id,))

    def cancel_card_reminders(self, card_id: int) -> None:
        self._exec("UPDATE reminders SET status = 'cancelled' WHERE card_id = ? AND COALESCE(outcome, '') != 'done'", (card_id,))

    def finish_card_reminders(self, card_id: int) -> None:
        now = iso(utcnow())
        self._exec("UPDATE reminders SET status = 'sent', fired_at = COALESCE(fired_at, ?), outcome = 'done', outcome_at = ?"
                   " WHERE card_id = ? AND status != 'cancelled' AND COALESCE(outcome, '') != 'done'", (now, now, card_id))

    def add_check(self, card_id: int, text: str) -> None:
        self._exec("INSERT INTO card_checks (card_id, text) VALUES (?, ?)", (card_id, text))

    def card_checks(self, card_id: int) -> list[dict]:
        return [dict(r) for r in self._exec("SELECT * FROM card_checks WHERE card_id = ? ORDER BY id", (card_id,)).fetchall()]

    def tick(self, check_id: int, done: bool) -> None:
        self._exec("UPDATE card_checks SET done = ? WHERE id = ?", (int(done), check_id))

    def add_comment(self, card_id: int, author: str, text: str) -> None:
        self._exec("INSERT INTO card_comments (card_id, author, text, created_at) VALUES (?, ?, ?, ?)",
                   (card_id, author, text, iso(utcnow())))

    def card_comments(self, card_id: int) -> list[dict]:
        return [dict(r) for r in self._exec("SELECT * FROM card_comments WHERE card_id = ? ORDER BY id", (card_id,)).fetchall()]

    def tasks_set(self, owner: str, since: datetime) -> list[dict]:
        """Reminders this person set for others: still to come, or gone off since then."""
        rows = self._exec("SELECT * FROM reminders WHERE from_phone = ? AND phone != ? AND status != 'cancelled'"
                          " AND (fired_at IS NULL OR fired_at >= ?) ORDER BY due_at", (owner, owner, iso(since)))
        return [dict(r) for r in rows.fetchall()]

    def open_by_topic(self, phone: str, topic: str) -> list[dict]:
        rows = self._exec("SELECT * FROM reminders WHERE phone = ? AND topic = ? AND status != 'cancelled'"
                          " AND COALESCE(outcome, '') != 'done' ORDER BY due_at", (phone, topic))
        return [dict(r) for r in rows.fetchall()]

    def accept_invite_reminders(self, code: str, phone: str) -> list[dict]:
        """Reminders that were waiting for this invite: now they're the accepter's, and switched on."""
        rows = self._exec("SELECT id FROM reminders WHERE invite_code = ? AND status = 'awaiting_ok'",
                          (code.upper(),)).fetchall()
        ids = [r["id"] for r in rows]
        for rid in ids:
            self._exec("UPDATE reminders SET phone = ?, status = 'pending', invite_code = NULL WHERE id = ?",
                       (phone, rid))
        return [self.get_reminder(rid) for rid in ids]

    def find_user_by_ref(self, code: str) -> dict | None:
        row = self._exec("SELECT * FROM users WHERE ref_code = ?", (code.upper(),)).fetchone()
        return dict(row) if row else None

    # ---- the Business week table (week.py) ----
    def set_page(self, phone: str, token: str, sent_at: datetime) -> None:
        self._exec("UPDATE users SET page_token = ?, page_at = ? WHERE phone = ?", (token, iso(sent_at), phone))

    def user_by_page(self, token: str) -> dict | None:
        row = self._exec("SELECT * FROM users WHERE page_token = ?", (token,)).fetchone()
        return dict(row) if row else None

    def week_people(self, owner_numbers=()) -> list[dict]:
        """Everyone who may have Business and wants the table each morning."""
        extra = tuple(owner_numbers)
        rows = self._exec("SELECT * FROM users WHERE week_off IS NULL AND (plan = 'business' OR phone IN (SELECT member FROM team)"
                          f" OR phone IN ({', '.join('?' for _ in extra)}))", extra)
        return [dict(r) for r in rows.fetchall()]

    def week_reminders(self, phone: str, since: datetime, until: datetime) -> list[dict]:
        """Reminders for this person or set by them, but not those of project tasks (the task itself is shown)."""
        rows = self._exec("SELECT * FROM reminders WHERE (phone = ? OR from_phone = ?) AND card_id IS NULL"
                          " AND status NOT IN ('cancelled', 'awaiting_ok') AND due_at < ?"
                          " AND (due_at >= ? OR (status = 'pending' AND repeat IS NOT NULL)) ORDER BY due_at",
                          (phone, phone, iso(until), iso(since)))
        return [dict(r) for r in rows.fetchall()]

    def users_with_brief(self) -> list[dict]:
        rows = self._exec("SELECT * FROM users WHERE brief IS NOT NULL").fetchall()
        return [dict(r) for r in rows]

    def complete_payment(self, reference: str) -> tuple[str, str] | None:
        """Marks a payment paid once; returns (phone, plan), or None if unknown/already paid."""
        with self._lock:
            row = self._conn.execute(
                "SELECT phone, status, plan FROM payments WHERE reference = ?", (reference,)
            ).fetchone()
            if not row or row["status"] == "paid":
                return None
            self._conn.execute("UPDATE payments SET status = 'paid' WHERE reference = ?", (reference,))
            return row["phone"], row["plan"] or "standard"
