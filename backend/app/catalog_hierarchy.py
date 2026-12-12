"""Effective catalog tree: Rebrickable, verified rules, then user corrections."""

import json
import re
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from app.artwork_registry import artwork_for
from app.catalog_characters import SUPPORTED_THEMES, catalog_character
from app.catalog_index import index_path, open_index
from app.catalog_overrides import path_for, read_overrides
from app.catalog_series import NINJAGO_SERIES, SERIES_BASE, series_matches

# Reviewed missing source images are excluded only from automatic cover choices.
# No source photograph, figure, custom cover or user classification is removed.
UNAVAILABLE_COVER_IMAGES = {entry["image_url"] for entry in json.loads(
    Path(__file__).with_name("catalog_cover_unavailable.json").read_text(encoding="utf-8"))
    if entry["status"] == 404}

# Add only reviewed mappings here, with a source and an accompanying test.
VERIFIED_PARENTS: dict[int, int | None] = {}
VERIFIED_FIGURE_THEMES: dict[str, int] = {}
VERIFIED_CHARACTERS: dict[str, str] = {}

# These names describe source categories, not an inferred identity of a minifigure.
ADDITIONAL_ROOT = -1_000_000_001
ADDITIONAL_NAMES = {
    "Books", "Gear", "Seasonal", "Promotional", "Other", "LEGO Exclusive",
    "LEGO Brand Store", "Service Packs", "Bulk Bricks", "Educational and Dacta",
    "BrickLink Designer Program", "FIRST LEGO League",
}


class CatalogHierarchyError(ValueError):
    pass


