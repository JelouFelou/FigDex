"""Rebuildable local index created from official Rebrickable CSV exports."""

import argparse
import csv
import gzip
import os
import re
import sqlite3
import tempfile
from contextlib import closing, contextmanager
from pathlib import Path

from app.config import Settings
from app.providers.rebrickable import catalog_image_url

REQUIRED = {
    "themes": {"id", "name", "parent_id"},
    "sets": {"set_num", "name", "year", "theme_id"},
    "minifigs": {"fig_num", "name", "num_parts"},
    "inventories": {"id", "version", "set_num"},
    "inventory_minifigs": {"inventory_id", "fig_num", "quantity"},
}
INDEX_VERSION = 1


class CatalogImportError(ValueError):
    pass


def index_path(data_dir: Path) -> Path:
    return data_dir / "catalog.sqlite"


@contextmanager
def csv_rows(directory: Path, name: str):
    plain = directory / f"{name}.csv"
    zipped = directory / f"{name}.csv.gz"
    path = zipped if zipped.is_file() else plain
    if not path.is_file():
        raise CatalogImportError(f"Missing {name}.csv or {name}.csv.gz")
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        if not reader.fieldnames or not REQUIRED[name].issubset(reader.fieldnames):
            raise CatalogImportError(f"Unexpected columns in {path.name}")
        yield reader


def _integer(value: str | None, label: str, minimum: int = 0) -> int:
    try:
        number = int(value or "")
    except ValueError as exc:
        raise CatalogImportError(f"Invalid {label}") from exc
    if number < minimum:
        raise CatalogImportError(f"Invalid {label}")
    return number


def _schema(db: sqlite3.Connection) -> None:
    db.executescript("""
        PRAGMA foreign_keys=ON;
        CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE themes (
            id INTEGER PRIMARY KEY, name TEXT NOT NULL, parent_id INTEGER
        );
        CREATE TABLE sets (
            set_num TEXT PRIMARY KEY, name TEXT NOT NULL, year INTEGER NOT NULL,
            theme_id INTEGER NOT NULL, image_url TEXT
        );
        CREATE TABLE figures (
            fig_num TEXT PRIMARY KEY, name TEXT NOT NULL, num_parts INTEGER NOT NULL,
            image_url TEXT
        );
        CREATE TABLE inventories (
            id INTEGER PRIMARY KEY, version INTEGER NOT NULL, set_num TEXT NOT NULL
        );
        CREATE TABLE inventory_minifigs (
            inventory_id INTEGER NOT NULL, fig_num TEXT NOT NULL, quantity INTEGER NOT NULL
        );
        CREATE INDEX ix_inventories_set ON inventories(set_num, version DESC, id DESC);
        CREATE INDEX ix_inventory_minifigs_inventory ON inventory_minifigs(inventory_id);
        CREATE TABLE figure_sets (
            fig_num TEXT NOT NULL, set_num TEXT NOT NULL, quantity INTEGER NOT NULL,
            PRIMARY KEY (fig_num, set_num)
        );
        CREATE INDEX ix_figure_sets_set ON figure_sets(set_num, fig_num);
        CREATE TABLE figure_themes (
            fig_num TEXT NOT NULL, theme_id INTEGER NOT NULL,
            PRIMARY KEY (fig_num, theme_id)
        );
        CREATE INDEX ix_figure_themes_theme ON figure_themes(theme_id, fig_num);
        CREATE VIRTUAL TABLE figure_search USING fts5(
            fig_num UNINDEXED, name, terms, tokenize='unicode61 remove_diacritics 2'
        );
    """)


