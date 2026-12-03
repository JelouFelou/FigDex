"""Parse user-provided set lists without network calls or persistent raw payloads."""

import csv
import io
import json
import re
from collections import Counter
from dataclasses import dataclass

MAX_IMPORT_BYTES = 2 * 1024 * 1024
MAX_IMPORT_ROWS = 5000
NUMBER_PATTERN = re.compile(r"[0-9]{2,10}(?:-[1-9][0-9]{0,3})?\Z")


@dataclass(frozen=True)
class ParsedSet:
    number: str
    name: str | None
    quantity: int
    issue: str | None = None


def normalize_number(value: object) -> str:
    if not isinstance(value, (str, int)) or isinstance(value, bool):
        return ""
    return str(value).strip()


def _quantity(value: object) -> tuple[int, str | None]:
    if value is None or value == "":
        return 1, None
    if isinstance(value, bool):
        return 1, "quantity_invalid"
    try:
        number = int(value)
    except (TypeError, ValueError):
        return 1, "quantity_invalid"
    if str(value).strip() != str(number) or not 1 <= number <= 10000:
        return 1, "quantity_invalid"
    return number, None


def _row(number: object, name: object = None, quantity: object = None) -> ParsedSet:
    normalized = normalize_number(number)
    count, issue = _quantity(quantity)
    if not NUMBER_PATTERN.fullmatch(normalized):
        issue = "number_invalid"
    clean_name = name.strip()[:200] if isinstance(name, str) and name.strip() else None
    return ParsedSet(normalized[:30], clean_name, count, issue)


def parse_sets(kind: str, content: str) -> list[ParsedSet]:
    if len(content.encode("utf-8")) > MAX_IMPORT_BYTES:
        raise ValueError("import_too_large")
    content = content.lstrip("\ufeff")
    if kind == "lego_builder_json":
        try:
            data = json.loads(content)
        except json.JSONDecodeError as exc:
            raise ValueError("import_json_invalid") from exc
        if not isinstance(data, list):
            raise ValueError("import_structure_invalid")
        if len(data) > MAX_IMPORT_ROWS:
            raise ValueError("import_too_many_rows")
        if any(not isinstance(value, dict) for value in data):
            raise ValueError("import_structure_invalid")
        # Ignore url, imageUrl, dateAdded and any future account fields.
        rows = [_row(x.get("setNumber"), x.get("name"), x.get("quantity")) for x in data]
    elif kind == "csv":
        try:
            reader = csv.DictReader(io.StringIO(content, newline=""))
            headers = {str(value).strip().lower(): value for value in (reader.fieldnames or [])}
            number_key = next(
                (headers[key] for key in ("setnumber", "set_num", "number") if key in headers),
                None,
            )
            if number_key is None:
                raise ValueError("import_csv_columns_invalid")
            quantity_key = next(
                (headers[key] for key in ("quantity", "qty") if key in headers), None
            )
            name_key = headers.get("name")
            rows = []
            for record in reader:
                if len(rows) >= MAX_IMPORT_ROWS:
                    raise ValueError("import_too_many_rows")
                if None in record:
                    rows.append(ParsedSet("", None, 1, "csv_row_invalid"))
                else:
                    rows.append(_row(
                        record.get(number_key),
                        record.get(name_key) if name_key else None,
                        record.get(quantity_key) if quantity_key else None,
                    ))
        except csv.Error as exc:
            raise ValueError("import_csv_invalid") from exc
    elif kind == "list":
        lines = [line.strip() for line in content.splitlines() if line.strip()]
        if len(lines) > MAX_IMPORT_ROWS:
            raise ValueError("import_too_many_rows")
        rows = [_row(line) for line in lines]
    else:
        raise ValueError("import_format_invalid")
    return rows


def duplicate_numbers(rows: list[ParsedSet]) -> set[str]:
    counts = Counter(row.number for row in rows if row.issue is None)
    return {number for number, count in counts.items() if count > 1}