class CatalogTree:
    def __init__(self, data_dir: Path):
        self.overrides = read_overrides(data_dir)
        with open_index(data_dir) as db:
            if db is None:
                raise CatalogHierarchyError("Catalog index is unavailable")
            source_themes = {row["id"]: dict(row) for row in db.execute(
                "SELECT id, name, parent_id FROM themes"
            )}
            self.figures = {row["fig_num"]: dict(row) for row in db.execute(
                "SELECT fig_num, name, image_url, num_parts FROM figures"
            )}
            memberships = db.execute("""
                SELECT DISTINCT fs.fig_num, s.theme_id, s.year
                FROM figure_sets AS fs JOIN sets AS s ON s.set_num=fs.set_num
            """).fetchall()
            series_sets = json.loads(Path(__file__).with_name(
                "catalog_series_sets.json").read_text(encoding="utf-8"))
            set_to_series = defaultdict(set)
            for entry in series_sets:
                for set_id in entry["set_ids"]:
                    set_to_series[set_id].add(entry["series_id"])
            curated_by_figure: dict[str, set[int]] = defaultdict(set)
            curated_years = defaultdict(lambda: defaultdict(set))
            self.series_order = {}
            for fig_num, set_num, year in db.execute(
                    "SELECT fs.fig_num, fs.set_num, s.year FROM figure_sets fs "
                    "JOIN sets s ON s.set_num=fs.set_num"):
                curated_by_figure[fig_num].update(set_to_series.get(set_num, ()))
                for series_id in set_to_series.get(set_num, ()):
                    if year:
                        curated_years[fig_num][series_id].add(year)
                        self.series_order[series_id] = min(
                            self.series_order.get(series_id, year), year)
            frequencies = db.execute(
                "SELECT fig_num, COUNT(*) FROM figure_sets GROUP BY fig_num"
            ).fetchall()
        if ADDITIONAL_ROOT in source_themes:
            raise CatalogHierarchyError("Reserved folder ID conflicts with source catalog")
        source_themes[ADDITIONAL_ROOT] = {
            "id": ADDITIONAL_ROOT, "name": "Kategorie dodatkowe", "parent_id": None,
        }
        ninjago = next((key for key, value in source_themes.items()
                        if value["name"] == "Ninjago" and value["parent_id"] is None), None)
        if ninjago is not None:
            for key, name, _pattern in NINJAGO_SERIES:
                series_id = SERIES_BASE + key
                if series_id in source_themes:
                    raise CatalogHierarchyError("Reserved series ID conflicts with source catalog")
                source_themes[series_id] = {"id": series_id, "name": name,
                                            "parent_id": SERIES_BASE + 21
                                            if 31 <= key <= 36 else ninjago}
        for key, override in self.overrides["folders"].items():
            try:
                theme_id = int(key)
            except ValueError as exc:
                raise CatalogHierarchyError("Invalid folder ID") from exc
            if theme_id < 0 and isinstance(override, dict) and override.get("kind") == "user":
                source_themes[theme_id] = {
                    "id": theme_id, "name": override.get("name"),
                    "parent_id": override.get("parent_id"),
                }
        self.frequency = dict(frequencies)
        self.character_themes = {key: value["name"] for key, value in source_themes.items()
                                 if value["name"] in SUPPORTED_THEMES
                                 and value["parent_id"] is None and key > 0}
        self.non_character_themes = {key for key, value in source_themes.items()
                                     if value["name"] in {
                                         "City", "Town", "Creator", "Classic",
                                         "Collectible Minifigures", "Duplo",
                                     }}
        self.explicit_characters = {key for key, value in self.overrides["figures"].items()
                                    if isinstance(value, dict) and "character" in value}
        self.years: dict[str, set[int]] = defaultdict(set)
        source_by_figure: dict[str, set[int]] = defaultdict(set)
        for fig_num, theme_id, year in memberships:
            source_by_figure[fig_num].add(theme_id)
            if year:
                self.years[fig_num].add(year)
        self.themes = {}
        for theme_id, source in source_themes.items():
            override = self.overrides["folders"].get(str(theme_id), {})
            if not isinstance(override, dict):
                raise CatalogHierarchyError("Invalid folder override")
            parent_id = override.get("parent_id", VERIFIED_PARENTS.get(
                theme_id, source["parent_id"]
            ))
            if (theme_id != ADDITIONAL_ROOT and theme_id > 0 and
                    "parent_id" not in override and parent_id is None and
                    source["name"] in ADDITIONAL_NAMES):
                parent_id = ADDITIONAL_ROOT
            if parent_id is not None and parent_id not in source_themes:
                raise CatalogHierarchyError("Folder parent does not exist")
            self.themes[theme_id] = {
                "id": theme_id,
                "name": override.get("name") or source["name"],
                "kind": ("series" if SERIES_BASE < theme_id <= SERIES_BASE + 99 else
                         "additional" if theme_id == ADDITIONAL_ROOT else
                         "user" if theme_id < 0 else "rebrickable"),
                "parent_id": parent_id,
                "source_parent_id": source["parent_id"],
                "hidden": bool(override.get("hidden", False)),
                "cover_hash": override.get("cover_hash"),
                "cover_ext": override.get("cover_ext"),
                "cover_mode": override.get("cover_mode", (
                    "custom" if override.get("cover_hash") else "default"
                )),
                "auto_cover_ids": override.get("auto_cover_ids"),
            }
        self.children: dict[int | None, list[int]] = defaultdict(list)
        for theme_id, theme in self.themes.items():
            self.children[theme["parent_id"]].append(theme_id)
        for theme_id in self.themes:
            seen = set()
            cursor = theme_id
            while cursor is not None:
                if cursor in seen:
                    raise CatalogHierarchyError("Folder hierarchy contains a cycle")
                seen.add(cursor)
                cursor = self.themes[cursor]["parent_id"]
        self.direct: dict[int, set[str]] = defaultdict(set)
        # A figure can occur in many later sets. Keep all occurrences, but use
        # its first year *within this theme* for an exclusive year group.
        self.theme_years: dict[int, dict[str, set[int]]] = defaultdict(
            lambda: defaultdict(set)
        )
        for fig_num, source_theme, year in memberships:
            if not year:
                continue
            cursor = source_theme
            while cursor is not None:
                self.theme_years[cursor][fig_num].add(year)
                cursor = self.themes[cursor]["parent_id"]
        self.characters: dict[str, str] = dict(VERIFIED_CHARACTERS)
        figure_overrides = self.overrides["figures"]
        for fig_num in self.figures:
            override = figure_overrides.get(fig_num, {})
            if not isinstance(override, dict):
                raise CatalogHierarchyError("Invalid figure override")
            target = override.get("theme_id", VERIFIED_FIGURE_THEMES.get(fig_num))
            if target is not None:
                if target not in self.themes:
                    raise CatalogHierarchyError("Figure folder does not exist")
                self.direct[target].add(fig_num)
            else:
                for source_theme in source_by_figure.get(fig_num, ()):
                    self.direct[source_theme].add(fig_num)
            character = override.get("character", self.characters.get(fig_num))
            if character:
                self.characters[fig_num] = character
            else:
                self.characters.pop(fig_num, None)
        if ninjago is not None:
            movie_ids = set()
            for key, theme in self.themes.items():
                if theme["source_parent_id"] == ninjago and "Movie" in theme["name"]:
                    movie_ids.update(self.direct[key])
            for fig_num in self.direct[ninjago] - movie_ids:
                if "theme_id" in figure_overrides.get(fig_num, {}):
                    self.direct[SERIES_BASE + 99].add(fig_num)
                    self.theme_years[SERIES_BASE + 99][fig_num].update(
                        self.theme_years[ninjago][fig_num])
                    continue
                targets = set(series_matches(self.figures[fig_num]["name"]))
                targets.update(curated_by_figure.get(fig_num, ()))
                for target in targets or [SERIES_BASE + 99]:
                    self.direct[target].add(fig_num)
                    years = curated_years[fig_num].get(target) or self.theme_years[ninjago][fig_num]
                    self.theme_years[target][fig_num].update(years)
                    if 31 <= target - SERIES_BASE <= 35:
                        self.theme_years[SERIES_BASE + 21][fig_num].update(years)
            assigned_dr = set().union(*(self.direct[SERIES_BASE + key]
                                        for key in range(31, 36)))
            self.direct[SERIES_BASE + 36].update(self.direct[SERIES_BASE + 21] - assigned_dr)
            for fig_num in self.direct[SERIES_BASE + 36]:
                self.theme_years[SERIES_BASE + 36][fig_num].update(
                    self.theme_years[ninjago][fig_num])
        self.branch: dict[int, frozenset[str]] = {}
        for theme_id in self.themes:
            self.figures_in(theme_id)

    def grouping(self, theme_id: int | None) -> str:
        if theme_id is None or theme_id == ADDITIONAL_ROOT:
            return "folders"
        theme = self.themes[theme_id]
        if theme["kind"] == "series":
            return "folders" if any(self.figures_in(child)
                                    for child in self.children[theme_id]) else "figures"
        if theme["name"] == "Ninjago" and theme["parent_id"] is None:
            return "folders"
        if theme["name"] == "Collectible Minifigures" and self.children[theme_id]:
            return "folders"
        if theme["name"] == "Star Wars" and theme["parent_id"] is None:
            return "years"
        children = [child for child in self.children[theme_id] if self.figures_in(child)]
        if len(children) > 1:
            return "folders"
        if len(self.figures_in(theme_id)) <= 60:
            return "figures"
        return "years"

    def first_year(self, theme_id: int | None, fig_num: str) -> int | None:
        years = (self.theme_years[theme_id].get(fig_num)
                 if theme_id is not None else self.years.get(fig_num))
        return min(years) if years else None

    def completion_goal(self, theme_id: int) -> bool:
        cursor: int | None = theme_id
        while cursor is not None:
            if cursor == ADDITIONAL_ROOT:
                return False
            cursor = self.themes[cursor]["parent_id"]
        return True

    def figures_in(self, theme_id: int) -> frozenset[str]:
        if theme_id not in self.themes:
            raise CatalogHierarchyError("Folder does not exist")
        if theme_id not in self.branch:
            result = set(self.direct[theme_id])
            for child_id in self.children[theme_id]:
                result.update(self.figures_in(child_id))
            self.branch[theme_id] = frozenset(result)
        return self.branch[theme_id]

    def path(self, theme_id: int | None) -> list[dict]:
        result = []
        while theme_id is not None:
            theme = self.themes.get(theme_id)
            if theme is None:
                raise CatalogHierarchyError("Folder does not exist")
            result.append({"id": theme_id, "name": theme["name"]})
            theme_id = theme["parent_id"]
        return list(reversed(result))

    def cover_ids(self, ids: set[str] | frozenset[str], saved=None) -> list[str]:
        valid = [item for item in (saved or []) if item in ids and
                 self.figures.get(item, {}).get("image_url") and
                 self.figures[item]["image_url"] not in UNAVAILABLE_COVER_IMAGES]
        if valid:
            return valid[:5]
        available = [item for item in ids if self.figures[item]["image_url"] and
                     self.figures[item]["image_url"] not in UNAVAILABLE_COVER_IMAGES]
        available.sort(key=lambda item: (
            -min(self.frequency.get(item, 0), 20),
            self.figures[item]["name"].casefold(), item,
        ))
        chosen = []
        labels = set()
        for item in available:
            label = re.split(r"\s*[/,(]\s*", self.figures[item]["name"], maxsplit=1)[0]
            label = label.casefold().strip()
            if label and label not in labels:
                chosen.append(item)
                labels.add(label)
            if len(chosen) == 5:
                break
        if len(chosen) < min(3, len(available)):
            for item in available:
                if item not in chosen:
                    chosen.append(item)
                if len(chosen) >= min(3, len(available)):
                    break
        return chosen[:5]

    def summary(self, theme_id: int, original: set[str], replica: set[str]) -> dict:
        theme = self.themes[theme_id]
        ids = self.figures_in(theme_id)
        years = {year for item in ids for year in self.theme_years[theme_id].get(item, ())}
        originals = len(ids & original)
        replicas = len((ids & replica) - original)
        artwork = artwork_for(theme_id) if ids else None
        use_composition = theme["cover_mode"] == "auto" or (
            theme["cover_mode"] != "custom" and artwork is None
        )
        cover = self.cover_ids(ids, theme["auto_cover_ids"]) if use_composition else []
        if artwork:
            artwork = {**artwork, "display_url": f"/api/v1/catalog/artwork/{theme_id}"}
        return {
            "id": theme_id, "name": theme["name"], "kind": theme["kind"],
            "parent_id": theme["parent_id"], "hidden": theme["hidden"],
            "total": len(ids), "owned_original": originals,
            "owned_replica": replicas,
            "year_from": min(years) if years else None,
            "year_to": max(years) if years else None,
            "children": len(self.children[theme_id]),
            "direct_figures": len(self.direct[theme_id]),
            "grouping": self.grouping(theme_id),
            "completion_goal": self.completion_goal(theme_id),
            "cover_ids": cover,
            "cover_mode": theme["cover_mode"],
            "artwork": artwork,
            "cover_url": (
                f"/api/v1/catalog/folders/{theme_id}/cover"
                if theme["cover_hash"] else None
            ),
        }

    def character_theme(self, theme_id: int | None) -> str | None:
        cursor = theme_id
        candidate = None
        while cursor is not None:
            if cursor in self.non_character_themes:
                return None
            if cursor in self.character_themes:
                candidate = candidate or self.character_themes[cursor]
            cursor = self.themes[cursor]["parent_id"]
        return candidate

    def character_for(self, theme_id: int | None, fig_num: str) -> str | None:
        theme = self.character_theme(theme_id)
        if theme is None:
            return None
        if fig_num in self.explicit_characters or fig_num in self.characters:
            return self.characters.get(fig_num)
        return catalog_character(theme, self.figures[fig_num]["name"])

    def groups(self, theme_id: int | None, original: set[str], replica: set[str]):
        ids = self.figures_in(theme_id) if theme_id is not None else set(self.figures)
        by_year: dict[int, set[str]] = defaultdict(set)
        by_character: dict[str, set[str]] = defaultdict(set)
        for item in ids:
            year = self.first_year(theme_id, item)
            if year is not None:
                by_year[year].add(item)
            character = self.character_for(theme_id, item)
            if character:
                by_character[character].add(item)
        def summarize(group_ids: set[str], name: str, key: str, value):
            return {
                key: value, "name": name, "total": len(group_ids),
                "owned_original": len(group_ids & original),
                "owned_replica": len((group_ids & replica) - original),
                "cover_ids": self.cover_ids(group_ids),
            }
        years = [summarize(values, str(year), "year", year)
                 for year, values in sorted(by_year.items())]
        characters = [summarize(values, name, "character", name)
                      for name, values in sorted(by_character.items()) if len(values) > 1]
        if self.character_theme(theme_id):
            rest = set().union(*(values for values in by_character.values() if len(values) == 1))
            unknown = set(ids) - set().union(*by_character.values())
            if rest:
                characters.append(summarize(rest, "Reszta", "character", "__rest__"))
            if unknown:
                characters.append(summarize(unknown, "Pozostałe", "character", "__unknown__"))
        return years, characters

    def browse(self, theme_id: int | None, *, original: set[str], replica: set[str],
               wishlist: set[str], year: int | None = None, character: str | None = None,
               filter_by: str = "all", sort: str = "name", owned_first: bool = True,
               query: str = "", page: int = 1, page_size: int = 48) -> dict:
        ids = set(self.figures_in(theme_id)) if theme_id is not None else set(self.figures)
        if year is not None:
            ids = {item for item in ids if self.first_year(theme_id, item) == year}
        if character is not None:
            if character in {"__rest__", "__unknown__"} and self.character_theme(theme_id):
                scope = self.figures_in(theme_id)
                counts: dict[str, int] = defaultdict(int)
                identities = {item: self.character_for(theme_id, item) for item in scope}
                for identity in identities.values():
                    if identity:
                        counts[identity] += 1
                ids = {item for item in ids if (
                    identities[item] is None if character == "__unknown__"
                    else identities[item] is not None and counts[identities[item]] == 1
                )}
            else:
                ids = {item for item in ids if self.character_for(theme_id, item) == character}
        if filter_by == "owned":
            ids &= original | replica
        elif filter_by == "missing":
            ids -= original | replica
        elif filter_by == "wishlist":
            ids &= wishlist
        elif filter_by == "original":
            ids &= original
        elif filter_by == "replica":
            ids &= replica - original
        if query.strip():
            tokens = [token.casefold() for token in re.findall(r"[^\W_]+", query)]
            ids = {item for item in ids if all(
                token in self.figures[item]["name"].casefold() or token in item
                for token in tokens
            )}
            owned_first = False
        def sort_key(item: str):
            owned_rank = 0 if (not owned_first or item in original or item in replica) else 1
            year_rank = (self.first_year(theme_id, item) or 9999) if sort == "year" else 0
            return owned_rank, year_rank, self.figures[item]["name"].casefold(), item
        ordered = sorted(ids, key=sort_key)
        slice_ = ordered[(page - 1) * page_size:page * page_size]
        return {
            "items": [
                {"provider": "rebrickable", "external_id": item,
                 "name": self.figures[item]["name"],
                 "image_url": (
                     f"/api/v1/catalog/index/images/{item}"
                     if self.figures[item]["image_url"] else None
                 ),
                 "year": self.first_year(theme_id, item),
                 "owned_original": item in original,
                 "owned_replica": item in replica and item not in original,
                 "wishlist": item in wishlist}
                for item in slice_
            ],
            "total": len(ordered),
            "next_page": page + 1 if page * page_size < len(ordered) else None,
        }


@lru_cache(maxsize=3)
def _cached_tree(data_dir: Path, index_mtime: int, override_mtime: int) -> CatalogTree:
    return CatalogTree(data_dir)


def load_tree(data_dir: Path) -> CatalogTree:
    index = index_path(data_dir)
    if not index.is_file():
        raise CatalogHierarchyError("Catalog index is unavailable")
    overrides = path_for(data_dir)
    return _cached_tree(
        data_dir.resolve(), index.stat().st_mtime_ns,
        overrides.stat().st_mtime_ns if overrides.is_file() else 0,
    )
