"""Makes the desktop, laptop and phone pictures on the VIVID Business page from the real week page, with example work.

Run after changing how the week page looks:  venv/Scripts/python brand/screens/make.py
"""
import io
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from html import escape
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))
from vivid.week import Item, Table, render_page  # noqa: E402

CHROME = next(p for p in (r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                          r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe") if Path(p).exists())
# name: page width, page height, picture width
SCREENS = {"desktop": (1360, 765, 1456), "laptop": (1120, 700, 1000), "phone": (390, 800, 560)}


def example() -> Table:
    mon = date(2027, 1, 11)
    d = [mon + timedelta(days=n) for n in range(7)]
    task = lambda n, ref, text, time, who, project, state="": Item("task", text, d[n], time, who, state, ref, project)
    reminder = lambda n, text, time, who, state="": Item("reminder", text, d[n], time, who, state)
    return Table(start=mon, today=d[2], days={
        d[0]: [task(0, "T1", "Collect the receipts", "10:00 AM", "Yaw", "Annual audit", "done"),
               reminder(0, "Weekly meeting", "9:00 AM", "Staff", "done")],
        d[1]: [task(1, "T3", "Book the meeting room", "2:00 PM", "Kofi", "Annual audit", "done")],
        d[2]: [task(2, "T2", "Draft the budget report", "3:00 PM", "Ama", "Annual audit"),
               reminder(2, "Call the auditors", "11:00 AM", "You")],
        d[3]: [task(3, "T6", "Print the invitations", "12:00 PM", "Esi", "Staff training"),
               reminder(3, "Submit the monthly report", "2:00 PM", "Kofi")],
        d[4]: [task(4, "T4", "Send files to the auditors", "5:00 PM", "Kofi", "Annual audit"),
               reminder(4, "Renew the insurance", "9:00 AM", "You")],
        d[5]: [task(5, "T7", "Set up the hall", "8:00 AM", "Yaw", "Staff training")],
        d[6]: [],
    }, late=[Item("task", "Confirm the trainer", d[0] - timedelta(days=3), "4:00 PM", "Esi", "late", "T5", "Staff training")],
        projects=[("Annual audit", 2, 4), ("Staff training", 1, 4), ("Shop opening", 5, 6)])


def shoot(name: str, page: str, folder: Path) -> None:
    width, height, out = SCREENS[name]
    page = page.replace("/logo-64.png", (HERE.parent / "vivid-icon-64.png").as_uri())
    page = page.replace("(prefers-color-scheme:dark)", "not all")          # always the light look
    # The page sits in a frame of the exact screen width, because Chrome's own window can't be as narrow as a phone.
    (folder / f"{name}.html").write_text(
        f'<body style="margin:0;overflow:hidden"><iframe style="border:0;display:block;width:{width}px;height:{height}px" '
        f'scrolling="no" srcdoc="{escape(page)}"></iframe></body>', encoding="utf8")
    png = folder / f"{name}.png"
    subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=2",
                    f"--user-data-dir={folder / ('chrome-' + name)}", f"--window-size={max(width, 520)},{height + 120}",
                    f"--screenshot={png}", (folder / f"{name}.html").as_uri()], capture_output=True, timeout=50, check=True)
    img = Image.open(io.BytesIO(png.read_bytes())).convert("RGB").crop((0, 0, width * 2, height * 2))
    img = img.resize((out, round(out * height / width)), Image.LANCZOS)
    img.save(HERE / f"{name}.webp", "WEBP", quality=86, method=6)
    print(name, img.size, f"{(HERE / f'{name}.webp').stat().st_size // 1024} KB")


if __name__ == "__main__":
    html = render_page(example(), "example")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, ThreadPoolExecutor(3) as pool:
        list(pool.map(lambda n: shoot(n, html, Path(tmp)), SCREENS))
