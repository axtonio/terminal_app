"""Persist stage-owned updates while keeping other sections as opaque JSON.

Materializing linked metadata rebases explicit ``{json_path}/`` value references
to their original directory. Keys and embedded tokens are never rebased.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any, Callable

from terminal_app.utils.utils import to_relative

from .types import StageError, StageItem


def json_default(obj: Any) -> str:
    if isinstance(obj, Path):
        return obj.as_posix()
    raise TypeError(f"Object of type {type(obj)} is not JSON serializable")


def _map_values(data: Any, convert: Callable) -> Any:
    """Keep item identities opaque, including those that look like paths."""
    if isinstance(data, dict):
        return {
            key: value if key == "item_id" else _map_values(value, convert)
            for key, value in data.items()
        }
    if isinstance(data, (tuple, list)):
        return [_map_values(value, convert) for value in data]
    return convert(data)


def _relative(data: Any, path: Path) -> Any:
    return _map_values(data, lambda value: to_relative(value, path.parent))


def write_json(path: Path | str, data: Any, relative: bool) -> None:
    path = Path(path)
    payload = _relative(data, path) if relative else data
    path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False, default=json_default)
    )


def _unique_fields(pairs):
    record = dict(pairs)
    if len(record) != len(pairs):
        raise ValueError("Duplicate key in stage metadata")
    return record


def read_metadata(path: Path) -> dict:
    source_root = path.resolve().parent.as_posix()
    # Expand decoded values so quoted directory names cannot corrupt JSON.
    # Linked metadata keeps references relative to the source file's directory.
    return _map_values(
        json.loads(path.read_text(), object_pairs_hook=_unique_fields),
        lambda value: (
            value.replace("{json_path}", source_root)
            if isinstance(value, str)
            else value
        ),
    )


def default_meta_path(file: Path) -> Path:
    return file.with_name(f"{file.stem}_meta.json")


@dataclass(frozen=True)
class MetaFileSettings:
    stats_key: str | None
    file_key: str | None
    output_path: Callable[[Path], Path]
    replace_if_exists: bool
    update_if_exists: bool
    relative: bool


def _existing_metadata(path: Path, settings: MetaFileSettings) -> dict | None:
    if not path.exists():
        return {}
    if not settings.replace_if_exists and not settings.update_if_exists:
        return None
    if not settings.update_if_exists:
        return {}
    saved = json.loads(path.read_text(), object_pairs_hook=_unique_fields)
    if path.is_symlink() and path.resolve().parent != path.parent.resolve():
        root = to_relative(path.resolve().parent, path.parent)
        saved = _map_values(saved, lambda value: _rebase_references(value, root))
    return saved


def _rebase_references(data: Any, root: str) -> Any:
    # Materializing a link changes the base of explicit path references. Keys
    # and embedded tokens remain opaque protocol data, even in linked metadata.
    # Keep references token-based so persistence does not introduce absolute paths.
    if isinstance(data, str) and data.startswith("{json_path}/"):
        return root + data.removeprefix("{json_path}")
    return data


def _owned_metadata(meta: dict, settings: MetaFileSettings) -> dict:
    if settings.stats_key is None:
        return dict(meta)
    update = {}
    if settings.stats_key in meta:
        update[settings.stats_key] = meta[settings.stats_key]
    if settings.file_key is not None and settings.file_key in meta:
        update[settings.file_key] = meta[settings.file_key]
    return update


def _error_metadata(
    errors: dict[str, StageError], stats_key: str | None, item_id: str
) -> dict:
    messages = [error.message for error in errors.values() if error.item_id == item_id]
    if not messages:
        return {}
    entry = {"error": "; ".join(messages)}
    return {stats_key: entry} if stats_key else entry


def save_item_metadata(
    path: Path,
    item: StageItem,
    errors: dict,
    settings: MetaFileSettings,
) -> None:
    saved = _existing_metadata(path, settings)
    if saved is None:
        return
    # A leaf owns only its statistics and file keys. Read sibling sections from
    # disk instead of restoring them from the leaf's older metadata snapshot.
    update = _owned_metadata(item.meta, settings)
    section = update.get(settings.stats_key, {}) if settings.stats_key else update
    failure = (
        {}
        if section.get("error") or section.get("warning")
        else _error_metadata(errors, settings.stats_key, item.item_id)
    )
    if settings.stats_key and failure:
        update[settings.stats_key] = {**section, **failure[settings.stats_key]}
    else:
        update.update(failure)
    if not update:
        return
    # Only the stage-owned update may be made relative. Existing sections of a
    # regular file are protocol data and must not pass through path conversion.
    if "item_id" in saved and saved["item_id"] != item.item_id:
        raise ValueError("Destination item_id differs from StageItem.item_id")
    saved.update(_relative(update, path) if settings.relative else update)
    saved["item_id"] = item.item_id
    _write_metadata(path, saved)


def _write_metadata(path: Path, saved: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.is_symlink():
        write_json(path, saved, relative=False)
        return
    # Replace the local link only after its complete replacement is written.
    with NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
        replacement = Path(temporary.name)
    try:
        write_json(replacement, saved, relative=False)
        replacement.replace(path)
    finally:
        replacement.unlink(missing_ok=True)
