"""The 6am morning brief: a Bible verse (King James Version, public domain) or a motivational line,
plus the day's reminders. One line a day, the same for everyone, turning through the list."""

from datetime import date

VERSES = [
    ("This is the day which the LORD hath made; we will rejoice and be glad in it.", "Psalm 118:24"),
    ("I can do all things through Christ which strengtheneth me.", "Philippians 4:13"),
    ("Trust in the LORD with all thine heart; and lean not unto thine own understanding.", "Proverbs 3:5"),
    ("Commit thy works unto the LORD, and thy thoughts shall be established.", "Proverbs 16:3"),
    ("The LORD is my shepherd; I shall not want.", "Psalm 23:1"),
    ("Be strong and of a good courage; be not afraid, neither be thou dismayed: for the LORD thy God is "
     "with thee whithersoever thou goest.", "Joshua 1:9"),
    ("And whatsoever ye do, do it heartily, as to the Lord, and not unto men.", "Colossians 3:23"),
    ("But they that wait upon the LORD shall renew their strength; they shall mount up with wings as eagles.",
     "Isaiah 40:31"),
    ("Cast thy burden upon the LORD, and he shall sustain thee.", "Psalm 55:22"),
    ("Be careful for nothing; but in every thing by prayer and supplication with thanksgiving let your "
     "requests be made known unto God.", "Philippians 4:6"),
    ("It is of the LORD'S mercies that we are not consumed... They are new every morning: great is thy "
     "faithfulness.", "Lamentations 3:22-23"),
    ("For I know the thoughts that I think toward you, saith the LORD, thoughts of peace, and not of evil, "
     "to give you an expected end.", "Jeremiah 29:11"),
    ("The hand of the diligent shall bear rule.", "Proverbs 12:24"),
    ("Seest thou a man diligent in his business? he shall stand before kings.", "Proverbs 22:29"),
    ("And let us not be weary in well doing: for in due season we shall reap, if we faint not.",
     "Galatians 6:9"),
    ("God is our refuge and strength, a very present help in trouble.", "Psalm 46:1"),
    ("Thy word is a lamp unto my feet, and a light unto my path.", "Psalm 119:105"),
    ("The LORD bless thee, and keep thee: the LORD make his face shine upon thee, and be gracious unto thee.",
     "Numbers 6:24-25"),
    ("Go to the ant, thou sluggard; consider her ways, and be wise.", "Proverbs 6:6"),
    ("Delight thyself also in the LORD; and he shall give thee the desires of thine heart.", "Psalm 37:4"),
    ("Let all things be done decently and in order.", "1 Corinthians 14:40"),
    ("Wait on the LORD: be of good courage, and he shall strengthen thine heart.", "Psalm 27:14"),
    ("So teach us to number our days, that we may apply our hearts unto wisdom.", "Psalm 90:12"),
    ("Every good gift and every perfect gift is from above.", "James 1:17"),
    ("Peace I leave with you, my peace I give unto you... Let not your heart be troubled, neither let it be "
     "afraid.", "John 14:27"),
    ("Whatsoever thy hand findeth to do, do it with thy might.", "Ecclesiastes 9:10"),
    ("In all thy ways acknowledge him, and he shall direct thy paths.", "Proverbs 3:6"),
    ("The steps of a good man are ordered by the LORD: and he delighteth in his way.", "Psalm 37:23"),
    ("Fear thou not; for I am with thee: be not dismayed; for I am thy God: I will strengthen thee.",
     "Isaiah 41:10"),
    ("To every thing there is a season, and a time to every purpose under the heaven.", "Ecclesiastes 3:1"),
    ("Rejoice in the Lord alway: and again I say, Rejoice.", "Philippians 4:4"),
]

LINES = [
    "Small steps every day beat big plans someday.",
    "Do the hard thing first. The rest of the day gets lighter.",
    "You don't need more time. You need to use the time you have.",
    "Discipline is choosing what you want most over what you want now.",
    "One task done is better than ten tasks planned.",
    "Today's effort is tomorrow's result. Make it count.",
    "Start where you are. Use what you have. Do what you can.",
    "Progress, not perfection.",
    "Your future is built by what you do today, not tomorrow.",
    "Don't wait for motivation. Start, and it will follow.",
    "A goal without a plan is just a wish. Write it down.",
    "Be the person who finishes what they start.",
    "Focus on what you can control, and do it well.",
    "Little by little, a little becomes a lot.",
    "Winners are just people who kept going.",
    "Make today so good that yesterday gets jealous.",
    "Consistency beats talent when talent isn't consistent.",
    "If it takes less than two minutes, do it now.",
    "Rest if you must, but don't quit.",
    "Every expert was once a beginner.",
    "Your only competition is who you were yesterday.",
    "The secret of getting ahead is getting started.",
    "Plan your day before it plans you.",
    "Hard work in silence. Let success make the noise.",
    "Be on time. Respect is built minute by minute.",
    "Dream big, start small, act now.",
    "What you do every day matters more than what you do once in a while.",
    "Keep your promises, especially the ones you make to yourself.",
    "One focused hour beats a distracted day.",
    "Strong mornings make strong days.",
    "Ayekoo in advance. You've got this today.",
]


def line_for(day: date, kind: str) -> str:
    """The verse or line for a given day (turns through the list by day of the year)."""
    n = day.toordinal()
    if kind == "bible":
        text, ref = VERSES[n % len(VERSES)]
        return f"📖 _{text}_\n— {ref} (KJV)"
    return f"💪 _{LINES[n % len(LINES)]}_"
