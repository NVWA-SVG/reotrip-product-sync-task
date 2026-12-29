#!/usr/bin/env python3
"""Incremental travel product sync tool for REOTRIP product automation task.

Usage:
    python sync_products.py --input data/initial_1000.json --out-dir outputs/day1
    python sync_products.py --input data/delta_200.json --state outputs/day1/state.json --out-dir outputs/day2
    python sync_products.py --input data/delta_200.json --state outputs/day2/state.json --out-dir outputs/replay
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

ALLOWED_CURRENCIES = frozenset({"CNY", "USD", "THB"})
ALLOWED_STATUSES = frozenset({"active", "inactive"})
UTC_TIMESTAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")

PRODUCT_FIELDS = (
    "product_id",
    "title_en",
    "city",
    "price",
    "currency",
    "status",
    "updated_at",
)

ERROR_FIELDS = (
    "source_file",
    "row_number",
    "record_id",
    "product_id",
    "error_codes",
)


@dataclass(frozen=True)
class Product:
    """Validated canonical product state stored in integer cents to avoid float error."""

    product_id: str
    title_en: str
    city: str
    price_cents: int
    currency: str
    status: str
    updated_at: str
    updated_at_dt: datetime

    def content_key(self) -> tuple[str, str, int, str, str]:
        """Fields compared when two records share the exact same updated_at."""
        return (
            self.title_en,
            self.city,
            self.price_cents,
            self.currency,
            self.status,
        )

    def to_state_dict(self) -> dict[str, Any]:
        return {
            "product_id": self.product_id,
            "title_en": self.title_en,
            "city": self.city,
            "price": price_cents_to_json_number(self.price_cents),
            "currency": self.currency,
            "status": self.status,
            "updated_at": self.updated_at,
        }

    def to_csv_row(self) -> list[str]:
        return [
            self.product_id,
            self.title_en,
            self.city,
            format_price_str(self.price_cents),
            self.currency,
            self.status,
            self.updated_at,
        ]


@dataclass(frozen=True)
class ErrorRecord:
    source_file: str
    row_number: int
    record_id: str
    product_id: str
    error_codes: tuple[str, ...]

    def to_csv_row(self) -> list[Any]:
        return [
            self.source_file,
            self.row_number,
            self.record_id,
            self.product_id,
            "|".join(self.error_codes),
        ]


def clean_optional_str(value: Any) -> str:
    """Strip string values for traceability fields in errors.csv without changing case."""
    if isinstance(value, str):
        return value.strip()
    if value is None:
        return ""
    return str(value).strip()


def parse_non_empty_str(value: Any) -> str | None:
    """Return stripped non-empty string, or None if missing/non-string/blank."""
    if not isinstance(value, str):
        return None
    stripped = value.strip()
    return stripped if stripped else None


def parse_price_cents(value: Any) -> int | None:
    """Validate JSON number > 0 with at most 2 decimal places and return integer cents.

    Rejects booleans (since bool subclasses int in Python), strings, nulls,
    non-finite values, non-positive values, and numbers with > 2 decimal places.
    """
    if isinstance(value, bool) or not isinstance(value, (int, Decimal)):
        return None
    if isinstance(value, int):
        return value * 100 if value > 0 else None

    if not value.is_finite() or value <= 0:
        return None

    sign, digits, exponent = value.as_tuple()
    if sign != 0 or not isinstance(exponent, int):
        return None

    # Strip trailing zeros so 100.0 / 100.00 / 100 normalize identically
    trimmed = list(digits)
    exp = exponent
    while trimmed and trimmed[-1] == 0:
        trimmed.pop()
        exp += 1

    if exp < -2:
        return None

    magnitude = 0
    for digit in trimmed:
        magnitude = magnitude * 10 + digit
    return magnitude * (10 ** (exp + 2))


def format_price_str(price_cents: int) -> str:
    """Format integer cents without trailing decimal zeros (e.g. 10000 -> '100', 29950 -> '299.5')."""
    whole, cents = divmod(price_cents, 100)
    if cents == 0:
        return str(whole)
    return f"{whole}.{cents:02d}".rstrip("0")


def price_cents_to_json_number(price_cents: int) -> int | float:
    """Convert integer cents to a clean JSON number (int if whole, float otherwise)."""
    whole, cents = divmod(price_cents, 100)
    if cents == 0:
        return whole
    return float(f"{whole}.{cents:02d}".rstrip("0"))


def parse_utc_timestamp(value: Any) -> tuple[str, datetime] | None:
    """Validate strict YYYY-MM-DDTHH:MM:SSZ format AND real calendar date/time."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not UTC_TIMESTAMP_RE.match(text):
        return None
    try:
        dt = datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    return text, dt