def build_index(source_dir: Path, data_dir: Path) -> dict[str, int]:
    """Build and validate a replacement index without changing collection data."""
    data_dir.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix="catalog-", suffix=".sqlite", dir=data_dir)
    os.close(descriptor)
    candidate = Path(temporary)
    counts: dict[str, int] = {}
    try:
        with closing(sqlite3.connect(candidate)) as db:
            _schema(db)
            with csv_rows(source_dir, "themes") as rows:
                db.executemany(
                    "INSERT INTO themes VALUES (?, ?, ?)",
                    ((
                        _integer(row["id"], "theme id"), row["name"].strip(),
                        _integer(row["parent_id"], "parent id") if row["parent_id"] else None,
                    ) for row in rows),
                )
            with csv_rows(source_dir, "sets") as rows:
                db.executemany(
                    "INSERT INTO sets VALUES (?, ?, ?, ?, ?)",
                    ((
                        row["set_num"].strip(), row["name"].strip(),
                        _integer(row["year"], "year"),
                        _integer(row["theme_id"], "theme id"),
                        catalog_image_url(row.get("img_url")),
                    ) for row in rows),
                )
            with csv_rows(source_dir, "minifigs") as rows:
                db.executemany(
                    "INSERT INTO figures VALUES (?, ?, ?, ?)",
                    ((
                        row["fig_num"].strip(), row["name"].strip(),
                        _integer(row["num_parts"], "num_parts"),
                        catalog_image_url(row.get("img_url")),
                    ) for row in rows),
                )
            with csv_rows(source_dir, "inventories") as rows:
                db.executemany(
                    "INSERT INTO inventories VALUES (?, ?, ?)",
                    ((
                        _integer(row["id"], "inventory id"),
                        _integer(row["version"], "inventory version", 1),
                        row["set_num"].strip(),
                    ) for row in rows),
                )
            with csv_rows(source_dir, "inventory_minifigs") as rows:
                db.executemany(
                    "INSERT INTO inventory_minifigs VALUES (?, ?, ?)",
                    ((
                        _integer(row["inventory_id"], "inventory id"),
                        row["fig_num"].strip(),
                        _integer(row["quantity"], "minifigure quantity", 1),
                    ) for row in rows),
                )
            for name in ("themes", "sets", "figures", "inventories", "inventory_minifigs"):
                counts[name] = db.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
                if counts[name] == 0:
                    raise CatalogImportError(f"Empty {name} CSV")
            if db.execute("""
                SELECT 1 FROM themes AS child LEFT JOIN themes AS parent
                ON child.parent_id=parent.id
                WHERE child.parent_id IS NOT NULL AND parent.id IS NULL LIMIT 1
            """).fetchone():
                raise CatalogImportError("Missing parent theme")
            if db.execute("""
                SELECT 1 FROM sets LEFT JOIN themes ON sets.theme_id=themes.id
                WHERE themes.id IS NULL LIMIT 1
            """).fetchone():
                raise CatalogImportError("Unknown set theme")
            db.execute("""
                INSERT INTO figure_sets(fig_num, set_num, quantity)
                SELECT m.fig_num, i.set_num, SUM(m.quantity)
                FROM inventory_minifigs AS m
                JOIN inventories AS i ON i.id=m.inventory_id
                JOIN sets AS s ON s.set_num=i.set_num
                JOIN figures AS f ON f.fig_num=m.fig_num
                WHERE i.id=(
                    SELECT i2.id FROM inventories AS i2
                    WHERE i2.set_num=i.set_num
                    ORDER BY i2.version DESC, i2.id DESC LIMIT 1
                )
                GROUP BY m.fig_num, i.set_num
            """)
            counts["figure_sets"] = db.execute("SELECT COUNT(*) FROM figure_sets").fetchone()[0]
            if counts["figure_sets"] == 0:
                raise CatalogImportError("No linked minifigures")
            # A figure inherits the set's theme and all ancestor themes.
            # The depth limit also prevents a malformed theme cycle from hanging import.
            db.execute("""
                INSERT OR IGNORE INTO figure_themes(fig_num, theme_id)
                WITH RECURSIVE memberships(fig_num, theme_id, depth) AS (
                    SELECT fs.fig_num, s.theme_id, 0
                    FROM figure_sets AS fs JOIN sets AS s ON s.set_num=fs.set_num
                    UNION ALL
                    SELECT m.fig_num, t.parent_id, m.depth+1
                    FROM memberships AS m JOIN themes AS t ON t.id=m.theme_id
                    WHERE t.parent_id IS NOT NULL AND m.depth<30
                ) SELECT DISTINCT fig_num, theme_id FROM memberships
            """)
            # Search by figure, theme, year, set number or set name from one FTS index.
            db.execute("""
                INSERT INTO figure_search(fig_num, name, terms)
                SELECT f.fig_num, f.name,
                    f.fig_num || ' ' || COALESCE((
                        SELECT group_concat(DISTINCT t.name)
                        FROM figure_themes AS ft JOIN themes AS t ON t.id=ft.theme_id
                        WHERE ft.fig_num=f.fig_num
                    ), '') || ' ' || COALESCE((
                        SELECT group_concat(s.name || ' ' || s.set_num || ' ' || s.year)
                        FROM figure_sets AS fs JOIN sets AS s ON s.set_num=fs.set_num
                        WHERE fs.fig_num=f.fig_num
                    ), '')
                FROM figures AS f
            """)
            db.execute("INSERT INTO meta VALUES ('version', ?)", (str(INDEX_VERSION),))
            db.commit()
            if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise CatalogImportError("Catalog integrity check failed")
        os.replace(candidate, index_path(data_dir))
        return counts
    finally:
        candidate.unlink(missing_ok=True)


