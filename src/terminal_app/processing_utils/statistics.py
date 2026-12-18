import math
from functools import partial
from typing import Any, Callable, SupportsFloat

import numpy as np

from terminal_app.utils.utils import is_regex_pattern

from .ratios import distribution, validate_classes, validate_ratios

__all__ = (
    "calculate_stats",
    "find_closest_path",
    "validate_classes",
    "validate_ratios",
)

_STATISTICS: dict[str, Callable[[list[float]], SupportsFloat]] = {
    "mean": np.mean,
    "median": np.median,
    "min": min,
    "max": max,
    "std": np.std,
    "quantile_25": partial(np.quantile, q=0.25),
    "quantile_75": partial(np.quantile, q=0.75),
    "quantile_90": partial(np.quantile, q=0.90),
}


def find_closest_path(values, target_value, paths):
    if not values or not paths:
        return None
    index = min(range(len(values)), key=lambda i: abs(values[i] - target_value))
    return paths[index] or None


_GAPS = ("best_second_gap", "best_quantile_90_gap")


def _requested(statistics):
    if statistics is None:
        return tuple(_STATISTICS)
    names = tuple(statistics)
    unknown = set(names).difference(_STATISTICS, _GAPS)
    if unknown or len(set(names)) != len(names):
        raise ValueError(f"Unknown or repeated statistics: {names}")
    return names


def _gap(values, name, direction):
    if direction is None:
        return None
    if name == "best_second_gap":
        if len(values) < 2:
            return None
        first, second = sorted(values, reverse=direction == "max")[:2]
        return abs(first - second)
    percentile = float(_STATISTICS["quantile_90"](values))
    if direction == "max":
        return max(values) - percentile
    return percentile - min(values)


def _numeric(items, config, statistics):
    values = [float(value) for _, value in items]
    paths = [path for path, _ in items]
    direction = config.get("direction")
    if direction not in ("min", "max", None):
        raise ValueError(f"Unknown metric direction: {direction}")
    result: dict[str, dict[str, Any]] = {
        name: {"value": None, "example": None} for name in statistics
    }
    if not values:
        return result
    _summarize(result, values, paths, direction, config.get("store_examples", False))
    return result


def _statistic(values, name, direction):
    if name in _GAPS:
        return _gap(values, name, direction)
    if min(values) == max(values):
        return 0.0 if name == "std" else values[0]
    return float(_STATISTICS[name](values))


def _summarize(result, values, paths, direction, store_examples):
    for name in result:
        value = _statistic(values, name, direction)
        if value is None or not math.isfinite(value):
            continue
        result[name]["value"] = value
        if store_examples and name not in ("std", *_GAPS):
            result[name]["example"] = find_closest_path(values, value, paths)


def _field_kind(field, config):
    if is_regex_pattern(field):
        raise ValueError(f"{field}: expand patterns against declarations first")
    if type(config.get("store_examples", False)) is not bool:
        raise ValueError(f"{field}: invalid store_examples")
    kind = config.get("kind")
    if kind not in ("statistics", "ratio"):
        raise ValueError(f"Unknown field kind for {field}: {kind}")
    return kind


def calculate_stats(
    data_list: list[tuple[str, Any]],
    field_configs: dict[str, dict[str, Any]],
    *,
    statistics: tuple[str, ...] | None = None,
):
    """Describe one selection. Group predicates and overall metrics live elsewhere.

    Fields must be explicit. Missing observations only affect coverage.
    """
    requested = _requested(statistics)
    data = [
        (path, row.model_dump() if hasattr(row, "model_dump") else row)
        for path, row in data_list
    ]
    result = {"statistics": {}, "ratios": {}, "summary": {"count": len(data)}}
    for field, config in field_configs.items():
        kind = _field_kind(field, config)
        items = [(path, row[field]) for path, row in data if row.get(field) is not None]
        if kind == "ratio":
            result["ratios"][field] = _classes(items, len(data), config, field)
        else:
            result["statistics"][field] = _numbers(items, config, requested, field)
    return result


def _numbers(items, config, requested, field):
    if "classes" in config:
        raise ValueError(f"{field}: classes require kind=ratio")
    if any(type(value) not in (int, float) for _, value in items):
        raise ValueError(f"{field}: expected numerical observations")
    finite = [(path, value) for path, value in items if math.isfinite(value)]
    return _numeric(finite, config, requested)


def _classes(items, size, config, field):
    try:
        return distribution(items, size, config)
    except ValueError as exc:
        raise ValueError(f"{field}: {exc}") from exc