def validate_record(raw: Any) -> tuple[Product | None, list[str]]:
    """Validate a single supplier record and return (Product | None, error_codes)."""
    if not isinstance(raw, dict):
        return None, [
            "missing_product_id",
            "missing_title_en",
            "missing_city",
            "invalid_price",
            "invalid_currency",
            "invalid_status",
            "invalid_updated_at",
        ]

    errors: list[str] = []

    product_id = parse_non_empty_str(raw.get("product_id"))
    if product_id is None:
        errors.append("missing_product_id")

    title_en = parse_non_empty_str(raw.get("title_en"))
    if title_en is None:
        errors.append("missing_title_en")

    city = parse_non_empty_str(raw.get("city"))
    if city is None:
        errors.append("missing_city")

    price_cents = parse_price_cents(raw.get("price"))
    if price_cents is None:
        errors.append("invalid_price")

    currency = parse_non_empty_str(raw.get("currency"))
    if currency not in ALLOWED_CURRENCIES:
        errors.append("invalid_currency")

    status = parse_non_empty_str(raw.get("status"))
    if status not in ALLOWED_STATUSES:
        errors.append("invalid_status")

    ts_parsed = parse_utc_timestamp(raw.get("updated_at"))
    if ts_parsed is None:
        errors.append("invalid_updated_at")

    if errors:
        return None, errors

    assert product_id is not None
    assert title_en is not None
    assert city is not None
    assert price_cents is not None
    assert currency is not None
    assert status is not None
    assert ts_parsed is not None

    updated_at, updated_at_dt = ts_parsed
    return (
        Product(
            product_id=product_id,
            title_en=title_en,
            city=city,
            price_cents=price_cents,
            currency=currency,
            status=status,
            updated_at=updated_at,
            updated_at_dt=updated_at_dt,
        ),
        [],
    )


def load_json_array(path: Path) -> list[Any]:
    """Load a JSON file using Decimal for floats so monetary precision is never lost."""
    with path.open("r", encoding="utf-8") as fh:
        data = json.load(
            fh,
            parse_float=Decimal,
            parse_constant=Decimal,
        )
    if not isinstance(data, list):
        raise ValueError(f"Expected top-level JSON array in {path}, got {type(data).__name__}")
    return data


def load_state(state_path: Path | None) -> dict[str, Product]:
    """Load persisted product state from state.json, or start empty when omitted."""
    if state_path is None:
        return {}
    if not state_path.exists():
        raise FileNotFoundError(f"State file not found: {state_path}")

    raw_items = load_json_array(state_path)
    state: dict[str, Product] = {}
    for idx, item in enumerate(raw_items, start=1):
        product, errors = validate_record(item)
        if product is None:
            raise ValueError(
                f"Invalid state record at index {idx} in {state_path}: {'|'.join(errors)}"
            )
        if product.product_id in state:
            raise ValueError(
                f"Duplicate product_id {product.product_id!r} in state file {state_path}"
            )
        state[product.product_id] = product
    return state


