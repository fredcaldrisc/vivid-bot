"""Sticky-note themes: Classic (takes turns through six colours), Pastel, Dark, Kente, and the colours of
Ghana's public universities.

University colours: `checked=True` where the colours are documented (Wikipedia / Wikidata / uniRank);
the others are taken from each crest's main colours and should be confirmed against the university's own
brand guide. Correct them here: nothing else needs to change.
"""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Theme:
    key: str
    name: str
    papers: tuple                     # paper colours, taken in turn by note number
    strip: tuple | None = None        # strip colour (None: a darker shade of the paper)
    ink: tuple = (45, 40, 30)
    muted: tuple = (110, 98, 66)
    accent: tuple = (176, 64, 156)
    background: tuple = (241, 238, 232)
    pattern: str = ""                 # "kente": a woven band along the top
    badge: str = ""                   # e.g. "KNUST", shown on the note
    band: tuple = field(default=())   # extra colours for the badge / band


def _shade(colour, amount=0.85):
    return tuple(round(c * amount) for c in colour)


def _tint(colour, amount):
    """Mixes a colour with white: 0 = white, 1 = the colour."""
    return tuple(round(255 - (255 - c) * amount) for c in colour)


def _hex(value: str) -> tuple:
    value = value.lstrip("#")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))


CLASSIC = Theme("classic", "Classic", (
    (255, 233, 128), (255, 196, 214), (182, 222, 255), (196, 240, 180), (255, 207, 150), (222, 206, 255)))
PASTEL = Theme("pastel", "Pastel", (
    (255, 245, 204), (255, 226, 236), (221, 239, 255), (226, 247, 224), (255, 233, 214), (238, 230, 255)),
    muted=(130, 120, 140), background=(250, 247, 252))
DARK = Theme("dark", "Dark mode", ((38, 38, 46),), strip=(176, 64, 156), ink=(236, 236, 242),
             muted=(160, 160, 176), accent=(255, 150, 220), background=(18, 18, 22))
KENTE = Theme("kente", "Kente", ((255, 236, 179),), strip=(214, 158, 0), ink=(40, 30, 10), muted=(120, 90, 20),
              accent=(0, 122, 61), pattern="kente", band=((214, 158, 0), (0, 122, 61), (190, 30, 45), (20, 20, 20)))

# (key, short name, full name, main colour, second colour, documented?)
UNIVERSITIES = [
    ("ug", "UG", "University of Ghana", "#191970", "#CFB53B", True),
    ("knust", "KNUST", "Kwame Nkrumah University of Science and Technology", "#E62020", "#228B22", True),
    ("ucc", "UCC", "University of Cape Coast", "#2E2D88", "#FDEE00", True),
    ("uew", "UEW", "University of Education, Winneba", "#1C3F94", "#F2B705", False),
    ("uds", "UDS", "University for Development Studies", "#006B3F", "#FCD116", False),
    ("umat", "UMaT", "University of Mines and Technology", "#009B4D", "#FFC72C", False),
    ("uhas", "UHAS", "University of Health and Allied Sciences", "#00843D", "#FFD100", False),
    ("uenr", "UENR", "University of Energy and Natural Resources", "#2E7D32", "#F57C00", False),
    ("upsa", "UPSA", "University of Professional Studies, Accra", "#003A70", "#C99700", False),
    ("gimpa", "GIMPA", "Ghana Institute of Management and Public Administration", "#800020", "#D4AF37", False),
    ("aamusted", "AAMUSTED", "Akenten Appiah-Menka University of Skills Training", "#0B3D91", "#F7B500", False),
    ("uesd", "UESD", "University of Environment and Sustainable Development", "#1B7F3B", "#8D6E63", False),
    ("ubids", "SDD-UBIDS", "Simon Diedong Dombo University of Business and Integrated Development Studies",
     "#004D99", "#E3A400", False),
    ("cktutas", "CKT-UTAS", "C. K. Tedam University of Technology and Applied Sciences", "#5C1A8E", "#F4B400",
     False),
    ("gctu", "GCTU", "Ghana Communication Technology University", "#00468C", "#F28C00", False),
    ("unimac", "UniMAC", "University of Media, Arts and Communication", "#7B1E3A", "#E0A100", False),
    ("atu", "ATU", "Accra Technical University", "#00529B", "#F5B800", False),
    ("kstu", "KsTU", "Kumasi Technical University", "#006837", "#F2C200", False),
    ("ttu", "TTU", "Takoradi Technical University", "#00338D", "#E30613", False),
    ("cctu", "CCTU", "Cape Coast Technical University", "#003F87", "#F9A800", False),
    ("htu", "HTU", "Ho Technical University", "#004B87", "#00A651", False),
    ("ktu", "KTU", "Koforidua Technical University", "#1A4D8F", "#F7A800", False),
    ("stu", "STU", "Sunyani Technical University", "#0A5C36", "#F2B400", False),
    ("tatu", "TaTU", "Tamale Technical University", "#0D4C92", "#D4A017", False),
    ("btu", "BTU", "Bolgatanga Technical University", "#6A1B9A", "#FBC02D", False),
    ("watu", "DHLTU", "Dr. Hilla Limann Technical University, Wa", "#00573F", "#E8B000", False),
]


def _university_theme(key, short, full, main, second, checked) -> Theme:
    main_c, second_c = _hex(main), _hex(second)
    return Theme(key, f"{short} colours", (_tint(main_c, 0.16), _tint(second_c, 0.22)), strip=main_c,
                 ink=(28, 28, 36), muted=_shade(main_c, 0.9) if sum(main_c) < 500 else (90, 90, 100),
                 accent=main_c, background=_tint(main_c, 0.08), badge=short, band=(main_c, second_c))


THEMES = {t.key: t for t in (CLASSIC, PASTEL, DARK, KENTE)}
THEMES.update({u[0]: _university_theme(*u) for u in UNIVERSITIES})
UNI_BY_NAME = {}
for _u in UNIVERSITIES:
    for _name in (_u[0], _u[1].lower(), _u[1].lower().replace("-", " "), _u[1].lower().replace("-", ""),
                  _u[2].lower(), _u[2].lower().replace(",", "").replace("-", " ")):
        UNI_BY_NAME[_name] = _u[0]
UNI_BY_NAME.update({"legon": "ug", "winneba": "uew", "tech": "knust", "uenr sunyani": "uenr",
                    "wa": "watu", "hilla limann": "watu", "accra tech": "atu", "kumasi tech": "kstu"})


def theme_for(key: str | None) -> Theme:
    return THEMES.get(key or "classic", CLASSIC)


def find_theme(words: str) -> str | None:
    """A theme key from what they typed: "kente", "dark", "KNUST", "university of ghana", "legon"..."""
    text = " ".join(words.lower().replace("-", " ").split())
    for key, theme in THEMES.items():
        if text in (key, theme.name.lower()):
            return key
    aliases = {"dark mode": "dark", "night": "dark", "black": "dark", "normal": "classic", "default": "classic",
               "colourful": "classic", "colorful": "classic", "soft": "pastel"}
    if text in aliases:
        return aliases[text]
    return UNI_BY_NAME.get(text) or UNI_BY_NAME.get(text.replace(" ", ""))