@contextmanager
def open_index(data_dir: Path):
    path = index_path(data_dir)
    if not path.is_file():
        yield None
        return
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        version = db.execute("SELECT value FROM meta WHERE key='version'").fetchone()
        if version is None or version[0] != str(INDEX_VERSION):
            raise CatalogImportError("Unsupported catalog index version")
        yield db


def search(db: sqlite3.Connection, query: str, page: int = 1, page_size: int = 48,
           theme_id: int | None = None) -> dict:
    tokens = re.findall(r"[^\W_]+", query.casefold(), flags=re.UNICODE)
    if not tokens:
        return {"items": [], "total": 0, "next_page": None}
    match = " AND ".join(f'"{token}"*' for token in tokens[:12])
    theme_join = "JOIN figure_themes AS ft ON ft.fig_num=f.fig_num" if theme_id else ""
    theme_where = "AND ft.theme_id=?" if theme_id else ""
    parameters: tuple = (match, theme_id) if theme_id else (match,)
    total = db.execute(f"""
        SELECT COUNT(*) FROM figure_search AS q
        JOIN figures AS f ON f.fig_num=q.fig_num {theme_join}
        WHERE figure_search MATCH ? {theme_where}
    """, parameters).fetchone()[0]
    rows = db.execute(f"""
        SELECT f.fig_num, f.name, f.image_url, f.num_parts
        FROM figure_search AS q JOIN figures AS f ON f.fig_num=q.fig_num
        {theme_join} WHERE figure_search MATCH ? {theme_where}
        ORDER BY CASE WHEN f.fig_num=? THEN 0 ELSE 1 END,
                 bm25(figure_search), f.name, f.fig_num
        LIMIT ? OFFSET ?
    """, (*parameters, query.strip(), page_size, (page-1)*page_size)).fetchall()
    return {"items": [dict(row) for row in rows], "total": total,
            "next_page": page+1 if page*page_size < total else None}


def themes(db: sqlite3.Connection) -> list[dict]:
    return [dict(row) for row in db.execute("""
        SELECT t.id, t.name, t.parent_id, COUNT(ft.fig_num) AS total
        FROM themes AS t LEFT JOIN figure_themes AS ft ON ft.theme_id=t.id
        GROUP BY t.id ORDER BY t.name
    """)]


def figures(db: sqlite3.Connection, page: int = 1, page_size: int = 48,
            theme_id: int | None = None) -> dict:
    join = "JOIN figure_themes AS ft ON ft.fig_num=f.fig_num" if theme_id else ""
    where = "WHERE ft.theme_id=?" if theme_id else ""
    params: tuple = (theme_id,) if theme_id else ()
    total = db.execute(f"SELECT COUNT(*) FROM figures AS f {join} {where}", params).fetchone()[0]
    rows = db.execute(f"""
        SELECT f.fig_num, f.name, f.image_url, f.num_parts
        FROM figures AS f {join} {where} ORDER BY f.name, f.fig_num
        LIMIT ? OFFSET ?
    """, (*params, page_size, (page-1)*page_size)).fetchall()
    return {"items": [dict(row) for row in rows], "total": total,
            "next_page": page+1 if page*page_size < total else None}


def main() -> None:
    parser = argparse.ArgumentParser(description="Build FigDex catalog from supplied CSV files")
    parser.add_argument("source", type=Path, help="directory with five official Rebrickable CSVs")
    args = parser.parse_args()
    print(build_index(args.source, Settings().data_dir))


if __name__ == "__main__":
    main()
