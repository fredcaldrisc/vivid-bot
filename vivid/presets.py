"""Ready-made reminders for Ghana and Nigeria, picked from a WhatsApp list (send "ghana", "nigeria", "bills" or
"ideas"). At most 10 each: WhatsApp's limit for a list."""

from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Preset:
    key: str
    title: str          # list row title (max 24 characters)
    description: str    # list row description (max 72)
    task: str
    message: str        # what VIVID sends when it's due
    repeat: str | None  # the usual repeat, unless they say otherwise
    ask: str            # the "when?" question
    wish: str = ""      # birthday / anniversary: a ready-made message to send them


PRESETS = [
    Preset("ecg", "⚡ ECG prepaid top-up", "Buy light before the credit runs out", "top up ECG prepaid",
           "Time to top up your ECG prepaid credit before it runs out.", "monthly",
           "⚡ *ECG top-up* · When? e.g. *25th of every month, 9am*"),
    Preset("rent", "🏠 Rent", "Monthly or yearly rent", "pay rent",
           "Time to pay your rent.", "monthly", "🏠 *Rent* · When? e.g. *1st of every month, 8am*"),
    Preset("fees", "🎒 School fees", "Before the term's deadline", "pay school fees",
           "Time to pay the school fees before the deadline.", None,
           "🎒 *School fees* · When? e.g. *15 January 9am*"),
    Preset("tv", "📺 DStv / GOtv renewal", "Renew before the screen goes blank", "renew DStv / GOtv",
           "Time to renew your DStv / GOtv subscription.", "monthly",
           "📺 *DStv / GOtv* · When? e.g. *every month on the 20th, 7pm*"),
    Preset("susu", "💰 Susu contribution", "Daily or weekly susu", "pay susu contribution",
           "Time to pay your susu contribution.", "daily", "💰 *Susu* · When? e.g. *every day at 6pm*"),
    Preset("hospital", "🏥 Hospital review", "Review or check-up date", "go for hospital review",
           "Time to go for your hospital review. Take your card and any medicines with you.", None,
           "🏥 *Hospital review* · When? e.g. *Tuesday 8am*"),
    Preset("medicine", "💊 Medicine", "Take medicine on time", "take medicine",
           "Time to take your medicine.", "daily", "💊 *Medicine* · When? e.g. *every day at 8am*"),
    Preset("water", "🚰 Water bill", "Ghana Water bill", "pay water bill",
           "Time to pay your Ghana Water bill.", "monthly", "🚰 *Water bill* · When? e.g. *every month on the 5th*"),
    Preset("birthday", "🎂 Birthday", "With a ready message to send", "wish {who} happy birthday", "", "yearly",
           "🎂 *Birthday* · Whose, and when? e.g. *My sister Ama, 14 March*", wish="birthday"),
    Preset("anniversary", "💍 Anniversary", "With a ready message to send", "wish {who} happy anniversary", "",
           "yearly", "💍 *Anniversary* · Whose, and when? e.g. *Our wedding anniversary, 2 June*",
           wish="anniversary"),
]
_GH = {p.key: p for p in PRESETS}
NIGERIA_PRESETS = [
    Preset("ng_power", "⚡ Electricity token", "Recharge before the units finish", "buy electricity token",
           "Time to buy your electricity token before the units finish.", "monthly",
           "⚡ *Electricity token* · When? e.g. *25th of every month, 9am*"),
    Preset("ng_rent", "🏠 Rent", "Yearly or monthly rent", "pay rent",
           "Time to pay your rent.", "yearly", "🏠 *Rent* · When? e.g. *1 March every year, 8am*"),
    _GH["fees"],
    _GH["tv"],
    Preset("ng_ajo", "💰 Ajo / esusu", "Daily, weekly or monthly ajo", "pay ajo contribution",
           "Time to pay your ajo contribution.", "weekly", "💰 *Ajo / esusu* · When? e.g. *every Friday at 6pm*"),
    Preset("ng_data", "📶 Data renewal", "Renew before your data expires", "renew data plan",
           "Time to renew your data plan before it expires.", "monthly",
           "📶 *Data* · When? e.g. *every month on the 28th, 7pm*"),
    replace(_GH["hospital"], key="ng_hospital", title="🏥 Hospital appointment", description="Check-up or clinic date",
            task="go for hospital appointment", ask="🏥 *Hospital appointment* · When? e.g. *Tuesday 8am*",
            message="Time to go for your hospital appointment. Take your card and any medicines with you."),
    _GH["medicine"],
    replace(_GH["birthday"], key="ng_birthday", ask="🎂 *Birthday* · Whose, and when? e.g. *My sister Ngozi, 14 March*"),
    _GH["anniversary"],
]
BY_KEY = {p.key: p for p in PRESETS + NIGERIA_PRESETS}


def presets_for(country) -> list[Preset]:
    return NIGERIA_PRESETS if country.code == "NG" else PRESETS


MENU_WORDS = {"ghana", "bills", "ideas", "quick", "quick reminders", "presets", "menu", "templates",
              "ghana reminders", "nigeria", "naija", "nigeria reminders", "bill reminders"}
