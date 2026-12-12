import pytest

from app.catalog_characters import catalog_character
from app.catalog_index import build_index
from app.catalog_overrides import update_overrides
from tests.test_catalog_hierarchy import catalog


@pytest.mark.parametrize("theme,name,expected", [
    ("Ninjago", "Jay / Digi Jay", "Jay"),
    ("Ninjago", "Golden Dragon Jay", "Jay"),
    ("Ninjago", "Kai (Legacy)", "Kai"),
    ("Ninjago", "Cole, Scabbard", "Cole"),
    ("Ninjago", "Zane (Titanium)", "Zane"),
    ("Ninjago", "Lloyd", "Lloyd"),
    ("Ninjago", "Nya (Islander)", "Nya"),
    ("Ninjago", "Samurai X / Nya (Legacy)", "Nya"),
    ("Ninjago", "Ice Emperor (Zane)", "Zane"),
    ("Ninjago", "Arin (Climber)", "Arin"),
    ("Ninjago", "Sora (Mech Pilot)", "Sora"),
    ("Ninjago", "Kai Fan", None),
    ("Ninjago", "Jay's Friend", None),
    ("Star Wars", "Darth Vader, Damaged", "Darth Vader"),
    ("Star Wars", "Darth Vader's Apprentice", None),
    ("Star Wars", "Anakin Skywalker, Transformation, Darth Vader Helmet", "Anakin Skywalker"),
    ("Star Wars", "Padme Amidala / Naberrie, White Geonosis Arena Outfit", "Padmé Amidala"),
    ("Star Wars", "Padmé Amidala, Senator", "Padmé Amidala"),
    ("Star Wars", "Ben Kenobi, Sand Blue Torso", "Obi-Wan Kenobi"),
    ("Star Wars", "Obi-Wan Kenobi, Hood", "Obi-Wan Kenobi"),
    ("Star Wars", "187th Legion Clone Trooper", "Clone Troopers"),
    ("Star Wars", "Clone ARC Trooper / Elite Clone Trooper", "Clone Troopers"),
    ("Star Wars", "Clone ARF Trooper / Lightning Squadron", "Clone Troopers"),
    ("Star Wars", "Clone Heavy Trooper, 501st Legion", "Clone Troopers"),
    ("Star Wars", "Clone BARC Trooper, Dark Red Markings", "Clone Troopers"),
    ("Star Wars", "Anakin Skywalker (Clone Wars)", "Anakin Skywalker"),
    ("Star Wars", "Hot Tub Stormtrooper", "Stormtroopers"),
    ("Star Wars", "First Order Stormtrooper, Helmet", "Stormtroopers"),
    ("Star Wars", "Scarif Stormtrooper / Shoretrooper", "Stormtroopers"),
    ("Star Wars", "Shadow Stormtrooper, Pearl Dark Gray", "Stormtroopers"),
    ("Star Wars", "Han Solo, Stormtrooper Disguise", "Han Solo"),
    ("Star Wars", "Luke Skywalker, Stormtrooper Disguise", "Luke Skywalker"),
    ("Star Wars", "Clone Trooper, 501st Legion (Captain Rex)", "Captain Rex"),
    ("Star Wars", "Clone Captain Rex, Helmet", "Captain Rex"),
    ("Ninjago", "NRG Jay", "Jay"),
    ("Ninjago", "Jay ZX", "Jay"),
    ("Ninjago", "Jay Walker", "Jay"),
    ("Ninjago", "Sensei Wu", "Wu"),
    ("Ninjago", "Master Wu", "Wu"),
    ("Ninjago", "Wu Bot", "Wu Bot"),
    ("Ninjago", "Samurai X (P.I.X.A.L.)", "P.I.X.A.L."),
    ("Ninjago", "Samurai X (Nya)", "Nya"),
    ("Ninjago", "Titanium Zane", "Zane"),
    ("Super Heroes Marvel", "Iron Man Mark 43 Armor", "Iron Man"),
    ("Super Heroes Marvel", "Spider-Man / Miles Morales", "Miles Morales"),
    ("Harry Potter", "Professor Severus Snape", "Severus Snape"),
    ("Dreamzzz", "Izzie, Armor", "Izzie"),
    ("Creator", "Batman", None),
    ("City", "Jay", None),
    ("Collectible Minifigures", "Kai", None),
])
def test_explicit_character_aliases_respect_identity_and_theme(theme, name, expected):
    assert catalog_character(theme, name) == expected


def test_character_groups_are_theme_scoped_repeated_and_respect_user_labels(client, data_dir):
    catalog(data_dir)
    source = data_dir / "source"
    with (source / "themes.csv").open("a", encoding="utf-8") as output:
        output.write("5,City,\n6,Collectible Minifigures,\n7,The LEGO Movie,6\n")
    with (source / "sets.csv").open("a", encoding="utf-8") as output:
        output.write("300-1,City crossover,2024,5\n301-1,CMF crossover,2024,6\n")
        output.write("302-1,Licensed CMF series,2024,7\n")
    with (source / "inventories.csv").open("a", encoding="utf-8") as output:
        output.write("5,1,300-1\n6,1,301-1\n7,1,302-1\n")
    with (source / "minifigs.csv").open("a", encoding="utf-8") as output:
        output.write("fig-4,Jay (Legacy),4,\nfig-5,Jay (City),4,\n")
        output.write('fig-6,"Darth Vader, Damaged",4,\nfig-7,Darth Vader (Classic),4,\n')
        output.write("fig-8,Darth Vader's Apprentice,4,\n")
    with (source / "inventory_minifigs.csv").open("a", encoding="utf-8") as output:
        output.write("1,fig-4,1\n5,fig-1,1\n5,fig-5,1\n6,fig-1,1\n6,fig-5,1\n")
        output.write("4,fig-6,1\n4,fig-7,1\n4,fig-8,1\n")
        output.write("7,fig-1,1\n7,fig-4,1\n")
    build_index(source, data_dir)
    groups = client.get("/api/v1/catalog/tree?folder_id=1").json()["characters"]
    assert [(group["name"], group["total"]) for group in groups] == [("Jay", 2), ("Reszta", 1)]
    figures = client.get("/api/v1/catalog/browse?folder_id=1&character=Jay").json()
    assert {item["external_id"] for item in figures["items"]} == {"fig-1", "fig-4"}
    vader = client.get("/api/v1/catalog/browse?folder_id=4&character=Darth%20Vader").json()
    assert {item["external_id"] for item in vader["items"]} == {"fig-6", "fig-7"}
    for query in ("", "?folder_id=5", "?folder_id=6", "?folder_id=7"):
        assert client.get(f"/api/v1/catalog/tree{query}").json()["characters"] == []
    update_overrides(data_dir, lambda value: value["figures"].update({
        "fig-4": {"character": "Custom identity"}, "fig-5": {"character": "Jay"},
    }))
    # Manual singleton identities are retained in Reszta, without separate cards.
    groups = client.get("/api/v1/catalog/tree?folder_id=1").json()["characters"]
    assert [(group["name"], group["total"]) for group in groups] == [("Reszta", 3)]
    rest = client.get("/api/v1/catalog/browse?folder_id=1&character=__rest__").json()
    assert rest["total"] == 3
    unknown = client.get("/api/v1/catalog/browse?folder_id=4&character=__unknown__").json()
    assert {item["external_id"] for item in unknown["items"]} == {"fig-3", "fig-8"}
    assert client.get("/api/v1/catalog/tree?folder_id=5").json()["characters"] == []
    assert client.get("/api/v1/catalog/browse?folder_id=1&character=Jay").json()["total"] == 1