def process_batch(
    records: list[Any],
    state: dict[str, Product],
    source_file: str,
) -> tuple[dict[str, Product], list[ErrorRecord], dict[str, int]]:
    """Process one batch sequentially against state; returns updated state, errors, summary."""
    updated_state = dict(state)
    error_records: list[ErrorRecord] = []

    counts = {
        "inserted": 0,
        "updated": 0,
        "unchanged": 0,
        "stale": 0,
        "invalid": 0,
        "conflict": 0,
    }

    for row_number, raw in enumerate(records, start=1):
        record_id = clean_optional_str(raw.get("record_id")) if isinstance(raw, dict) else ""
        raw_product_id = clean_optional_str(raw.get("product_id")) if isinstance(raw, dict) else ""

        product, validation_errors = validate_record(raw)
        if product is None:
            counts["invalid"] += 1
            error_records.append(
                ErrorRecord(
                    source_file=source_file,
                    row_number=row_number,
                    record_id=record_id,
                    product_id=raw_product_id,
                    error_codes=tuple(validation_errors),
                )
            )
            continue

        existing = updated_state.get(product.product_id)
        if existing is None:
            updated_state[product.product_id] = product
            counts["inserted"] += 1
        elif product.updated_at_dt > existing.updated_at_dt:
            updated_state[product.product_id] = product
            counts["updated"] += 1
        elif product.updated_at_dt < existing.updated_at_dt:
            counts["stale"] += 1
        else:
            if product.content_key() == existing.content_key():
                counts["unchanged"] += 1
            else:
                counts["conflict"] += 1
                error_records.append(
                    ErrorRecord(
                        source_file=source_file,
                        row_number=row_number,
                        record_id=record_id,
                        product_id=product.product_id,
                        error_codes=("same_timestamp_conflict",),
                    )
                )

    total_products = len(updated_state)
    active_products = sum(1 for p in updated_state.values() if p.status == "active")
    inactive_products = total_products - active_products

    summary = {
        "input_rows": len(records),
        "inserted": counts["inserted"],
        "updated": counts["updated"],
        "unchanged": counts["unchanged"],
        "stale": counts["stale"],
        "invalid": counts["invalid"],
        "conflict": counts["conflict"],
        "total_products": total_products,
        "active_products": active_products,
        "inactive_products": inactive_products,
    }

    # Verify required accounting invariants
    classified_total = (
        summary["inserted"]
        + summary["updated"]
        + summary["unchanged"]
        + summary["stale"]
        + summary["invalid"]
        + summary["conflict"]
    )
    if classified_total != summary["input_rows"]:
        raise RuntimeError(
            f"Summary mismatch: classified {classified_total} != input_rows {summary['input_rows']}"
        )
    if summary["active_products"] + summary["inactive_products"] != summary["total_products"]:
        raise RuntimeError("Summary mismatch: active + inactive != total_products")
    if len(error_records) != summary["invalid"] + summary["conflict"]:
        raise RuntimeError("Error log count mismatch with invalid + conflict")

    return updated_state, error_records, summary


def write_outputs(
    out_dir: Path,
    state: dict[str, Product],
    error_records: list[ErrorRecord],
    summary: dict[str, int],
) -> None:
    """Write state.json, products.csv, errors.csv, and summary.json to out_dir."""
    out_dir.mkdir(parents=True, exist_ok=True)
    sorted_products = [state[pid] for pid in sorted(state)]

    state_path = out_dir / "state.json"
    with state_path.open("w", encoding="utf-8", newline="\n") as fh:
        json.dump(
            [product.to_state_dict() for product in sorted_products],
            fh,
            ensure_ascii=False,
            indent=2,
        )
        fh.write("\n")

    products_csv_path = out_dir / "products.csv"
    with products_csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh, quoting=csv.QUOTE_MINIMAL, lineterminator="\n")
        writer.writerow(PRODUCT_FIELDS)
        for product in sorted_products:
            if product.status == "active":
                writer.writerow(product.to_csv_row())

    errors_csv_path = out_dir / "errors.csv"
    with errors_csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh, quoting=csv.QUOTE_MINIMAL, lineterminator="\n")
        writer.writerow(ERROR_FIELDS)
        for err in error_records:
            writer.writerow(err.to_csv_row())

    summary_path = out_dir / "summary.json"
    with summary_path.open("w", encoding="utf-8", newline="\n") as fh:
        json.dump(summary, fh, ensure_ascii=False, indent=2)
        fh.write("\n")


def run_sync(input_path: Path, out_dir: Path, state_path: Path | None = None) -> dict[str, int]:
    """Run one complete sync cycle from input JSON and optional state file into out_dir."""
    initial_state = load_state(state_path)
    records = load_json_array(input_path)
    final_state, error_records, summary = process_batch(
        records=records,
        state=initial_state,
        source_file=input_path.name,
    )
    write_outputs(
        out_dir=out_dir,
        state=final_state,
        error_records=error_records,
        summary=summary,
    )
    return summary


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Import supplier travel product feeds incrementally and maintain product state."
    )
    parser.add_argument(
        "--input",
        required=True,
        type=Path,
        help="Path to the supplier input JSON file (top-level array).",
    )
    parser.add_argument(
        "--state",
        default=None,
        type=Path,
        help="Path to previous state.json. Omit to start from an empty state.",
    )
    parser.add_argument(
        "--out-dir",
        required=True,
        type=Path,
        help="Directory to write state.json, products.csv, errors.csv, and summary.json.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    summary = run_sync(
        input_path=args.input,
        out_dir=args.out_dir,
        state_path=args.state,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
