"""Ordered JSON classes, coverage and class distributions."""

import math
from typing import Any


def class_key(value: Any) -> tuple[type, Any]:
    """Distinguish JSON numbers, booleans and strings even when False == 0."""
    if type(value) in (str, bool):
        return type(value), value
    if type(value) is int or (type(value) is float and math.isfinite(value)):
        return float, value
    raise ValueError(f"invalid class value {value!r}")


def _entry_key(entry, keys):
    if not isinstance(entry, dict) or entry.keys() != keys:
        raise ValueError("invalid class fields")
    return class_key(entry["value"])


def _members(classes, keys):
    if not isinstance(classes, list) or not classes:
        raise ValueError("classes must be a non-empty list")
    seen = set()
    for entry in classes:
        key = _entry_key(entry, keys)
        if key in seen:
            raise ValueError(f"duplicate class {entry['value']!r}")
        seen.add(key)
        yield key, entry


def validate_classes(classes: Any) -> None:
    for _, entry in _members(classes, {"value", "label"}):
        label = entry["label"]
        if not isinstance(label, str) or not label.strip():
            raise ValueError("class label must be a non-empty string")


def distribution(items, size, config):
    classes = config.get("classes")
    validate_classes(classes)
    counts = {
        class_key(entry["value"]): {
            "value": entry["value"],
            "count": 0,
            "example": None,
        }
        for entry in classes
    }
    for path, value in items:
        key = class_key(value)
        if key not in counts:
            raise ValueError(f"undeclared class {value!r}")
        cell = counts[key]
        cell["count"] += 1
        if config.get("store_examples") and path and cell["example"] is None:
            cell["example"] = path
    observed = len(items)
    return {
        "observed_count": observed,
        "observed_ratio": observed / size if size else None,
        "classes": [
            {**cell, "ratio": cell["count"] / observed if observed else None}
            for cell in counts.values()
        ],
    }


def _consistent(size: int, count: int, ratio: float | None) -> bool:
    if type(count) is not int or not 0 <= count <= size:
        return False
    if size == 0:
        return ratio is None
    return type(ratio) in (int, float) and ratio == count / size


def _validate_distribution(size, cell):
    if not isinstance(cell, dict) or cell.keys() != {
        "observed_count",
        "observed_ratio",
        "classes",
    }:
        raise ValueError("invalid ratio fields")
    observed = cell["observed_count"]
    if not _consistent(size, observed, cell["observed_ratio"]):
        raise ValueError("invalid coverage")
    _validate_counts(cell["classes"], observed)


def _validate_counts(classes, observed):
    total = 0
    keys = {"value", "count", "ratio", "example"}
    for index, (_, member) in enumerate(_members(classes, keys)):
        _validate_member(observed, member, index)
        total += member["count"]
    if total != observed:
        raise ValueError("class counts do not sum to observed_count")


def validate_ratios(groups: dict[str, Any]) -> None:
    """Check coverage and conditional proportions on all published groups."""
    for name, group in groups.items():
        size = _group_size(name, group)
        for field, cell in group["ratios"].items():
            try:
                _validate_distribution(size, cell)
            except ValueError as exc:
                raise ValueError(
                    f"results.groups.{name}.ratios.{field}: {exc}"
                ) from exc


def _group_size(name, group):
    size = group["summary"]["count"]
    if type(size) is not int or size < 0:
        raise ValueError(f"results.groups.{name}.summary.count: invalid group size")
    return size


def _validate_member(observed, member, index):
    if not _consistent(observed, member["count"], member["ratio"]):
        raise ValueError(f"classes[{index}].ratio inconsistent with count")
    if not member["count"] and member["example"] is not None:
        raise ValueError(f"classes[{index}].example without an observation")
