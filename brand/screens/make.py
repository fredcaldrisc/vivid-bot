"""Makes the desktop, laptop and phone pictures on the VIVID Business page.

Three example teams send their messages to a private test copy of VIVID (nothing goes to WhatsApp or the live
service), and each picture is the page VIVID makes from them. The test copy has no AI, so this script says what each
task message means, and fills in the due dates and the reminders.
Run after changing how the week page looks:  venv/Scripts/python brand/screens/make.py
"""
import io
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path
from types import SimpleNamespace

from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))
import test_app  # noqa: E402
from vivid import week  # noqa: E402
from vivid.db import iso  # noqa: E402

CHROME = next(p for p in (r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                          r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe") if Path(p).exists())
OWNER = test_app.PHONE

# Days are counted from `now`; a task is (project, words, who, day, time, done).
TEAMS = {
    "desktop": dict(
        size=(1360, 850), sharp=2, dark=False, now=datetime(2027, 1, 13, 10, 20), first_day=-2, viewer="",
        staff=["Ama", "Kofi", "Yaw", "Esi"],
        tasks=[("Annual audit", "Collect December receipts", "Yaw", -2, "10:00", True),
               ("Annual audit", "Reconcile the bank statements", "Ama", -1, "15:00", True),
               ("Annual audit", "Prepare the asset list", "Kofi", -1, "12:00", False),
               ("Annual audit", "Send files to the auditors", "Kofi", 2, "17:00", False),
               ("2027 budget", "Get figures from each unit", "Esi", 0, "16:00", False),
               ("2027 budget", "Draft the budget report", "Ama", 1, "14:00", False),
               ("2027 budget", "Present to management", "", 2, "10:00", False),
               ("Payroll January", "Confirm overtime hours", "Yaw", 1, "11:00", False),
               ("Payroll January", "Update staff bank details", "Esi", -2, "13:00", True)],
        reminders=[("Weekly finance meeting", -2, "09:00", True), ("Call the auditors", 0, "11:30", False),
                   ("Pay the withholding tax", 2, "09:00", False), ("Renew the office insurance", 1, "09:30", False)]),
    "laptop": dict(
        size=(1180, 738), sharp=2, dark=True, now=datetime(2027, 1, 21, 8, 5), first_day=0, viewer="",
        staff=["Akosua", "Kwame", "Efua"],
        tasks=[("Kasoa shop opening", "Paint the shop front", "Kwame", 0, "15:00", False),
               ("Kasoa shop opening", "Print the price list", "Efua", 1, "12:00", False),
               ("Kasoa shop opening", "Arrange the shelves", "Kwame", 2, "10:00", False),
               ("Kasoa shop opening", "Opening day", "", 4, "09:00", False),
               ("Kasoa shop opening", "Sign the rent agreement", "Akosua", -3, "09:00", True),
               ("Easter stock", "Ask suppliers for prices", "Akosua", 1, "16:00", False),
               ("Easter stock", "Pay the deposit", "", 5, "11:00", False)],
        reminders=[("Mr Mensah to collect 12 chairs", 0, "10:00", False), ("Follow up Adjoa's payment, GHS 850", 1, "09:00", False),
                   ("Deliver fridge to Madina", 2, "14:00", False), ("Count the stock", 6, "17:00", False)]),
    "phone": dict(
        size=(390, 800), sharp=3, dark=False, now=datetime(2027, 1, 26, 7, 10), first_day=0, viewer="Abena",
        staff=["Abena", "Kojo", "Selorm"],
        tasks=[("Speech Day", "Invite the guest speaker", "Abena", 0, "14:00", False),
               ("Speech Day", "Rehearse the choir", "Selorm", 1, "15:30", False),
               ("Speech Day", "Book the canopies", "Kojo", -1, "12:00", True),
               ("Speech Day", "Order the prizes", "Abena", 2, "13:00", False),
               ("Mock exams", "Print the Maths papers", "Kojo", 1, "10:00", False),
               ("Mock exams", "Set the timetable", "Abena", -4, "10:00", True)],
        reminders=[("Mark Form 2 essays", 0, "18:00", False), ("Staff meeting", 1, "08:00", False),
                   ("Submit the term report", 3, "12:00", False)]),
}


def page_for(name: str, folder: Path) -> str:
    """Sends the team's messages to a test copy of VIVID and returns the week page it makes."""
    team = TEAMS[name]
    client, bot, wa = test_app.env.__wrapped__(folder)
    now = team["now"].replace(tzinfo=timezone.utc)       # Ghana's clock is UTC
    at = lambda day, clock: iso(datetime.combine((now + timedelta(days=day)).date(), datetime.strptime(clock, "%H:%M").time(), timezone.utc))
    bot.extend_subscription(OWNER, plan="business")
    numbers = {}
    for n, person in enumerate(team["staff"]):
        numbers[person] = f"23320111220{n}"
        test_app.webhook(client, test_app.text_msg(f"add staff {person} 020111220{n}"))
        code = next(i["code"] for i in bot.db.team_invites(OWNER) if i["label"] == person)
        test_app.webhook(client, {**test_app.text_msg(f"OK VIVID {code}"), "from": numbers[person]})
    for project in dict.fromkeys(t[0] for t in team["tasks"]):
        test_app.webhook(client, test_app.text_msg(f"new project {project}"))
    for n, (project, words, person, day, clock, done) in enumerate(team["tasks"], 1):
        read = SimpleNamespace(title=words, project=project, person=person, urgent=False, repeats=False, checklist=[], due_local="")
        bot.ai.read_task = lambda *a, read=read: read
        test_app.webhook(client, test_app.text_msg(f"add task {words} to {project}" + (f" for {person}" if person else "")))
        card = bot.db._exec("SELECT * FROM cards WHERE number = ?", (n,)).fetchone()
        assert card and card["title"].lower() == words.lower(), (words, card and card["title"], wa.last_text())
        if done:
            test_app.webhook(client, test_app.text_msg(f"T{n} done"))
        bot.db.set_card(card["id"], due_at=at(day, clock))
    viewer = numbers.get(team["viewer"], OWNER)
    for words, day, clock, done in team["reminders"]:
        bot.db.add_reminder(phone=viewer, task=words, vivid_kind="text", vivid_text=None, reminder_text=words, due_at=at(day, clock),
                            **({"status": "fired", "outcome": "done"} if done else {}))
    bot.db._exec("UPDATE projects SET created_at = ?", (iso(now - timedelta(days=20)),))
    bot.now_local, real = (lambda: now.astimezone(bot.tz)), week.utcnow
    week.utcnow = lambda: now
    try:
        bot.week.base_url = "https://vividreminders.com"
        token = bot.week.link(viewer).rsplit("/", 1)[-1]
        first = (now + timedelta(days=team["first_day"])).date().isoformat()
        answer = client.get(f"/w/{token}?from={first}")
        assert answer.status_code == 200
        return answer.get_data(as_text=True)
    finally:
        week.utcnow = real


def shoot(name: str, page: str, folder: Path) -> None:
    (width, height), sharp, dark = TEAMS[name]["size"], TEAMS[name]["sharp"], TEAMS[name]["dark"]
    page = page.replace("/logo-64.png", (HERE.parent / "vivid-icon-256.png").as_uri())
    # The page follows the light or dark setting of the person's own device; here each picture picks one.
    page = page.replace("(prefers-color-scheme:dark)", "all" if dark else "not all")
    # The page sits in a frame of the exact screen width, because Chrome's own window can't be as narrow as a phone.
    (folder / f"{name}.html").write_text(
        f'<body style="margin:0;overflow:hidden"><iframe style="border:0;display:block;width:{width}px;height:{height}px" '
        f'scrolling="no" srcdoc="{escape(page)}"></iframe></body>', encoding="utf8")
    png = folder / f"{name}.png"
    subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--force-device-scale-factor={sharp}",
                    f"--user-data-dir={folder / ('chrome-' + name)}", f"--window-size={max(width, 520)},{height + 120}",
                    f"--screenshot={png}", (folder / f"{name}.html").as_uri()], capture_output=True, timeout=50, check=True)
    img = Image.open(io.BytesIO(png.read_bytes())).convert("RGB").crop((0, 0, width * sharp, height * sharp))
    img.save(HERE / f"{name}.webp", "WEBP", quality=88, method=6)
    print(name, img.size, f"{(HERE / f'{name}.webp').stat().st_size // 1024} KB")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        pages = {}
        for name in TEAMS:
            (Path(tmp) / name).mkdir()
            pages[name] = page_for(name, Path(tmp) / name)
        with ThreadPoolExecutor(3) as pool:
            list(pool.map(lambda n: shoot(n, pages[n], Path(tmp)), TEAMS))
