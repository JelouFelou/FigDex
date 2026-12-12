"""Local browsing series, separate from source and user classifications.

Only explicit series/line labels in source variant names are used. Dates never
assign a television season. Unresolved variants remain visible in their own
branch. See Docs/CATALOG_CONTENT_COMPLETION.md and the coverage report.
"""

import re

SERIES_BASE = 900_000_000
# Stable internal IDs: append entries, never renumber existing ones.
NINJAGO_SERIES = [
    (1, "Pilots", r"\bthe golden weapons\b|\b(?:kai|jay|cole|zane) dx\b"),
    (2, "Rise of the Snakes", r"\brise of the snakes\b|\b(?:kai|jay|cole|zane|lloyd) (?:zx|nrg)\b"),
    (3, "Legacy of the Green Ninja", r"\bthe final battle\b|\blegacy of the green ninja\b"),
    (4, "Rebooted", r"\brebooted\b|\btechno robes?\b"),
    (5, "Tournament of Elements", r"\btournament of elements\b|\bjungle robes\b"),
    (6, "Possession", r"\bpossession\b|\bdeepstone\b"),
    (7, "Skybound", r"\bskybound\b"),
    (8, "Day of the Departed", r"\bday of the departed\b"),
    (9, "Hands of Time", r"\bhands of time\b"),
    (10, "Sons of Garmadon", r"\bsons of garmadon\b"),
    (11, "Hunted", r"\bhunted\b|\bdragon hunter disguise\b"),
    (12, "March of the Oni", r"\bmarch of the oni\b|\(omega\)"),
    (13, "Secrets of the Forbidden Spinjitzu", r"\bsecrets of the forbidden spinjitzu\b"),
    (14, "Prime Empire", r"\bprime empire\b|\bdigi (?:kai|jay|cole|zane|lloyd|nya)\b"),
    (15, "Master of the Mountain", r"\bmaster of the mountain\b|"
     r"\bhero (?:kai|jay|cole|zane|lloyd|nya|wu)\b"),
    (16, "The Island", r"\bislander?\b"),
    (17, "Seabound", r"\bseabound\b|\bscuba\b"),
    (18, "Crystalized", r"\bcrystalized\b|\bgolden dragon (?:kai|jay|cole|zane)\b"),
    (19, "Legacy", r"\blegacy\b(?! of the green ninja)"),
    (20, "Core", r"\bcore\b|\bevo\b"),
    (21, "Dragons Rising", r"\bdragons rising\b"),
    (22, "Dragon Power Spinjitzu", r"\bdragon power spinjitzu\b"),
    (23, "Draconus", r"\bdraconus (?:robes|form)\b"),
    (24, "Mech Pilot", r"\bmech pilot\b"),
    (25, "Climber", r"\bclimber\b"),
    (26, "Source Tournament", r"\bsource tournament\b"),
    (27, "Airjitzu", r"\bairjitzu\b"),
    (28, "Arcade Pod", r"\barcade pod\b"),
    (29, "Booster Pack", None),
    (31, "Dragons Rising — Season 1", None),
    (32, "Dragons Rising — Season 2", None),
    (33, "Dragons Rising — Season 3", None),
    (34, "Dragons Rising — Season 4", None),
    (35, "Dragons Rising — Season 5: Dragons’ Fury", None),
    (36, "Pozostałe Dragons Rising", None),
    (37, "Dragon Masters", None),
    (38, "Dragon Spinjitzu", None),
    (39, "Epic Battle Set", None),
    (40, "Legends", None),
    (41, "Monster Spinners", None),
    (42, "Rising Dragon Strike", None),
    (43, "Spinjitzu", None),
    (44, "Spinjitzu Burst", None),
    (45, "Spinjitzu Masters", None),
    (46, "Spinjitzu Ninja Training", None),
    (47, "Spinjitzu Slam", None),
    (48, "Spinner Battle", None),
    (49, "Spinners", None),
    (99, "Pozostałe linie", None),
]


def series_matches(name: str) -> list[int]:
    return [SERIES_BASE + key for key, _title, pattern in NINJAGO_SERIES
            if pattern and re.search(pattern, name, re.I)]
