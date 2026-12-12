"""Theme-scoped, explicit browsing groups requested by the user on 2026-12-12.

These are local navigation rules over catalog names, not source metadata or a
complete character ontology. Unresolved identities remain in Pozostałe. No source records
or user classifications are rewritten.
"""

import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

PROFILES = json.loads(Path(__file__).with_name(
    "catalog_character_profiles.json").read_text(encoding="utf-8"))
SUPPORTED_THEMES = set(PROFILES)
NINJAGO_CHARACTERS = ("Jay", "Kai", "Cole", "Zane", "Lloyd", "Nya", "Arin", "Sora")


def normalized_name(name: str) -> str:
    plain = "".join(char for char in unicodedata.normalize("NFKD", name)
                    if not unicodedata.combining(char))
    return re.sub(r"[-–—]+", " ", plain.casefold()).strip()


def _legacy_character(theme: str, name: str) -> str | None:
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


@lru_cache(maxsize=40)
def aliases_for(theme: str) -> list[tuple[str, str]]:
    profile = PROFILES.get(theme, {})
    aliases = {name: name for name in profile.get("characters", [])}
    for identity, names in profile.get("aliases", {}).items():
        aliases.update({name: identity for name in names})
    return sorted(((normalized_name(alias), identity) for alias, identity in aliases.items()),
                  key=lambda item: -len(item[0]))


def catalog_character(theme: str, name: str) -> str | None:
    if theme not in SUPPORTED_THEMES:
        return None
    value = normalized_name(name)
    if re.search(r"\b(?:fan|lookalike)\b", value):
        return None
    if theme == "Star Wars" and "clone" in value:
        for alias, identity in aliases_for(theme):
            if identity.startswith(("Captain ", "Commander ")) and re.search(
                    rf"(?<!\w){re.escape(alias)}(?!\w)", value):
                return identity
    for alias, identity in aliases_for(theme):
        if value == alias:
            return identity
        if value.startswith(alias):
            suffix = value[len(alias):]
            if suffix.startswith((",", " (", "(", " /", "/")):
                return identity
            if re.match(r"^ (?:with|in|wearing|nrg|zx|dx|evo|legacy|armor|armour|"
                        r"mark|suit|outfit|robe|robes|scabbard)\b", suffix):
                return identity
    if theme == "Star Wars" and re.match(
            r"^clone (?:captain|commander|lieutenant|sergeant) [a-z]+(?:$|[ ,(/])", value):
        return None
    return _legacy_character(theme, name)
