"""Theme-scoped, explicit browsing groups requested by the user on 2026-12-12.

These are local navigation rules over catalog names, not source metadata or a
complete character ontology. Unknown names remain ungrouped. No source records
or user classifications are rewritten.
"""

import re
import unicodedata

SUPPORTED_THEMES = {"Ninjago", "Star Wars"}
NINJAGO_CHARACTERS = ("Jay", "Kai", "Cole", "Zane", "Lloyd", "Nya", "Arin", "Sora")


def normalized_name(name: str) -> str:
    plain = "".join(char for char in unicodedata.normalize("NFKD", name)
                    if not unicodedata.combining(char))
    return re.sub(r"[-–—]+", " ", plain.casefold()).strip()


def catalog_character(theme: str, name: str) -> str | None:
    value = normalized_name(name)
    if theme == "Ninjago":
        # These catalog aliases explicitly name the character they depict.
        if re.match(r"^samurai x / nya(?:$|[ ,(/])", value):
            return "Nya"
        if re.match(r"^ice emperor \(zane\)(?:$|[ ,(/])", value):
            return "Zane"
        # Explicit character names, optionally preceded by known variant labels.
        prefix = r"(?:(?:golden dragon|golden|avatar|young|future|dragon form) )?"
        matches = [character for character in NINJAGO_CHARACTERS if re.match(
            rf"^{prefix}{character.casefold()}(?:$|[ ,(/])", value
        )]
        if len(matches) == 1 and not re.search(r"\b(?:fan|lookalike)\b", value):
            return matches[0]
    elif theme == "Star Wars":
        rules = (
            (r"^anakin skywalker(?:$|[ ,(/])", "Anakin Skywalker"),
            (r"^darth vader(?:$|[ ,(/])", "Darth Vader"),
            (r"^(?:padme (?:amidala|naberrie)|queen amidala)(?:$|[ ,(/])",
             "Padmé Amidala"),
            (r"^(?:obi wan|ben) kenobi(?:$|[ ,(/])", "Obi-Wan Kenobi"),
            (r"^(?:\d+(?:st|nd|rd|th)? (?:legion )?)?clone "
             r"(?:trooper|commander|captain|arc trooper|arf trooper|barc trooper|"
             r"heavy trooper|officer|specialist|cadet|pilot|gunner|scout|"
             r"shock trooper|sergeant|lieutenant|commando)\b", "Clone Troopers"),
            (r"^(?:(?:hot tub|imperial remnant|imperial|first order|scarif|shadow) )?"
             r"stormtrooper(?:$|[ ,(/])", "Stormtroopers"),
        )
        for pattern, character in rules:
            if re.match(pattern, value):
                return character
    return None
